"""C12: misma solicitud, tres políticas de ruteo. No confundir decisión con ejecución."""
from __future__ import annotations
import re
import unicodedata
from .contracts import RouteDecision, SupervisorPlan, WorkerTask, Role


def normalize(text:str)->str:
    return ''.join(c for c in unicodedata.normalize('NFKD',text.lower())
                   if not unicodedata.combining(c))


def rules_route(request:str) -> RouteDecision:
    """Clasificador simple y EXPLÍCITO (baseline, NO modelo)."""
    t=normalize(request)
    incidents=('error','falla','no podemos','no puedo','bloquea','se cayo','no funciona',
               'urgente','reclamo','rechazad','no llega','no recibo','problema','queda girando')
    knowledge=('como','donde','politica','procedimiento','documentacion','manual',
               'condiciones','requisitos','cambio de contrasena','restablecer','api',
               'integracion','hay alguna','que pasos','devolucion')
    incident=any(w in t for w in incidents)
    policy=any(w in t for w in knowledge)
    # Mezcla: incidencia + necesidad explícita de política. No se infiere intención oculta.
    selected: list[Role] = (['triage','knowledge'] if incident and policy else
                            ['triage'] if incident else ['knowledge'])
    why=('Coinciden señales de incidente y consulta documental: dos especialidades.'
         if len(selected)==2 else
         'Se detectaron señales de incidencia operativa.' if incident else
         'No se detectó incidente; priorizamos consulta de documentación.')
    return RouteDecision(selected_agents=selected,rationale='Reglas visibles: '+why)


def build_plan(request:str, decision:RouteDecision) -> SupervisorPlan:
    """El runtime controla objetivos, ids, límites y agentes permitidos."""
    templates={
        'triage':('Clasificar el incidente, nivel de urgencia y posible escalamiento',
                  ['Clasificación sustentada en tool','Señalar información faltante']),
        'knowledge':('Localizar documentación interna aplicable y citar las fuentes',
                     ['Citar documentos encontrados','Abstenerse si no hay evidencia']),
    }
    tasks=[]
    for role in decision.selected_agents:
        objective,criteria=templates[role]
        tasks.append(WorkerTask(task_id='task-'+role,agent=role,objective=objective,
                                success_criteria=criteria,max_steps=3))
    return SupervisorPlan(goal='Preparar una respuesta de soporte segura y verificable',
                          tasks=tasks,rationale=decision.rationale)
