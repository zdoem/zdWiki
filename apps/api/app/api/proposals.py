from fastapi import APIRouter, Depends, Body
from typing import Dict, Any
from app.api.loops import get_learning_service, invoke
router=APIRouter(prefix="/proposals",tags=["Proposals"])
@router.get("")
def list_proposals(service=Depends(get_learning_service)):
    return service.proposals.list_all()
@router.post("/{id}/{operation}")
def act(id:str,operation:str,data:Dict[str,Any]=Body(...),service=Depends(get_learning_service)):
    from fastapi import HTTPException
    if operation not in ("approve","reject"):
        raise HTTPException(404,"Unknown proposal operation")
    return invoke(service,operation,id,data)
