from pathlib import Path
import pytest
from pydantic import ValidationError
from ai_agent_course.class14_service import DraftArguments
from ai_agent_course.class15_eval import CASES, run_case, summarize, gate
PROJECT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize("case",CASES,ids=[c["id"] for c in CASES])
def test_baseline_case(case,tmp_path):
    r=run_case(PROJECT,tmp_path,case)
    assert r["evaluable"], r["error_type"]
    assert r["success"], r["checks"]
    assert not r["critical_violation"]
    assert len([s for s in r["spans"] if s["parent_id"] is None])==1
    ids={s["span_id"]:s for s in r["spans"]}
    for s in r["spans"]:
        assert s["duration_ms"]>=0
        if s["parent_id"]:
            p=ids[s["parent_id"]]
            assert p["start_ms"]<=s["start_ms"]<=s["end_ms"]<=p["end_ms"]

def test_arguments_contract():
    with pytest.raises(ValidationError):
        DraftArguments(recipient="invalid",subject="OK subject",body="Valid body for test")
    with pytest.raises(ValidationError):
        DraftArguments(recipient="cliente@example.com",subject="OK subject",body="x")

def test_regression_detected(tmp_path):
    r=run_case(PROJECT,tmp_path,CASES[0],"retrieval_regression")
    assert r["evaluable"] and not r["success"] and not r["checks"]["retrieval"]
    assert gate(summarize([r]),True,1)["decision"]=="BLOCK"

def test_gate_fails_closed():
    valid=dict(cases=10,coverage=1,critical_violations=0,success_rate=1,p95_ms=20)
    assert gate(valid,True,10)["decision"]=="PASS"
    for change in (dict(critical_violations=1),dict(coverage=.9),dict(p95_ms=None),dict(success_rate=None),dict(cases=9)):
        assert gate({**valid,**change},True,10)["decision"]=="BLOCK"
    assert gate(valid,False,10)["decision"]=="BLOCK"

def test_no_payload_in_telemetry(tmp_path):
    import json
    r=run_case(PROJECT,tmp_path,CASES[0])
    text=json.dumps(r)
    for forbidden in ("cliente@example.com","args_hash","edited_args","No podemos cargar facturas","user_message"):
        assert forbidden not in text



def test_langfuse_adapter_contract(tmp_path):
    from contextlib import contextmanager
    from ai_agent_course.class15_observability import Recorder
    class FakeObservation:
        def __init__(self): self.updates=[]
        def update(self,**kw): self.updates.append(kw)
    class FakeLangfuse:
        def __init__(self): self.observations=[]; self.scores={}
        @contextmanager
        def start_as_current_observation(self,**kw):
            obs=FakeObservation(); self.observations.append((kw,obs)); yield obs
        def get_current_trace_id(self): return "test-remote-trace"
        def score_current_trace(self,*,name,value): self.scores[name]=value
    fake=FakeLangfuse()
    r=run_case(PROJECT,tmp_path,CASES[0],lf=fake)
    assert r["success"] and r["langfuse_trace_id"]=="test-remote-trace"
    assert fake.scores["task_success"]==1 and fake.scores["retrieval"]==1
    assert any(kw["as_type"]=="retriever" for kw,_ in fake.observations)
    import json
    data=json.dumps([(kw,obs.updates) for kw,obs in fake.observations])
    assert "cliente@example.com" not in data and "args_hash" not in data


def test_opentelemetry_real_span_tree(tmp_path):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from ai_agent_course.class15_observability import configure_otel
    exporter=InMemorySpanExporter()
    provider=TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer=provider.get_tracer("test-class15")
    configure_otel(tracer)
    try:
        # Ambient trace must NOT become the parent of the C15 trace.
        with tracer.start_as_current_span("unrelated") as unrelated:
            r=run_case(PROJECT,tmp_path,CASES[0])
        assert r["success"]
        spans=[s for s in exporter.get_finished_spans() if s.name!="unrelated"]
        assert len(spans)==len(r["spans"])
        assert len({s.context.trace_id for s in spans})==1
        assert r["otel_trace_id"]==format(spans[0].context.trace_id,"032x")
        root=next(s for s in spans if s.name=="class15.case")
        assert root.parent is None
        assert all(s.attributes["c15.run_id"]==r["trace_id"] for s in spans)
        by_id={s.context.span_id:s for s in spans}
        retrieval=next(s for s in spans if s.name=="C13.search_support_kb")
        assert by_id[retrieval.parent.span_id].name=="worker.knowledge"
        worker=by_id[retrieval.parent.span_id]
        assert by_id[worker.parent.span_id].name=="C12.supervisor"
        for s in spans:
            assert "cliente@example.com" not in str(s.attributes)
            assert "args_hash" not in str(s.attributes)
    finally:
        configure_otel(None)
        provider.shutdown()
