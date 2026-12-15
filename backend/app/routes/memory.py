"""Project memory API (AD-24): list, add and forget facts."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app import memory
from app.auth import require_owner
from app.deps import get_db
from app.errors import conflict, not_found
from app.models import MemoryFact
from app.routes.projects import get_project
from app.schemas import MemoryFactCreate, MemoryFactOut

router = APIRouter(prefix="/api/projects/{project_id}/memory", tags=["memory"], dependencies=[Depends(require_owner)])


@router.get("", response_model=list[MemoryFactOut])
def list_facts(project_id: int, db: Session = Depends(get_db)):
    get_project(db, project_id)
    return memory.facts(db, project_id)


@router.post("", response_model=MemoryFactOut, status_code=201)
def add_fact(project_id: int, body: MemoryFactCreate, db: Session = Depends(get_db)):
    get_project(db, project_id)
    fact = memory.add_fact(db, project_id, body.content)
    if fact is None:
        raise conflict("This project already remembers that.")
    db.commit()
    return fact


@router.delete("/{fact_id}", status_code=204)
def forget_fact(project_id: int, fact_id: int, db: Session = Depends(get_db)):
    fact = db.get(MemoryFact, fact_id)
    if fact is None or fact.project_id != project_id:
        raise not_found("Memory fact", fact_id)
    db.delete(fact)
    db.commit()
    return Response(status_code=204)
