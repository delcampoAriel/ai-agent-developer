"""Capa 5 — Tools: contrato, Registry, Policy y ejecución controlada (C9).

El modelo solo *propone* una Tool Call. Este módulo decide si existe, si los argumentos
son válidos, si este actor puede ejecutarla y cómo se ejecuta (timeout, retries).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from dataclasses import dataclass
from typing import Any, Callable, Literal

from pydantic import BaseModel, ValidationError

Risk = Literal["read", "side_effect"]
Role = Literal["guest", "employee", "hr_operator"]
ErrorType = Literal["unknown_tool", "invalid_args", "not_allowed", "timeout", "tool_error"]


class ExecutionContext(BaseModel):
    """Datos confiables de la ejecución. Los define la aplicación, nunca el LLM."""
    run_id: str
    user_id: str
    role: Role = "employee"
    dry_run: bool = True


@dataclass(frozen=True)
class ToolSpec:
    """Contrato completo de una Tool: cara visible al modelo + cara operacional."""
    # Model-facing: lo único que ve el LLM para decidir.
    name: str
    description: str
    args_model: type[BaseModel]
    # Runtime-facing: lo que controla la aplicación.
    handler: Callable[[Any, ExecutionContext], dict]
    risk: Risk = "read"
    timeout_s: float = 5.0
    allowed_roles: frozenset[str] = frozenset({"guest", "employee", "hr_operator"})


class ToolResult(BaseModel):
    """Observation: forma estable para éxito y error, que vuelve al contexto del modelo."""
    ok: bool
    data: dict | None = None
    error: str | None = None
    error_type: ErrorType | None = None


class RetryableToolError(RuntimeError):
    """Falla transitoria (p. ej. HTTP 503). Solo se reintenta en Tools de lectura."""


class ToolRegistry:
    """¿Qué Tools existen? Catálogo, no permiso."""

    def __init__(self, specs: list[ToolSpec]):
        self._specs = {spec.name: spec for spec in specs}

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def all(self) -> list[ToolSpec]:
        return list(self._specs.values())


class Policy:
    """Reglas confiables de la aplicación. El texto del usuario o de un documento no las cambia."""

    def allowed_tools(self, registry: ToolRegistry, ctx: ExecutionContext) -> list[ToolSpec]:
        """Availability: qué Tools se le muestran al modelo en este contexto."""
        return [spec for spec in registry.all() if ctx.role in spec.allowed_roles]

    def authorize(self, spec: ToolSpec, args: BaseModel, ctx: ExecutionContext) -> str | None:
        """Authorization sobre la llamada concreta. Devuelve el motivo si se rechaza."""
        if ctx.role not in spec.allowed_roles:
            return f"El rol '{ctx.role}' no puede usar {spec.name}."
        # Los argumentos cambian el recurso afectado: un empleado solo actúa sobre sí mismo.
        target = getattr(args, "employee_id", None)
        if target is not None and ctx.role == "employee" and target != ctx.user_id:
            return f"Un empleado solo puede operar sobre su propio legajo ({ctx.user_id})."
        return None


def execute_tool(
    registry: ToolRegistry,
    policy: Policy,
    ctx: ExecutionContext,
    name: str,
    arguments: dict,
    *,
    max_retries: int = 1,
) -> ToolResult:
    """Valida → autoriza → ejecuta con límites. Nunca lanza: toda falla vuelve como ToolResult."""
    spec = registry.get(name)
    if spec is None:
        return ToolResult(ok=False, error_type="unknown_tool", error=f"No existe la Tool '{name}'.")

    try:
        args = spec.args_model.model_validate(arguments)
    except ValidationError as exc:
        details = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        return ToolResult(ok=False, error_type="invalid_args", error=details)

    denied = policy.authorize(spec, args, ctx)
    if denied:
        return ToolResult(ok=False, error_type="not_allowed", error=denied)

    # Reintentar una lectura es inocuo; reintentar un side effect puede duplicarlo.
    attempts = 1 + (max_retries if spec.risk == "read" else 0)
    last_error = ""
    for _ in range(attempts):
        try:
            return ToolResult(ok=True, data=_run_with_timeout(spec, args, ctx))
        except FuturesTimeout:
            return ToolResult(ok=False, error_type="timeout", error=f"{spec.name} superó {spec.timeout_s}s.")
        except RetryableToolError as exc:
            last_error = str(exc)
        except Exception as exc:  # error de negocio: el agente puede decidir una alternativa
            return ToolResult(ok=False, error_type="tool_error", error=f"{type(exc).__name__}: {exc}")
    return ToolResult(ok=False, error_type="tool_error", error=f"Falla transitoria persistente: {last_error}")


def _run_with_timeout(spec: ToolSpec, args: BaseModel, ctx: ExecutionContext) -> dict:
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        return executor.submit(spec.handler, args, ctx).result(timeout=spec.timeout_s)
    finally:
        # Al vencer el timeout dejamos de esperar; el hilo no se puede matar desde Python.
        executor.shutdown(wait=False, cancel_futures=True)
