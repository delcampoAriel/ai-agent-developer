# agent_demo — el stack de un agente, de punta a punta

Agente mínimo de RR.HH. que conecta las piezas de las Clases 1–9 en un solo sistema.
Cubre los pasos 1–4 de la secuencia de construcción (config → provider → tools → loop) y deja
marcados los puntos donde se enchufan RAG, memoria y aprobación humana.

## Correr

```bash
# desde agent_demo/, con el .venv del repo
../.venv/bin/python main.py --fake                       # sin red: guion predefinido
../.venv/bin/python main.py                              # Gemini real, pregunta por defecto
../.venv/bin/python main.py "¿Cuántos días por semana puedo trabajar remoto?"
../.venv/bin/python main.py --role guest "Quiero abrir un ticket de vacaciones"
../.venv/bin/python -m pytest                            # 14 tests, sin API key
```

La API key se toma de `agent_demo/.env` o, si no existe, de `../ai_agent_project/.env`.
Cada ejecución deja su traza en `traces/<run_id>.jsonl`.

## El stack y dónde vive cada capa

```
 7. Estado y memoria      (C10–C11)  — pendiente: hoy cada run arranca sin historial
 6. Agent Loop            (C9)   agent/loop.py         decide → act → observe, con stop conditions
 5. Tools                 (C9)   agent/tools.py        ToolSpec, Registry, Policy, execute_tool
                                 agent/demo_tools.py   lookup_policy · calculator · create_ticket
 4. Capacidad RAG         (C7–8) — pendiente: reemplaza a lookup_policy como search_course()
 3. Retrieval             (C5–6, C8) — pendiente: lo usa la capa 4, no el agente
 2. I/O estructurado      (C2)   modelos Pydantic de argumentos en demo_tools.py
 1. Acceso al modelo      (C1,3,4) agent/providers.py  ModelProvider, FakeProvider, GeminiProvider
 0. Configuración         (C1,3) agent/settings.py
 ── transversal: trazas agent/tracing.py (C3) · tests tests/test_agent.py (C2, C6)
```

## Recorrido de una consulta

1. `main.py` arma el `ExecutionContext` (usuario, rol, `dry_run`). Lo define la aplicación, nunca el LLM.
2. `Policy.allowed_tools()` filtra qué Tools ve el modelo (un `guest` no ve `create_ticket`).
3. `provider.decide()` envía mensajes + declaraciones de Tools. Gemini responde texto final o una
   **propuesta** de Tool Call (Function Calling nativo; nada se ejecuta todavía).
4. `execute_tool()`: ¿existe? → validar argumentos con Pydantic → `Policy.authorize()` sobre la
   llamada concreta → handler con timeout → retry solo si es de lectura.
5. El resultado (éxito o error) vuelve como **observation** al contexto y el loop repite.
6. Corta por `final_answer`, `max_steps`, `timeout`, `budget` o `unrecoverable_error`.

## Qué demuestra cada test

| Test | Concepto |
|---|---|
| `test_two_tools_then_final_answer` | Loop multi-paso; la observation alimenta la siguiente decisión |
| `test_invalid_args_rejected_before_handler…` | Schema válido antes de ejecutar (C2/C9) |
| `test_unknown_tool_becomes_observation` | Los errores son datos, no excepciones |
| `test_guest_does_not_see_side_effect_tool…` | Availability ≠ authorization |
| `test_employee_cannot_act_on_another_employee` | La autorización depende de los argumentos |
| `test_injected_instruction_in_tool_output…` | Contenido recuperado no amplía permisos |
| `test_side_effect_runs_in_dry_run_by_default` | Side effects en dry-run |
| `test_max_steps…`, `test_tool_call_budget` | Un agente no es un `while True` |
| `test_slow_tool_times_out` | Timeout por Tool |
| `test_transient_errors_only_retried_for_read_tools` | Idempotencia: reintentar lecturas sí, acciones no |
| `test_trace_redacts_secrets` | Trazas saneadas |

## Próximos pasos (5–10 de la secuencia)

- **RAG como Tool (C5–C8):** reemplazar el handler de `lookup_policy` por uno que llame al
  `CourseSearchService` / retriever de `../ai_agent_project`. El contrato de la Tool no cambia,
  así que el loop y los tests siguen igual.
- **Respuesta final estructurada (C2):** validar la respuesta contra un schema
  (respuesta, fuentes citadas, `needs_human`) antes de devolverla.
- **Evaluación (C2, C6):** un set de 10–20 consultas con la Tool esperada y la respuesta esperada,
  corrido contra el provider real.
- **Side effects reales (C9 → C11):** clave de idempotencia en `create_ticket` y aprobación humana
  antes de ejecutar con `dry_run=False`.
- **Memoria (C10):** persistir `messages` por sesión y resumir el historial cuando crece.
