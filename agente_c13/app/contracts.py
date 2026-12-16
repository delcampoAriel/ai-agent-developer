"""Contratos enseñados en C2, C9 y C12. La salida del LLM nunca es una orden sin validar."""
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator

Role = Literal['triage', 'knowledge']
RoutingMode = Literal['rules', 'llm', 'parallel']

class RouteDecision(BaseModel):
    """Quien recomienda a qué especialistas acudir; no ejecuta nodos."""
    selected_agents: list[Role] = Field(min_length=1, max_length=2)
    rationale: str = Field(min_length=5, max_length=600)

    @model_validator(mode='after')
    def no_duplicates(self):
        if len(set(self.selected_agents)) != len(self.selected_agents):
            raise ValueError('No se puede enviar dos veces al mismo especialista')
        return self

class WorkerTask(BaseModel):
    task_id: str = Field(min_length=2)
    agent: Role
    objective: str = Field(min_length=8, max_length=500)
    success_criteria: list[str] = Field(min_length=1, max_length=4)
    max_steps: int = Field(default=3, ge=1, le=4)

class SupervisorPlan(BaseModel):
    goal: str = Field(min_length=8, max_length=500)
    tasks: list[WorkerTask] = Field(min_length=1, max_length=2)
    rationale: str = Field(min_length=5, max_length=600)

    @model_validator(mode='after')
    def check_workers(self):
        if len({t.agent for t in self.tasks}) != len(self.tasks):
            raise ValueError('Dos tareas para el mismo especialista: delegación redundante')
        if len({t.task_id for t in self.tasks}) != len(self.tasks):
            raise ValueError('task_id duplicado')
        return self

class AgentDecision(BaseModel):
    """El modelo propone un tool_call o finish. La app ejecuta la tool autorizada."""
    action: Literal['tool_call','finish']
    tool_name: str | None = None
    tool_args: dict[str,Any] = Field(default_factory=dict)
    explanation: str = Field(default='',max_length=300)
    summary: str = Field(default='',max_length=1800)
    open_questions: list[str] = Field(default_factory=list)

    @model_validator(mode='after')
    def action_contract(self):
        if self.action == 'tool_call' and not self.tool_name:
            raise ValueError('Una decisión tool_call necesita tool_name')
        if self.action == 'finish' and self.tool_name:
            raise ValueError('finish no debe incluir tool_name')
        return self

class WorkerResult(BaseModel):
    task_id: str
    agent: Role
    status: Literal['success','partial','failed']
    summary: str
    evidence: list[dict] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    tool_calls: list[dict] = Field(default_factory=list)
    error: str | None = None
    latency_ms: float = Field(ge=0)

class DraftResult(BaseModel):
    subject: str
    body: str
    status: Literal['complete','partial']
    missing_information: list[str] = Field(default_factory=list)

class SearchArgs(BaseModel):
    query: str = Field(min_length=4,max_length=400)
    limit: int = Field(default=2,ge=1,le=3)
class TriageArgs(BaseModel):
    description: str = Field(min_length=8,max_length=3000)
class SectionArgs(BaseModel):
    heading: str = Field(min_length=3,max_length=150)
class TicketArgs(BaseModel):
    thread_id: str = Field(pattern=r'^thr_\d{3}$')
