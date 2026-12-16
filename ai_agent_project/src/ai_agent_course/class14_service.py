"""Servicio de aplicación C14: orquesta operaciones del dominio existente.

``hitl.py`` es la fuente de verdad para estados, versiones y hash. La clase 14
solo añade una fachada para los clientes HTTP. El JSON es didáctico: la
sincronización sirve únicamente para un proceso y un worker.
"""
from __future__ import annotations
import threading
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field
from ai_agent_course.hitl import (
    AgentRunState, JsonCheckpointStore, add_event, apply_human_decision,
    canonical_hash, mark_policy_authorized, prepare_action,
)
from ai_agent_course.support_case import load_support_case
from ai_agent_course.class14_support_flow import prepare_support_draft


class DraftArguments(BaseModel):
    """Contrato de la única acción permitida: guardar un borrador de prueba."""
    model_config = ConfigDict(extra="forbid", strict=True)
    recipient: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=5000)


class CourseApplication:
    """Fachada común utilizada por FastAPI, pruebas y clientes externos.

    Args:
        project_dir: Proyecto C11–C13 con el caso de soporte sintético.
        store_path: Ruta al JSON de checkpoints de C11, fuera del código fuente.
    """
    def __init__(self, project_dir: str | Path, store_path: str | Path):
        self.project_dir = Path(project_dir).resolve()
        self.store = JsonCheckpointStore(store_path)
        # RLock no reemplaza una base transaccional entre procesos distintos.
        self.lock = threading.RLock()

    def cases(self) -> list[dict]:
        """Lista los correos sintéticos disponibles para elegir desde la UI."""
        threads, _ = load_support_case(self.project_dir)
        return [{"thread_id": t["thread_id"], "subject": t["subject"]} for t in threads]

    async def start(self, thread_id: str, user_message: str) -> AgentRunState:
        """Crea un run nuevo y lo deja detenido en el HITL original de C11."""
        threads, _ = load_support_case(self.project_dir)
        thread = next((t for t in threads if t["thread_id"] == thread_id), None)
        if thread is None:
            raise KeyError(f"Caso desconocido: {thread_id}")
        result = await prepare_support_draft(self.project_dir, thread)
        state = AgentRunState(thread_id=thread_id, user_message=user_message,
                              context_capsule={"class14_support": result})
        state = prepare_action(
            state, tool_name="create_draft",
            args={"recipient": "cliente@example.com", "subject": thread["subject"],
                  "body": result["draft"]},
            rationale="Borrador respaldado por C12/C13 pendiente de aprobación",
            evidence_used=[f"{e['source']}#{e['locator']}" for e in result["evidence"]],
            risk_level="medium",
        )
        with self.lock:
            return self.store.save(state)

    def read(self, run_id: str) -> AgentRunState:
        """Recupera el checkpoint persistido por run_id."""
        with self.lock:
            return self.store.load(run_id)

    def decide(self, run_id: str, payload: dict) -> AgentRunState:
        """Aplica approve/edit/reject VALIDANDO la versión y el hash de C11."""
        with self.lock:
            state = self.store.load(run_id)
            state = apply_human_decision(state, payload,
                                         editable_fields={"subject", "body"})
            return self.store.save(state)

    def resume(self, run_id: str) -> AgentRunState:
        """Revalida la aprobación y finaliza el dry-run sin enviar correos."""
        with self.lock:
            state = self.store.load(run_id)
            if state.status != "approved_pending_policy":
                raise ValueError("El run no está aprobado o ya terminó")
            action, decision = state.pending_action, state.last_decision
            if not (action and decision and decision.decision == "approve"
                    and action.action_id == decision.action_id
                    and action.version == decision.proposal_version
                    and action.args_hash == decision.args_hash
                    and canonical_hash(action.args) == action.args_hash):
                raise ValueError("Los argumentos ya no coinciden con lo aprobado")
            # Control local acotado a create_draft. No se atribuye al gate de C9.
            if action.tool_name != "create_draft":
                raise ValueError("Sólo está permitida la acción create_draft")
            if action.args.get("recipient") != "cliente@example.com":
                raise ValueError("No se puede modificar el destinatario de prueba")
            validated_args = DraftArguments.model_validate(action.args).model_dump()
            if canonical_hash(validated_args) != action.args_hash:
                raise ValueError("La validación cambió los argumentos aprobados")
            state = mark_policy_authorized(state, validated_args=validated_args)
            add_event(state, "dry_run_completed", email_sent=False)
            state.result = {"status": "completed", "email_sent": False,
                            "draft": dict(action.args), "note": "Dry-run; sin Gmail"}
            state.status = "completed"  # Valor terminal ya definido en C11.
            return self.store.save(state)

    def events(self, run_id: str) -> list[dict]:
        """Devuelve los eventos del run; replay, no publicación en vivo."""
        return self.read(run_id).events
