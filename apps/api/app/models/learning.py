"""Validated input contracts shared by REST, CLI and MCP."""
from typing import Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

class Payload(BaseModel):
    model_config=ConfigDict(extra='ignore')

class Attributed(Payload):
    actor: StrictStr=Field(min_length=1)
    actor_kind: Literal['human','agent','mixed','unknown']='agent'

class StagePayload(Payload):
    stage: StrictStr
    status: Literal['completed','failed','in_progress','pending']='completed'
    note: str=''
    notes: str=''
    evidence: str=''

class TestPayload(Attributed):
    command: StrictStr=Field(min_length=1)
    result: Literal['passed','failed']
    evidence: StrictStr=Field(min_length=1)

class Outcome(Payload):
    criterion: StrictStr=Field(min_length=1)
    result: Literal['passed','failed']

class VerificationPayload(Attributed):
    method: Literal['automated_test','review']
    work_kind: Literal['code','analysis']
    acceptance_criteria: Union[StrictStr,list[StrictStr]]
    outcomes: list[Outcome]=Field(min_length=1)
    evidence: StrictStr=Field(min_length=1)
    review_method: Optional[StrictStr]=None
    references: Optional[list[StrictStr]]=None
    limitations: Optional[StrictStr]=None

class ReflectionPayload(Attributed):
    status: Literal['draft','submitted','skipped','suggestion']='draft'
    cause: str=''
    changed_mind: str=''
    boundaries: str=''
    next_time: str=''

class ReusePayload(Attributed):
    event_id: StrictStr=Field(min_length=1)
    knowledge_id: StrictStr=Field(min_length=1)
    knowledge_revision: StrictStr=Field(min_length=1)
    result: Literal['success','failure','inconclusive']
    evidence: StrictStr=Field(min_length=1)

class LessonPayload(Attributed):
    title: StrictStr=Field(min_length=1)
    summary: StrictStr=Field(min_length=1)
    type: str='debug_playbook'
    domain: str='backend'

class ApprovalPayload(Attributed):
    resolution: Optional[Literal['disputed','separate']]=None
    context: str=''

PAYLOADS={'stage':StagePayload,'test':TestPayload,'verify':VerificationPayload,'reflect':ReflectionPayload,
          'reuse':ReusePayload,'propose':LessonPayload,'approve':ApprovalPayload}

def validate_payload(operation, data):
    from app.application.learning import WorkflowError
    from app.security import identity
    principal = identity.get()
    if principal:
        data = {**data, 'actor': principal.id, 'actor_kind': principal.kind}
    try:
        return PAYLOADS[operation].model_validate(data).model_dump()
    except ValidationError as exc:
        # Do not echo submitted evidence or secrets in validation errors.
        fields=', '.join('.'.join(str(p) for p in e['loc']) for e in exc.errors())
        raise WorkflowError('Invalid or missing fields: '+fields,422) from exc
