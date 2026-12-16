import pytest
from pydantic import ValidationError
from app.contracts import SupervisorPlan,SearchArgs
from app.tools import REGISTRY,search_policy,classify_triage,get_examples
from app.contracts import TriageArgs
from app.skills import available_skills,load_skill


def test_c12_plan_validated():
    plan={'goal':'asistencia soporte','rationale':'roles especializados','tasks':[
       {'task_id':'t1','agent':'triage','objective':'clasificar un caso','success_criteria':['prioridad']},
       {'task_id':'t2','agent':'knowledge','objective':'consultar políticas','success_criteria':['fuentes']}]}
    assert len(SupervisorPlan.model_validate(plan).tasks)==2
    plan['tasks'][1]['agent']='triage'
    with pytest.raises(ValidationError): SupervisorPlan.model_validate(plan)


def test_c9_tools_validate_and_limit_permissions():
    out=REGISTRY.execute('classify_triage',{'description':'Bloquea el cierre mensual por facturas'},['classify_triage'])
    assert out['priority']=='alta' and out['requires_escalation']
    with pytest.raises(PermissionError):
        REGISTRY.execute('search_policy',{'query':'facturas'},['classify_triage'])
    with pytest.raises(ValidationError):
        REGISTRY.execute('search_policy',{'query':'x','limit':999},['search_policy'])


def test_c7_c9_retrieval_trazable():
    docs=search_policy(SearchArgs(query='portal cargar facturas',limit=3))
    assert len(docs)>0
    assert docs[0]['source'].startswith('KB:')
    assert 'excerpt' in docs[0]


def test_c10_skill_progressive_disclosure():
    manifests=available_skills()
    assert {m['name'] for m in manifests}=={'incident-triage','policy-search'}
    triage=load_skill('triage')
    knowledge=load_skill('knowledge')
    assert 'classify_triage' in triage.allowed_tools
    assert 'search_policy' not in triage.allowed_tools
    assert 'search_policy' in knowledge.allowed_tools
    assert 'classify_triage' not in knowledge.allowed_tools
    assert 'Procedimiento' in knowledge.instructions
    assert len(triage.resources)==1
    assert len(knowledge.examples)>0
    with pytest.raises(KeyError): load_skill('../../secret')


def test_fake_ticket_data():
    assert len(get_examples())>=3
    row=REGISTRY.execute('lookup_ticket',{'thread_id':'thr_001'},['lookup_ticket'])
    assert row['found'] is True and row['source']=='tickets-demo/thr_001'
