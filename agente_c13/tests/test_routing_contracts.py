"""Estos tests funcionan sin LangGraph, sin LLM y sin credenciales."""
import pytest
from pydantic import ValidationError
from app.contracts import RouteDecision,AgentDecision,SupervisorPlan
from app.routing import rules_route,build_plan

@pytest.mark.parametrize('message,expected', [
  ('Desde ayer el portal no funciona y bloquea el cierre mensual.', ['triage']),
  ('¿Cómo puedo cambiar mi contraseña? Quiero ver el procedimiento.', ['knowledge']),
  ('Tengo un reclamo por una devolución rechazada, ¿cuáles son las políticas?', ['triage','knowledge']),
  ('¿Tienen documentación API para integrar el portal?', ['knowledge']),
  ('No recibo el email de validación.', ['triage']),
])
def test_rules_router(message,expected):
    assert rules_route(message).selected_agents==expected


def test_route_plan_one_or_two_workers():
    route=rules_route('Error en producción, no funciona el portal')
    plan=build_plan('Error en producción, no funciona el portal',route)
    assert len(plan.tasks)==1
    assert plan.tasks[0].agent=='triage'
    assert plan.tasks[0].task_id=='task-triage'
    both=build_plan('Reclamo y política de devolución',RouteDecision(
        selected_agents=['triage','knowledge'],rationale='Hay dos capacidades complementarias'))
    assert {t.agent for t in both.tasks}=={'triage','knowledge'}
    assert len(both.tasks)==2


def test_invalid_llm_route_rejected():
    with pytest.raises(ValidationError):RouteDecision(selected_agents=['triage','triage'],rationale='duplicado')
    with pytest.raises(ValidationError):RouteDecision(selected_agents=['inventado'],rationale='inventado')
    with pytest.raises(ValidationError):RouteDecision(selected_agents=[],rationale='sin nadie')


def test_invalid_tool_decision_rejected():
    with pytest.raises(ValidationError):AgentDecision(action='tool_call',tool_args={'x':1})
    with pytest.raises(ValidationError):AgentDecision(action='finish',tool_name='search_policy')


def test_plan_cannot_delegate_twice_to_same_worker():
    a={'task_id':'t1','agent':'triage','objective':'Clasificar incidentes','success_criteria':['prioridad']}
    b={'task_id':'t2','agent':'triage','objective':'Clasificar incidentes','success_criteria':['fuentes']}
    with pytest.raises(ValidationError):
        SupervisorPlan(goal='Resolver la consulta del cliente',tasks=[a,b],rationale='dos tareas redundantes')
