"""Tools reales de lectura/cálculo local y ToolRegistry (Clase 9).

Ninguna tool escribe ni envía mails. No hay acciones externas ocultas.
"""
from __future__ import annotations
import json
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable
from pydantic import BaseModel
from .contracts import SearchArgs, TriageArgs, SectionArgs, TicketArgs

DATA = Path(__file__).resolve().parents[1] / 'data'

def _norm(text: str) -> str:
    plain = unicodedata.normalize('NFKD', text.lower())
    return ''.join(c for c in plain if not unicodedata.combining(c))

def get_examples() -> list[dict]:
    return [dict(id=t['thread_id'], subject=t['subject'],
                 request=' '.join(m['body'] for m in t['messages'] if m['role']=='customer'))
            for t in json.loads((DATA/'threads.json').read_text(encoding='utf-8'))]

def lookup_ticket(args: TicketArgs) -> dict:
    threads = json.loads((DATA/'threads.json').read_text(encoding='utf-8'))
    ticket = next((t for t in threads if t['thread_id']==args.thread_id), None)
    if ticket is None:
        return {'found': False, 'source': 'tickets-demo', 'thread_id': args.thread_id}
    return {'found': True, 'source': f'tickets-demo/{args.thread_id}',
            'subject': ticket['subject'], 'messages': ticket['messages']}

def classify_triage(args: TriageArgs) -> dict:
    """Algoritmo explícito, no un LLM. Criterio documentado por la skill."""
    text = _norm(args.description)
    urgent = any(x in text for x in ('bloquea','cierre','urgente','no podemos','produccion','caida'))
    category = ('integracion' if any(x in text for x in ('api','integracion','documentacion'))
                else 'acceso' if any(x in text for x in ('contrasena','validacion','ingresar','login'))
                else 'incidente')
    return {'category': category, 'priority': 'alta' if urgent else 'media',
            'requires_escalation': urgent, 'reason': 'Reglas determinísticas de la skill incident-triage',
            'source': 'skills/incident-triage/resources/prioridades.md'}

def search_policy(args: SearchArgs) -> list[dict]:
    """Retrieval lexical de la demo. Sustituible por Retriever C6 / RAG C7-8."""

    doc = (DATA/'knowledge_base.md').read_text(encoding='utf-8') # 1. lee la base
    sections = re.findall(r'^## (.+?)\n([\s\S]*?)(?=^## |\Z)', doc, re.M)
    terms = set(re.findall(r'[a-z0-9]{4,}', _norm(args.query))) # 2. se queda con las palabras del mail
    terms -= {'para','como','esto','esta','este','unos','unas','sobre','quiero','necesito','cliente','consulta'} # 3. saca las `stop words`
    ranked=[]
    for heading, body in sections:
        h,b=_norm(heading),_norm(body)
        score=sum(3 for w in terms if w in h)+sum(1 for w in terms if w in b) # 3. puntaje para cada seccion: +3 si esta en el titulo; +1 si esta en el texto
        ranked.append({'source': f'KB: {heading}', 'heading': heading, 'excerpt': body.strip(), 'score':score})
    ranked.sort(key=lambda row:row['score'],reverse=True) # 4. ordena de manera descendente
    best = ranked[0]['score'] if ranked else 0
    return [r for r in ranked if r['score'] >= max(2,round(best*.35))][:args.limit] #5. devuelve la mejor coincidencia hasta `args.limit`

def read_section(args: SectionArgs) -> dict:
    doc=(DATA/'knowledge_base.md').read_text(encoding='utf-8')
    sections = re.findall(r'^## (.+?)\n([\s\S]*?)(?=^## |\Z)',doc,re.M)
    found=next(((name,body) for name,body in sections if _norm(name)==_norm(args.heading)),None)
    return {'found':bool(found), 'source': f'KB: {found[0]}' if found else None,
            'content': found[1].strip() if found else None}

@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: type[BaseModel]
    handler: Callable

class ToolRegistry:
    def __init__(self):
        self._tools: dict[str,ToolSpec]={}

    def register(self,tool:ToolSpec):
        if tool.name in self._tools:
            raise ValueError('Tool duplicada')
        self._tools[tool.name]=tool

    def replace_handler(self,name:str,handler:Callable):
        """C13: cambia quién ejecuta la tool; nombre, descripción y schema quedan iguales."""
        self._tools[name]=replace(self._tools[name],handler=handler)

    def describe(self,names:list[str]) -> list[dict]:
        return [{'name':t.name,'description':t.description,
                 'parameters_schema':t.schema.model_json_schema()} for n in names
                for t in [self._tools[n]]]

    def execute(self,name:str,args:dict,allowed:list[str]) -> Any:
        # El LLM no define permisos. Los define el manifiesto validado de la skill.
        if name not in allowed or name not in self._tools:
            raise PermissionError(f'Tool no permitida para este especialista: {name}')
        tool=self._tools[name]
        validated=tool.schema.model_validate(args)  # validación de entrada
        return tool.handler(validated)

REGISTRY=ToolRegistry()
REGISTRY.register(ToolSpec('classify_triage','Clasifica prioridad, tipo y escalamiento con reglas visibles.',TriageArgs,classify_triage))
REGISTRY.register(ToolSpec('lookup_ticket','Consulta un ticket ficticio por thread_id thr_001 ... thr_004.',TicketArgs,lookup_ticket))
REGISTRY.register(ToolSpec('search_policy','Busca secciones relevantes del corpus interno (lectura).',SearchArgs,search_policy))
REGISTRY.register(ToolSpec('read_section','Lee la sección completa identificada por su encabezado.',SectionArgs,read_section))
