# Mapa de código · C2 a C12

```text
POST /api/run (app/main.py)
    │  request, execution mode, routing mode
    ▼
StateGraph (app/graph.py)
    │
    ├── supervisor(state)
    │   ├── rules ──► rules_route (app/routing.py, Python puro)
    │   ├── llm ────► ask_llm → RouteDecision (app/llm.py)
    │   └── parallel► SupervisorPlan (reglas o LLM)
    │
    ├── dispatch(state)                 ← nodo REAL de LangGraph
    │   └── dispatch_edges(state) ──► Send('triage', ...) y/o Send('knowledge', ...)
    │
    ├── triage ───────────────┐         ← agentes (app/agents.py)
    │   ├── load_skill()      │
    │   ├── ask_llm() / regla │
    │   └── REGISTRY.execute()│         ← C9: tool validada + permisos
    ├── knowledge ────────────┤
    │   ├── load_skill()      │
    │   ├── ask_llm() / regla │
    │   └── REGISTRY.execute()│
    │                         ▼
    ├── writer ◄────── worker_results (reducer operator.add)
    ├── review ─────── interrupt() / Command(resume=...)  ← C11
    └── finalize ──── mock, no envía correo
```

## Quién controla la ejecución

| Capa | Decide | NO hace |
|---|---|---|
| LLM | qué agente recomendar o tool pedir (si se habilita) | ejecutar Python ni saltarse contratos |
| Agent loop | qué decisiones validar y qué tools ejecutar según skill | cambiar aristas de LangGraph por sí solo |
| ToolRegistry | parámetros/permisos, ejecución concreta | planificar flujos multiagente |
| Skill loader | instrucciones, recursos y herramientas habilitadas según rol | ejecutar herramientas o crear roles nuevos |
| LangGraph | orden, rutas condicionales, estado, paralelismo, pausa | reemplazar al LLM ni decidir semántica de solicitudes |

## Dónde conectar contenido previo

- C2: `RouteDecision`, `SupervisorPlan`, `AgentDecision` son contratos Pydantic, no texto libre.
- C5–C8: intercambiar implementación de `search_policy` por un adaptador de retrieval real, manteniendo su contrato.
- C9: `app/tools.py` y `app/agents.py` ofrecen un ciclo con límites y permisos (sin native function calling).
- C10: `skills/<nombre>/` tiene manifiesto, instrucciones, ejemplos y recursos. Se carga al ejecutar su rol.
- C11: `LabState`, checkpointer `InMemorySaver`, `interrupt` y `Command`.
- C12: `RouteDecision`, `SupervisorPlan`, `Send`, reducers, workers y writer.
- C13: `clase13_mcp_agente.ipynb` reemplaza las tools locales de `knowledge` por un cliente de servidor MCP (`kb_server.py`), sin cambiar `graph.py`.

**No procesar emails reales ni exponer este servicio sin auth:** ejemplos y corpus son ficticios.
