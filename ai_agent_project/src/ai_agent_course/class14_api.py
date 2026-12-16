"""FastAPI C14: traducción de HTTP a las operaciones del servicio de aplicación."""
from __future__ import annotations
import json
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from ai_agent_course.hitl import DecisionMismatchError, InvalidTransitionError
from ai_agent_course.class14_service import CourseApplication

PROJECT_DIR = Path(os.getenv("C14_PROJECT_DIR", Path(__file__).resolve().parents[2]))
STORE_PATH = Path(os.getenv("C14_STORE_PATH", PROJECT_DIR / "runtime" / "class14_runs.json"))
service = CourseApplication(PROJECT_DIR, STORE_PATH)
app = FastAPI(title="Clase 14 - API del agente incremental", version="1.0",
              description="C11+C12+C13 publicados como aplicación. Dry-run, sin Gmail real.")


class StartRun(BaseModel):
    thread_id: str = Field(min_length=1)
    user_message: str = Field(default="Preparar una respuesta con evidencia", min_length=3)


class HumanDecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|edit|reject)$")
    actor: str = Field(min_length=2)
    action_id: str
    proposal_version: int = Field(ge=1)
    args_hash: str
    edited_args: dict | None = None
    comment: str = ""


def to_http_error(exc: Exception) -> HTTPException:
    """Traduce errores de dominio: inexistente = 404, conflicto = 409."""
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail="No existe el recurso")
    if isinstance(exc, (ValueError, InvalidTransitionError, DecisionMismatchError)):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=500, detail="Error interno")

#Decoradaro de Fast API
@app.get("/health/live", tags=["salud"])
def health_live():
    return {"status": "ok"}


@app.get("/health/ready", tags=["salud"])
def health_ready():
    try:
        return {"status": "ready", "cases": len(service.cases())}
    except (FileNotFoundError, OSError):
        raise HTTPException(status_code=503, detail="No hay corpus disponible")


@app.get("/cases", tags=["casos"])
def cases():
    return service.cases()


@app.post("/runs", status_code=201, tags=["ejecuciones"])
async def start_run(payload: StartRun):
    try:
        return (await service.start(payload.thread_id, payload.user_message)).model_dump()
    except (KeyError, ValueError, InvalidTransitionError) as exc:
        raise to_http_error(exc) from exc


@app.get("/runs/{run_id}", tags=["ejecuciones"])
def get_run(run_id: str):
    try:
        return service.read(run_id).model_dump()
    except KeyError as exc:
        raise to_http_error(exc) from exc


@app.post("/runs/{run_id}/decisions", tags=["supervision"])
def decision(run_id: str, payload: HumanDecisionIn):
    try:
        return service.decide(run_id, payload.model_dump()).model_dump()
    except (KeyError, ValueError, InvalidTransitionError, DecisionMismatchError) as exc:
        raise to_http_error(exc) from exc


@app.post("/runs/{run_id}/resume", tags=["supervision"])
def resume(run_id: str):
    try:
        return service.resume(run_id).model_dump()
    except (KeyError, ValueError, InvalidTransitionError) as exc:
        raise to_http_error(exc) from exc


@app.get("/runs/{run_id}/events", tags=["observación"])
def events(run_id: str):
    try:
        return service.events(run_id)
    except KeyError as exc:
        raise to_http_error(exc) from exc


@app.get("/runs/{run_id}/events/stream", tags=["observación"])
def replay_events(run_id: str):
    """Serializa eventos YA PERSISTIDOS como SSE; el stream termina."""
    try:
        snapshot = service.events(run_id)
    except KeyError as exc:
        raise to_http_error(exc) from exc

    def encode_events():
        for event in snapshot:
            yield ("event: " + event["event"] + "\n" + "data: " +
                   json.dumps(event, ensure_ascii=False) + "\n\n")

    return StreamingResponse(encode_events(), media_type="text/event-stream")
