# LangGraph Agent Lab v3 · ITBA · Clase 12 y 13

> **Versión para la Clase 13.** Es el agente de la Clase 12 con tres agregados: `app/agents.py` espera las tools asíncronas, `app/tools.py` permite cambiar quién ejecuta una tool y `app/llm.py` suma Claude. La integración con MCP se hace desde `clase13_mcp_agente.ipynb`. La web de esta carpeta corre la búsqueda local, sin MCP.

**Aplicación web de enseñanza** para separar responsabilidades de **LangGraph, LLM, agente, tool y skill**. Evoluciona el caso transversal de soporte que se trabaja en C9–C12. Implementado en Python, FastAPI, LangGraph, HTML/JS, Pydantic y Gemini/DeepSeek opcional.

## Ejecutar desde VS Code en Windows

1. Descomprimir ZIP y abrir la carpeta `langgraph_agent_lab_c12_v3` en VS Code.
2. Con Python 3.11 o 3.12 instalado:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

3. Entrar en **http://localhost:8000**. No usar Live Server de VS Code ni abrir el HTML directamente: lo sirve FastAPI.

Si PowerShell bloquea la activación: `\.venv\Scripts\python.exe -m uvicorn app.main:app --reload` y, previamente, `\.venv\Scripts\python.exe -m pip install -r requirements.txt`.

Linux/macOS: `python3 -m venv .venv`, `source .venv/bin/activate` y después los dos últimos comandos.

## Dos controles independientes

**Modo de ejecución**: `didáctico` ejecuta LangGraph y las herramientas reales **sin llamar a ningún LLM**; `agéntico` llama al LLM para decisiones de herramientas, y para la redacción.

**Política de coordinación**:

| Opción | Autor de la decisión | Workers activados | Requiere API key |
|---|---|---|---|
| 1. Router por reglas | `rules_route()` Python | Triage, Knowledge o ambos | No (si ejecución didáctica) |
| 2. Router por LLM | `RouteDecision` Pydantic del modelo | Triage, Knowledge o ambos | **Sí** (exige ejecución agéntica) |
| 3. Supervisor paralelo | `SupervisorPlan` fijo en didáctico o escrito por el LLM en agéntico | **Los dos**, concurrentes | Solo para ejecución agéntica |

En las tres variantes **LangGraph ejecuta de verdad el grafo**, sin simular transiciones. `dispatch` es un **nodo real**; `dispatch_edges()` es la función de routing que genera objetos `Send`. Con dos ramas, `operator.add` reúne `worker_results` antes del writer; con una rama la otra no se ejecuta.

### Conectar un LLM

Copiar `.env.example` a `.env` y completar `GEMINI_API_KEY`, `DEEPSEEK_API_KEY` o `ANTHROPIC_API_KEY`. Cambiar `LLM_PROVIDER=gemini`, `LLM_PROVIDER=deepseek` o `LLM_PROVIDER=anthropic`. La web solo admite Gemini y DeepSeek. Para Gemini el modelo predeterminado es el mismo **`gemini-3.1-flash-lite`** del material actual; es configurable.

Para mostrar previews de entradas e instrucciones de modelo en la traza, activar `LAB_TRACE_PROMPTS=1` **solo en localhost y con los datos ficticios**. Por defecto quedan ocultas. Nunca subir `.env` al campus ni proyectar las claves. `app/llm.py` utiliza JSON estructurado y validación Pydantic. **No usa el function-calling nativo del proveedor**; el código decide cuándo y cómo ejecutar tools, igual que el agente explícito de C9. El modo agéntico consume tokens y depende de la disponibilidad del proveedor.

## Mapa de archivos

| Archivo | Responsabilidad | Clase |
|---|---|---|
| `app/contracts.py` | `RouteDecision`, `SupervisorPlan`, `AgentDecision`, `WorkerResult` | 2, 9, 12 |
| `app/routing.py` | decisión determinística, construcción de tareas válidas | 9, 12 |
| `app/graph.py` | `StateGraph`, nodos, `Send`, `operator.add`, HITL | 11, 12 |
| `app/llm.py` | cliente LLM, output estructurado, uso/latencia | 2, 3 |
| `app/agents.py` | agent loop: decidir → ejecutar tool → observar → terminar | 9, 10 |
| `app/tools.py` | registry, schemas, validación, tools de lectura | 9 |
| `app/skills.py` y `skills/*/` | manifiesto, instrucciones, ejemplos, recursos | 10 |
| `app/main.py` | API FastAPI, SSE, reanudación | 11, 12 (anticipa 14) |
| `static/index.html` | grafo, trazas y panel de inspección | demo docente |
| `scripts/recorrido_clase12.py` | ejecuta tres rutas desde consola sin UI ni credenciales | laboratorio |
| `notebooks/clase12_langgraph_laboratorio.ipynb` | notebook guiado con rutas, skills, tools, estado, HITL | 9–12 |
| `docs/GUIA_DOCENTE.md` | demo de 25–35 minutos + ejercicios | planificación docente |
| `docs/MAPA_CODIGO.md` | quién hace qué, por componente y clase | documentación |

## Demostración rápida

1. Seleccionar **Didáctico + Router por reglas**. Solicitud: «El portal no funciona y bloquea el cierre». La rama Knowledge queda inactiva; Triage llama `classify_triage`.
2. Cambiar solicitud a «¿Cómo cambio mi contraseña?». Se ejecuta **solo Knowledge** y `search_policy` busca evidencia.
3. Pasar a **Didáctico + Supervisor paralelo**. Ambos specialists; observar que `worker_results` tiene dos entradas.
4. Si hay credenciales, seleccionar **Agéntico + Router por LLM**. Observar `llm_called`, `route_decided (decision_source=LLM)`, `agent_decision`, `tool_called`, `tool_returned`.
5. Activar **falla de Knowledge** en paralelo y permitir HITL. Aprobar, editar o rechazar. El estado queda en RAM con `thread_id`, vuelve a `review()` en la reanudación.

**Alternativa consola:**

```powershell
python -m scripts.recorrido_clase12
python -m pytest -q
```

## Límites deliberados (no exagerar capacidades)

- `search_policy` es **retrieval léxico sobre Markdown con fuente**, no RAG vectorial ni Agentic RAG; puede reemplazarse por el retriever C6–C8 sin cambiar el contrato de la tool.
- El email es un **borrador local simulado**, no se envía, no se accede a Gmail y no hay A2A entre procesos.
- En modo didáctico las «decisiones» del worker son reglas, no inferencias reales del modelo.
- `InMemorySaver` es **checkpoint de proceso**, pierde datos al reiniciar; no sustituye memoria durable de C10 ni persistencia productiva.
- API sin autenticación: usar **solo localmente** con datos ficticios. Para compartir con 100 alumnos habría que añadir autenticación, límites, rate limiting, aislamiento de sesiones y un saver durable.
- Tests sin LangGraph pueden correr con dependencias mínimas; los tests reales del grafo se saltan si LangGraph no está instalado. Ejecutar un smoke test local con `python -m pytest -q` antes de clase.
- Requiere Python compatible con las versiones instaladas y conectividad para la instalación de paquetes.

Documentación oficial: [LangGraph (Graph API)](https://docs.langchain.com/oss/python/langgraph/graph-api), [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).
