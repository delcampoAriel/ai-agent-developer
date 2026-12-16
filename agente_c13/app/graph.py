"""C11/C12 · LangGraph ejecuta el orden, Send, reducers, checkpoint e interrupt.

El LLM NO vive dentro del framework: lo invocan supervisor, workers y writer.
El supervisor puede seleccionar 1 o 2 especialistas; solo el modo 'parallel'
exige ambos. dispatch() es un nodo real y dispatch_edges() genera los Send.
"""
from __future__ import annotations
import asyncio
import operator
import time
from typing import Annotated, TypedDict
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Send, interrupt
from .agents import run_agent
from .contracts import RouteDecision, WorkerTask, SupervisorPlan, WorkerResult, DraftResult
from .events import emit
from .llm import ask_llm
from .routing import rules_route,build_plan

class LabState(TypedDict,total=False):
    request: str
    mode: str                          # demo o real: ¿hay llamadas a LLM?
    routing_mode: str                  # rules, llm, parallel: ¿quién elige workers?
    failure: str
    requires_review: bool
    task: dict                         # state aislado de cada Send
    route_decision: dict               # C2: contrato validado del router
    plan: dict                         # C12: contratos de delegación
    worker_results: Annotated[list[dict],operator.add]  # fan-in concurrente
    trace: Annotated[list[dict],operator.add]
    draft: dict
    approval: dict
    final: dict

async def supervisor(state:LabState)->dict:
    start=time.perf_counter()
    emit('supervisor','node_started',routing_mode=state['routing_mode'])
    routing=state['routing_mode']
    if routing=='rules':
        decision=rules_route(state['request'])
        plan=build_plan(state['request'],decision)
        source='rules'
    elif routing=='llm':
        # LLM recomienda ruta estructurada. Sólo el runtime decide si es válida.
        decision=await ask_llm('supervisor',
            'Clasificás solicitudes de soporte. Elegí solo los especialistas necesarios: '
            'triage para incidentes, fallos y urgencia; knowledge para políticas, procedimientos '
            'y documentación. Elegí ambos ÚNICAMENTE si se necesitan ambas capacidades. '
            'No inventes roles. Justificá brevemente la elección.',
            {'request':state['request'], 'allowed_agents':['triage','knowledge']},RouteDecision)
        decision=RouteDecision.model_validate(decision.model_dump())
        plan=build_plan(state['request'],decision)
        source='LLM'
    elif routing=='parallel':
        source='LLM' if state['mode']=='real' else 'fixed_demo'
        if state['mode']=='real':
            plan=await ask_llm('supervisor',
                'Sos un supervisor que divide el trabajo en EXACTAMENTE dos tareas '
                'independientes: una para triage y otra para knowledge. '
                'No ejecutes tools. Incluí criterios de éxito medibles, máximo 3 pasos por tarea.',
                {'request':state['request'],'allowed_agents':['triage','knowledge']},SupervisorPlan)
            plan=SupervisorPlan.model_validate(plan.model_dump())
            if {t.agent for t in plan.tasks}!={'triage','knowledge'}:
                raise ValueError('Modo paralelo requiere triage y knowledge; el plan LLM es inválido')
        else:
            await asyncio.sleep(.12)
            plan=build_plan(state['request'],RouteDecision(
                selected_agents=['triage','knowledge'],
                rationale='Plan fijo didáctico: ambas tareas independientes se delegan en paralelo.'))
        decision=RouteDecision(selected_agents=[t.agent for t in plan.tasks],
                                rationale=plan.rationale)
    else:
        raise ValueError('routing_mode desconocido')
    # En modo didáctico NUNCA se afirma que habló el LLM.
    emit('supervisor','route_decided',selected_agents=decision.selected_agents,
         rationale=decision.rationale,decision_source=source)
    emit('supervisor','plan_created',plan=plan.model_dump())
    emit('supervisor','node_completed')
    return {'route_decision':decision.model_dump(),'plan':plan.model_dump(),
            'trace':[{'node':'supervisor','decision_source':source,
                      'selected_agents':decision.selected_agents,
                      'latency_ms':round((time.perf_counter()-start)*1000)}]}

def dispatch(state:LabState)->dict:
    """Nodo real: separa planificación de entrega de tareas."""
    plan=SupervisorPlan.model_validate(state['plan'])
    emit('dispatch','node_started',task_count=len(plan.tasks))
    emit('dispatch','fan_out',tasks=[t.model_dump() for t in plan.tasks])
    emit('dispatch','node_completed')
    return {'trace':[{'node':'dispatch','tasks':len(plan.tasks)}]}

def dispatch_edges(state:LabState)->list[Send]:
    """LangGraph interpreta los Send; el LLM no puede ejecutar ni elegir nombres arbitrarios."""
    plan=SupervisorPlan.model_validate(state['plan'])
    return [Send(task.agent,{'task':task.model_dump(),'request':state['request'],
                             'mode':state['mode'],'failure':state.get('failure','')})
            for task in plan.tasks]

async def worker(state:LabState,role:str)->dict:
    task=WorkerTask.model_validate(state['task'])
    if task.agent!=role: raise ValueError('La tarea se envió al especialista equivocado')
    result=await run_agent(task,state['request'],state['mode'],state.get('failure',''))
    return {'worker_results':[result.model_dump()],
            'trace':[{'node':role,'status':result.status,'latency_ms':result.latency_ms}]}

async def triage(state:LabState):return await worker(state,'triage')
async def knowledge(state:LabState):return await worker(state,'knowledge')

async def writer(state:LabState)->dict:
    start=time.perf_counter()
    results=[WorkerResult.model_validate(r) for r in state.get('worker_results',[])]
    expected={t.agent for t in SupervisorPlan.model_validate(state['plan']).tasks}
    if {r.agent for r in results} != expected:
        raise ValueError('Fan-in incompleto: la lista de resultados no coincide con el plan')
    # Reducers combinan sin garantizar orden de llegada. Orden estable para el prompt.
    results.sort(key=lambda r:r.agent)
    emit('writer','node_started',received_workers=[r.agent for r in results])
    issues=[r.agent for r in results if r.status!='success']
    if state['mode']=='real':
        draft=await ask_llm('writer',
            'Sos el redactor final de una respuesta de soporte. No tenés tools. '
            'Usá SOLAMENTE lo que aportaron los especialistas. No agregues documentación '
            'no recuperada; indicá incertidumbres y fuentes. Si algo falló, estado partial. '
            'No afirmes haber enviado ningún correo.',
            {'request':state['request'],'routing_mode':state['routing_mode'],
             'worker_results':[r.model_dump() for r in results]},DraftResult)
        if issues:
            draft.status='partial'
            draft.missing_information.extend('Verificar especialista: '+x for x in issues)
    else:
        await asyncio.sleep(.12)
        summaries='\n'.join(f'- {r.agent}: {r.summary}' for r in results)
        cites=sorted({str(e.get('source')) for r in results for e in r.evidence if e.get('source')})
        evidence='; '.join(cites) if cites else 'Sin fuentes disponibles'
        draft=DraftResult(subject='Borrador de soporte · Ejemplo didáctico',
            body=(f'Hola, gracias por tu consulta.\n\n{state["request"]}\n\n'
                  f'Información trabajada por especialistas:\n{summaries}\n\n'
                  f'Fuentes y referencias: {evidence}\n\n'
                  'Esta respuesta es preliminar y debe verificarse antes de utilizarse.\n\nSaludos, Soporte'),
            status='partial' if issues else 'complete',
            missing_information=[f'Revisar resultado de {x}' for x in issues])
    emit('writer','node_completed',draft=draft.model_dump())
    return {'draft':draft.model_dump(),
            'trace':[{'node':'writer','status':draft.status,
                      'latency_ms':round((time.perf_counter()-start)*1000)}]}

def review(state:LabState)->dict:
    # Nota C11: este nodo vuelve a empezar cuando se reanuda interrupt(); evitar efectos secundarios antes.
    emit('review','node_started')
    if state.get('requires_review',True):
        decision=interrupt({'kind':'human_review','draft':state['draft'],
                            'choices':['approve','edit','reject']})
    else:
        decision={'decision':'approve','reviewer':'auto - sólo demostración'}
    if decision.get('decision') not in {'approve','edit','reject'}:
        raise ValueError('Decisión HITL inválida')
    if decision['decision']=='edit' and not str(decision.get('edited_text','')).strip():
        raise ValueError('Texto editado obligatorio')
    emit('review','node_completed',decision=decision['decision'])
    return {'approval':decision,'trace':[{'node':'review','decision':decision['decision']}]}

def finalize(state:LabState)->dict:
    emit('finalize','node_started')
    choice=state['approval']['decision']
    body=state['approval'].get('edited_text') if choice=='edit' else state['draft']['body']
    final={'status':'cancelled' if choice=='reject' else 'completed',
           'action':'cancelled' if choice=='reject' else 'saved_locally_mock',
           'body':None if choice=='reject' else body,
           'note':'No se envía email ni se llama a sistemas externos.'}
    emit('finalize','node_completed',result=final)
    return {'final':final,'trace':[{'node':'finalize','status':final['status']}]}

def build_graph():
    builder=StateGraph(LabState)
    builder.add_node('supervisor',supervisor)
    builder.add_node('dispatch',dispatch)
    builder.add_node('triage',triage)
    builder.add_node('knowledge',knowledge)
    builder.add_node('writer',writer)
    builder.add_node('review',review)
    builder.add_node('finalize',finalize)
    builder.add_edge(START,'supervisor')
    builder.add_edge('supervisor','dispatch')
    builder.add_conditional_edges('dispatch',dispatch_edges,['triage','knowledge'])
    builder.add_edge('triage','writer')
    builder.add_edge('knowledge','writer')
    builder.add_edge('writer','review')
    builder.add_edge('review','finalize')
    builder.add_edge('finalize',END)
    return builder.compile(checkpointer=InMemorySaver())

graph=build_graph()
