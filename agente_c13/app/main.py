"""FastAPI/SSE · UI docente local sin autenticación, no exponer a Internet."""
from __future__ import annotations
import asyncio
import json
import os
import uuid
from pathlib import Path
from fastapi import FastAPI,HTTPException
from fastapi.responses import FileResponse,StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel,Field,model_validator
from .graph import graph
from .skills import available_skills
from .tools import get_examples

ROOT=Path(__file__).resolve().parents[1]
app=FastAPI(title='LangGraph Agent Lab · ITBA · Clase 12',version='3.0.0')
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')

class StartRun(BaseModel):
    request:str=Field(min_length=8,max_length=3000)
    mode:str=Field(default='demo',pattern='^(demo|real)$')
    routing_mode:str=Field(default='rules',pattern='^(rules|llm|parallel)$')
    failure:str=Field(default='',pattern='^(|triage|knowledge)$')
    requires_review:bool=True

    @model_validator(mode='after')
    def llm_router_requires_llm(self):
        if self.routing_mode=='llm' and self.mode!='real':
            raise ValueError('El router LLM necesita modo agéntico con un LLM real')
        return self

class ResumeRun(BaseModel):
    run_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    decision:str=Field(pattern='^(approve|edit|reject)$')
    edited_text:str=Field(default='',max_length=8000)

@app.get('/')
def index():return FileResponse(ROOT/'static'/'index.html')
@app.get('/api/examples')
def examples():return get_examples()
@app.get('/api/config')
def config():
    provider=os.getenv('LLM_PROVIDER','gemini').lower()
    return {'llm_provider':provider,
            'llm_ready':bool(os.getenv('GEMINI_API_KEY' if provider=='gemini' else 'DEEPSEEK_API_KEY')),
            'routing_modes':['rules','llm','parallel']}
@app.get('/api/architecture')
def architecture():
    return {'framework':'LangGraph',
            'real_graph_nodes':['supervisor','dispatch','triage','knowledge','writer','review','finalize'],
            'conditional_edges':'dispatch_edges() -> Send()',
            'decisions':{'rules':'Python puro','llm':'RouteDecision generado por LLM',
                         'parallel':'SupervisorPlan, dos workers'},
            'execution_modes':{'demo':'decisiones de workers sin LLM','real':'LLM con contratos Pydantic'},
            'state':'LabState (TypedDict); operator.add para listas paralelas',
            'agents':{'triage':{'skill':'incident-triage','tools':['classify_triage','lookup_ticket']},
                      'knowledge':{'skill':'policy-search','tools':['search_policy','read_section']}},
            'skills':available_skills()}
@app.get('/api/health')
def health():return {'ok':True,'engine':'LangGraph','version':'3.0.0'}

def sse(kind:str,payload:dict)->str:
    return f'event: {kind}\ndata: {json.dumps(payload,ensure_ascii=False,default=str)}\n\n'

async def stream(run_id:str,value:dict|Command):
    config={'configurable':{'thread_id':run_id},'recursion_limit':30}
    yield sse('run',{'run_id':run_id})
    try:
        async for mode,data in graph.astream(value,config=config,stream_mode=['custom','updates']):
            if mode=='custom':
                yield sse('activity',data)
            elif mode=='updates':
                for node,update in data.items():
                    if node=='__interrupt__':continue
                    if isinstance(update,dict):
                        yield sse('node_update',{'node':node,'update':update})
        snapshot=await graph.aget_state(config)
        paused=any(t.interrupts for t in snapshot.tasks)
        shared={'run_id':run_id,'route_decision':snapshot.values.get('route_decision'),
                'plan':snapshot.values.get('plan'),'draft':snapshot.values.get('draft'),
                'worker_results':snapshot.values.get('worker_results',[]),
                'trace':snapshot.values.get('trace',[])}
        if paused:
            yield sse('paused',{**shared,'next':list(snapshot.next)})
        else:
            yield sse('finished',{**shared,'final':snapshot.values.get('final')})
    except (asyncio.CancelledError,GeneratorExit):
        raise
    except Exception as exc:
        yield sse('run_error',{'error_type':type(exc).__name__,
                                'message':str(exc)[:240]})

@app.post('/api/run')
async def start(request:StartRun):
    if request.mode=='real':
        provider=os.getenv('LLM_PROVIDER','gemini').lower()
        key='GEMINI_API_KEY' if provider=='gemini' else 'DEEPSEEK_API_KEY'
        if provider not in {'gemini','deepseek'} or not os.getenv(key):
            raise HTTPException(status_code=422,detail=f'Configurá LLM_PROVIDER y {key} en .env')
    run_id=uuid.uuid4().hex
    initial={'request':request.request,'mode':request.mode,'routing_mode':request.routing_mode,
             'failure':request.failure,'requires_review':request.requires_review,
             'worker_results':[],'trace':[]}
    return StreamingResponse(stream(run_id,initial),media_type='text/event-stream',
                             headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

@app.post('/api/resume')
async def resume(data:ResumeRun):
    config={'configurable':{'thread_id':data.run_id}}
    snapshot=await graph.aget_state(config)
    if not any(t.interrupts for t in snapshot.tasks):
        raise HTTPException(status_code=409,detail='El run no está esperando revisión')
    payload={'decision':data.decision,'reviewer':'docente/alumno'}
    if data.decision=='edit':
        if not data.edited_text.strip():raise HTTPException(422,'Escribí el texto editado')
        payload['edited_text']=data.edited_text
    return StreamingResponse(stream(data.run_id,Command(resume=payload)),media_type='text/event-stream',
                             headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
