"""Recorrido sin UI, útil para abrir código en clase.

Desde la raíz del proyecto:
  python -m scripts.recorrido_clase12
No necesita clave API. Ejecuta LangGraph real (requiere instalar requirements.txt).
"""
import asyncio
import uuid
from langgraph.types import Command
from app.graph import graph

CASES = [
    ('router -> triage','rules','No podemos cargar facturas, bloquea el cierre mensual.'),
    ('router -> knowledge','rules','¿Cómo cambio mi contraseña en el portal?'),
    ('dos workers -> fan-out','parallel','Tengo un reclamo y necesito conocer la política de devolución.'),
]

async def demo():
    for title,routing,request in CASES:
        config={'configurable':{'thread_id':uuid.uuid4().hex}}
        state=await graph.ainvoke({
            'request':request,'routing_mode':routing,'mode':'demo',
            'failure':'','requires_review':True,'worker_results':[],'trace':[],
        },config=config)
        snapshot=await graph.aget_state(config)
        # interrupt() crea checkpoint. La respuesta de ainvoke no contiene final aún.
        print('\n===',title,'===')
        print('ROUTING:',snapshot.values['route_decision'])
        print('PLAN:',[(task['agent'],task['task_id']) for task in snapshot.values['plan']['tasks']])
        print('WORKERS:',[(r['agent'],r['status'],len(r['tool_calls']))
                          for r in snapshot.values['worker_results']])
        print('CHECKPOINT:',list(snapshot.next))
        assert any(t.interrupts for t in snapshot.tasks)
        final=await graph.ainvoke(Command(resume={'decision':'approve','reviewer':'docente'}),config=config)
        print('RESULTADO:',final['final']['status'],final['final']['action'])

if __name__=='__main__':
    asyncio.run(demo())
