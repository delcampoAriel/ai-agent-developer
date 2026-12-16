"""Punto de entrada: arma el stack completo y ejecuta una consulta.

    python main.py --fake                                # sin API key: guion predefinido
    python main.py "Tengo 21 días y usé 8, ¿cuántos me quedan? ¿Puedo pasarlos al año que viene?"
    python main.py --role guest "Quiero abrir un ticket de vacaciones"
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

from agent.demo_tools import build_registry
from agent.loop import run_agent
from agent.providers import Decision, FakeProvider, GeminiProvider
from agent.settings import DEMO_DIR, load_settings
from agent.tools import ExecutionContext, Policy
from agent.tracing import Tracer

DEFAULT_QUESTION = "Tengo 21 días de vacaciones y usé 8. ¿Cuántos me quedan y puedo pasarlos al año que viene?"

FAKE_SCRIPT = [
    Decision(tool_name="lookup_policy", arguments={"topic": "vacaciones"}),
    Decision(tool_name="calculator", arguments={"a": 21, "b": 8, "op": "subtract"}),
    Decision(final_answer=(
        "Te quedan 13 días. Podés trasladar hasta 5 al año siguiente con aprobación de tu líder; "
        "vencen el 31 de marzo. Fuente: politicas/vacaciones.md"
    )),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo del stack de un agente (C1–C9).")
    parser.add_argument("question", nargs="?", default=DEFAULT_QUESTION)
    parser.add_argument("--fake", action="store_true", help="Usar FakeProvider guionado (sin red).")
    parser.add_argument("--role", default="employee", choices=["guest", "employee", "hr_operator"])
    parser.add_argument("--user-id", default="E123")
    args = parser.parse_args()

    settings = load_settings()
    if args.fake:
        provider = FakeProvider(FAKE_SCRIPT)
    else:
        if settings.gemini_api_key is None:
            raise SystemExit("Falta GEMINI_API_KEY (agent_demo/.env o ai_agent_project/.env). Probá con --fake.")
        provider = GeminiProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model=settings.gemini_model,
            temperature=settings.temperature,
        )

    ctx = ExecutionContext(run_id=uuid.uuid4().hex[:12], user_id=args.user_id, role=args.role, dry_run=True)
    trace_path = DEMO_DIR / "traces" / f"{ctx.run_id}.jsonl"

    result = run_agent(
        args.question,
        provider=provider,
        registry=build_registry(),
        policy=Policy(),
        ctx=ctx,
        tracer=Tracer(trace_path),
        max_steps=settings.agent_max_steps,
        max_seconds=settings.agent_max_seconds,
        max_tool_calls=settings.agent_max_tool_calls,
    )

    print(f"Pregunta: {args.question}\n")
    for i, call in enumerate(result.tool_calls, start=1):
        print(f"[{i}] {call['tool']}({json.dumps(call['arguments'], ensure_ascii=False)})")
        print(f"    → {json.dumps(call['result'], ensure_ascii=False)}")
    print(f"\nRespuesta ({result.stop_reason}, {result.steps} pasos):\n{result.answer}")
    print(f"\nTraza: {Path(trace_path).relative_to(DEMO_DIR)}")


if __name__ == "__main__":
    main()
