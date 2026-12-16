"""C15: spans medidos, Langfuse opcional y exportación OTLP independiente."""
from contextvars import ContextVar
from contextlib import contextmanager, nullcontext
from threading import Lock
from time import perf_counter
from uuid import uuid4

_otel_tracer = None

def configure_otel(tracer=None):
    """Solo en el proceso del notebook: pytest no exporta por defecto."""
    global _otel_tracer
    _otel_tracer = tracer

class Recorder:
    def __init__(self, lf=None):
        self.lf = lf
        self.trace_id = uuid4().hex
        self.t0 = perf_counter()
        self.rows = []
        self.parent = ContextVar("c15_parent", default=None)
        self.otel_parent = ContextVar("c15_otel_parent", default=None)
        self.lock = Lock()
        self.remote_trace_id = None
        self.otel_trace_id = None

    @contextmanager
    def span(self, name, kind="span"):
        row = {"span_id": uuid4().hex[:16], "parent_id": self.parent.get(),
               "name": name, "kind": kind, "start_ms": (perf_counter()-self.t0)*1000,
               "status": "ok", "attrs": {}}
        token = self.parent.set(row["span_id"])
        otel_span = None
        otel_token = None
        try:
            if _otel_tracer is not None:
                from opentelemetry.context import Context
                from opentelemetry.trace import set_span_in_context
                parent = self.otel_parent.get()
                # Contexto explícito: no heredar la traza ambiental de Langfuse.
                ctx = set_span_in_context(parent, Context()) if parent is not None else Context()
                otel_span = _otel_tracer.start_span(name, context=ctx, attributes={
                    "c15.run_id": self.trace_id, "c15.kind": kind})
                otel_token = self.otel_parent.set(otel_span)
                if parent is None:
                    self.otel_trace_id = format(otel_span.get_span_context().trace_id, "032x")
            remote = (self.lf.start_as_current_observation(name=name, as_type=kind)
                      if self.lf else nullcontext(None))
            with remote as obs:
                if obs and row["parent_id"] is None:
                    self.remote_trace_id = self.lf.get_current_trace_id()
                try:
                    yield row["attrs"]
                except Exception as exc:
                    row["status"] = "error"
                    row["attrs"]["error_type"] = type(exc).__name__
                    if obs: obs.update(level="ERROR", status_message=type(exc).__name__)
                    raise
                finally:
                    # Solo metadatos de nuestros wrappers; no inputs, outputs ni excepciones completas.
                    if obs: obs.update(metadata={"run_id": self.trace_id, **row["attrs"]})
        finally:
            if otel_span is not None:
                from opentelemetry.trace import Status, StatusCode
                for key, value in row["attrs"].items():
                    if isinstance(value, (str, int, float, bool)):
                        otel_span.set_attribute("c15."+key, value)
                if row["status"] == "error" or row["attrs"].get("error_type"):
                    otel_span.set_status(Status(StatusCode.ERROR, str(row["attrs"].get("error_type", "error"))))
                # El padre puede haber completado correctamente aun si un score es 0.
                otel_span.end()
                self.otel_parent.reset(otel_token)
            row["end_ms"] = (perf_counter()-self.t0)*1000
            row["duration_ms"] = row["end_ms"]-row["start_ms"]
            self.parent.reset(token)
            with self.lock: self.rows.append(row)
