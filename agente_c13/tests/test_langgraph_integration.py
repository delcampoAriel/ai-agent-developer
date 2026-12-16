"""Pruebas reales de grafo; se saltan si no hay langgraph instalado."""
import asyncio
import uuid
import pytest
pytest.importorskip('langgraph')
from langgraph.types import Command
from app.graph import graph

REQUEST='No podemos cargar facturas, bloquea el cierre mensual.'

def run(scenario):return asyncio.run(scenario())

def make_config():return {'configurable':{'thread_id':uuid.uuid4().hex}}

def initial(routing_mode,request=REQUEST,review=False,failure=''):
    return {'request':request,'mode':'demo','routing_mode':routing_mode,
            'failure':failure,'requires_review':review,'worker_results':[],'trace':[]}

def test_route_rules_one_worker_and_no_llm():
    async def scenario():
        result=await graph.ainvoke(initial('rules'),config=make_config())
        assert result['route_decision']['selected_agents']==['triage']
        assert len(result['worker_results'])==1
        assert result['worker_results'][0]['agent']=='triage'
        assert result['final']['status']=='completed'
    run(scenario)

def test_rules_knowledge_only():
    async def scenario():
        result=await graph.ainvoke(initial('rules','¿Cómo cambio mi contraseña en el portal?'),config=make_config())
        assert len(result['worker_results'])==1
        assert result['worker_results'][0]['agent']=='knowledge'
    run(scenario)

def test_parallel_fan_out_fan_in():
    async def scenario():
        result=await graph.ainvoke(initial('parallel'),config=make_config())
        assert {r['agent'] for r in result['worker_results']}=={'triage','knowledge'}
        assert len(result['worker_results'])==2
        assert len([t for t in result['trace'] if t['node'] in ('triage','knowledge')])==2
        assert result['draft']['body']
        assert result['final']['action']=='saved_locally_mock'
    run(scenario)

def test_interrupt_resume_with_failed_worker():
    async def scenario():
        config=make_config()
        await graph.ainvoke(initial('parallel',review=True,failure='knowledge'),config=config)
        paused=await graph.aget_state(config)
        assert any(t.interrupts for t in paused.tasks)
        assert any(r['agent']=='knowledge' and r['status']=='failed' for r in paused.values['worker_results'])
        final=await graph.ainvoke(Command(resume={'decision':'reject','reviewer':'test'}),config=config)
        assert final['final']['status']=='cancelled'
    run(scenario)
