from typing import Any, Dict
from fastapi import APIRouter, Depends, Body, HTTPException
from app.models.loop import EngineeringLoop
from app.models.knowledge import KnowledgeType
from app.api.deps import get_repository, get_index_engine
from app.core.proposals import ProposalRepository
from app.application.learning import LearningService, WorkflowError, revision, has_verification
from app.config import settings

router = APIRouter(prefix="/loops", tags=["Engineering Loops"])

def get_learning_service(repo=Depends(get_repository), index=Depends(get_index_engine)):
    return LearningService(repo,index,ProposalRepository(settings.knowledge_dir))

def invoke(service, operation, id, data):
    try:
        return service.execute(operation,id,data)
    except WorkflowError as exc:
        raise HTTPException(exc.status, detail={"code":str(exc.status),"message":str(exc)})

@router.get("")
def list_loops(repo=Depends(get_repository)):
    return [{**o.model_dump(mode="json"),"goal":o.summary,"current_stage":o.workflow.get("current_stage","goal"),
             "revision":revision(o),"verification_current":has_verification(o)} for o in repo.list_all(type_filter=KnowledgeType.ENGINEERING_LOOP)]

@router.get("/{id}")
def get_loop(id:str, service=Depends(get_learning_service)):
    try:
        obj=service.get_loop(id)
        return {**obj.model_dump(mode="json"),"revision":revision(obj),"verification_current":has_verification(obj)}
    except WorkflowError as exc:
        raise HTTPException(exc.status,str(exc))

@router.post("")
def create_loop(loop:EngineeringLoop,service=Depends(get_learning_service)):
    try:
        service.create(loop.id,loop.title,loop.goal,loop.related)
        return {"status":"success","id":loop.id}
    except WorkflowError as exc:
        raise HTTPException(exc.status,str(exc))

@router.patch("/{id}/stage")
def update_loop_stage(id:str,data:Dict[str,Any]=Body(...),service=Depends(get_learning_service)):
    return invoke(service,"stage",id,data)

@router.post("/{id}/{operation}")
def workflow_operation(id:str,operation:str,data:Dict[str,Any]=Body(...),service=Depends(get_learning_service)):
    if operation in ("approve","reject"):
        raise HTTPException(404,"Use proposals endpoint")
    return invoke(service,operation,id,data)
