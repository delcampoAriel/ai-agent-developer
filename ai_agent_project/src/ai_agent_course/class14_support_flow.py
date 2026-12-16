"""Adaptador C14: invoca el orquestador C12 y la búsqueda local de C13.

No crea otro sistema multiagente ni un proveedor de correo; todos los casos
utilizan datos sintéticos de ``data/mock_gmail``. El resultado es un borrador
que todavía requiere supervisión humana antes de completar el dry-run.
"""
from __future__ import annotations
import asyncio
from ai_agent_course.multiagent import Evidence, WorkerTask, WorkerOutput, run_supervisor_workers
from ai_agent_course.support_mcp_bridge import search_support_kb


def thread_text(thread: dict) -> str:
    """Devuelve asunto + mensajes del hilo, utilizados como consulta de soporte."""
    return thread["subject"] + ". " + " ".join(str(m["body"]) for m in thread["messages"])


async def prepare_support_draft(project_dir, thread: dict) -> dict:
    """Coordina triage + knowledge y prepara un borrador con trazabilidad.

    Args:
        project_dir: Raíz del proyecto, que contiene ``data/mock_gmail``.
        thread: Correo sintético seleccionado por el alumno.
    Returns:
        Diccionario con draft, evidence, trace y origen de las capacidades.
    """
    text = thread_text(thread)

    async def triage(task: WorkerTask, _deps: list[WorkerOutput]) -> WorkerOutput:
        urgent = any(x in text.lower() for x in ("bloquea", "cierre mensual", "urgente"))
        return WorkerOutput(task_id=task.task_id, role="triage", status="success",
                            summary=f"intent=soporte; urgency={'alta' if urgent else 'media'}",
                            confidence=0.9)

    async def knowledge(task: WorkerTask, _deps: list[WorkerOutput]) -> WorkerOutput:
        # La búsqueda de C13 es síncrona; no bloqueamos el loop de C12.
        result = await asyncio.to_thread(search_support_kb, project_dir, text, top_k=2)
        if not result.hits:
            return WorkerOutput(task_id=task.task_id, role="knowledge", status="partial",
                                summary="No hay evidencia en la base", confidence=0,
                                open_questions=["Escalar: falta información respaldada"])
        hit = result.hits[0]
        return WorkerOutput(task_id=task.task_id, role="knowledge", status="success",
                            summary=hit.content, confidence=0.85,
                            evidence=[Evidence(claim=hit.content, source=hit.source,
                                               locator=hit.locator)])

    async def writer(task: WorkerTask, deps: list[WorkerOutput]) -> WorkerOutput:
        kb = next((out for out in deps if out.role == "knowledge"), None)
        evidence = list(kb.evidence) if kb else []
        if not kb or kb.status != "success" or not evidence:
            draft = "No hay evidencia suficiente. Escalaremos este caso antes de responder."
            status = "partial"
        else:
            ref = evidence[0]
            draft = (f"Gracias por escribirnos. Según {ref.source}, sección {ref.locator}, "
                     "preparamos una propuesta para revisión humana. "
                     "Este borrador todavía no se envió.")
            status = "success"
        return WorkerOutput(task_id=task.task_id, role="writer", status=status,
                            summary=draft, evidence=evidence, confidence=0.8 if evidence else 0,
                            assumptions=["requires_human=true"])

    plan = [
        WorkerTask(task_id="triage", role="triage", objective="Clasificar la urgencia del correo",
                   success_criteria=["urgencia identificada"]),
        WorkerTask(task_id="knowledge", role="knowledge", objective="Buscar respaldo en C13",
                   success_criteria=["evidencia o abstención explícita"]),
        WorkerTask(task_id="writer", role="writer", objective="Preparar borrador para revisión",
                   success_criteria=["borrador o abstención"], depends_on=["triage", "knowledge"]),
    ]
    # Aquí se llama literalmente a la función que se persistió en la clase 12.
    result = await run_supervisor_workers(
        plan, {"triage": triage, "knowledge": knowledge, "writer": writer},
        max_concurrency=2, timeout_s=8,
    )
    output = result["outputs"]["writer"]
    return {
        "draft": output.summary,
        "status": output.status,
        "evidence": [e.model_dump() for e in output.evidence],
        "trace": result["trace"],
        "engine": "C12.run_supervisor_workers",
        "retrieval": "C13.search_support_kb (modo local; no transporte MCP remoto)",
    }
