"""Artifact save and versioning API (AD-93)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import approvals
from app.artifacts import NEXT_STATES, can_move, move, save_version
from app.auth import require_owner
from app.deps import get_db
from app.errors import ApiError, not_found
from app.models import Approval, Artifact, ArtifactVersion, Task
from app.routes.projects import get_project
from app.schemas import (
    ArtifactCreate,
    ArtifactDetail,
    ArtifactOut,
    ArtifactState,
    ArtifactStateChange,
    ArtifactStateResult,
    ArtifactUpdate,
    VersionCreate,
    VersionOut,
)

router = APIRouter(
    prefix="/api/projects/{project_id}/artifacts", tags=["artifacts"], dependencies=[Depends(require_owner)]
)


def get_artifact(db: Session, project_id: int, artifact_id: int) -> Artifact:
    artifact = db.get(Artifact, artifact_id)
    if artifact is None or artifact.project_id != project_id:
        raise not_found("Artifact", artifact_id)
    return artifact


def _check_task(db: Session, project_id: int, task_id: int | None) -> None:
    if task_id is None:
        return
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise ApiError(
            422, "validation_error", "The task must belong to this project.",
            [{"field": "task_id", "message": f"Task {task_id} is not in this project."}],
        )


@router.get("", response_model=list[ArtifactOut])
def list_artifacts(
    project_id: int,
    task_id: Annotated[int | None, Query(ge=1)] = None,
    state: Annotated[ArtifactState | None, Query()] = None,
    db: Session = Depends(get_db),
):
    get_project(db, project_id)
    q = select(Artifact).where(Artifact.project_id == project_id)
    if task_id is not None:
        q = q.where(Artifact.task_id == task_id)
    if state is not None:
        q = q.where(Artifact.state == state)
    return db.scalars(q.order_by(Artifact.updated_at.desc(), Artifact.id.desc())).all()


@router.post("", response_model=ArtifactDetail, status_code=201)
def create_artifact(project_id: int, body: ArtifactCreate, db: Session = Depends(get_db)):
    get_project(db, project_id)
    _check_task(db, project_id, body.task_id)
    artifact = Artifact(project_id=project_id, title=body.title, kind=body.kind, task_id=body.task_id)
    db.add(artifact)
    db.flush()
    save_version(db, artifact, body.content)
    db.commit()
    return artifact


@router.get("/{artifact_id}", response_model=ArtifactDetail)
def read_artifact(project_id: int, artifact_id: int, db: Session = Depends(get_db)):
    return get_artifact(db, project_id, artifact_id)


@router.patch("/{artifact_id}", response_model=ArtifactDetail)
def update_artifact(project_id: int, artifact_id: int, body: ArtifactUpdate, db: Session = Depends(get_db)):
    artifact = get_artifact(db, project_id, artifact_id)
    changes = body.model_dump(exclude_unset=True)
    if "title" in changes and changes["title"] is not None:
        artifact.title = changes["title"]
    if "task_id" in changes:
        _check_task(db, project_id, changes["task_id"])
        artifact.task_id = changes["task_id"]
    db.commit()
    return artifact


@router.post("/{artifact_id}/versions", response_model=VersionOut, status_code=201)
def save_edit(project_id: int, artifact_id: int, body: VersionCreate, db: Session = Depends(get_db)):
    """Save an edit as a new version. An edit needs a fresh review, so the artifact goes back to draft."""
    artifact = get_artifact(db, project_id, artifact_id)
    version = save_version(db, artifact, body.content)
    artifact.state = "draft"
    # A pending sign-off was for the old text, so it no longer applies (AD-23).
    stale_requests = db.scalars(
        select(Approval).where(Approval.artifact_id == artifact.id, Approval.status == "pending")
    ).all()
    for stale in stale_requests:
        approvals.decide(db, stale, "rejected")
    db.commit()
    return version


@router.get("/{artifact_id}/versions", response_model=list[VersionOut])
def list_versions(project_id: int, artifact_id: int, db: Session = Depends(get_db)):
    artifact = get_artifact(db, project_id, artifact_id)
    q = select(ArtifactVersion).where(ArtifactVersion.artifact_id == artifact.id)
    return db.scalars(q.order_by(ArtifactVersion.version_number.desc())).all()


@router.get("/{artifact_id}/versions/{number}", response_model=VersionOut)
def read_version(project_id: int, artifact_id: int, number: int, db: Session = Depends(get_db)):
    artifact = get_artifact(db, project_id, artifact_id)
    version = db.scalar(
        select(ArtifactVersion).where(ArtifactVersion.artifact_id == artifact.id, ArtifactVersion.version_number == number)
    )
    if version is None:
        raise not_found("Version", number)
    return version


@router.post("/{artifact_id}/state", response_model=ArtifactStateResult)
def change_state(
    project_id: int, artifact_id: int, body: ArtifactStateChange, response: Response, db: Session = Depends(get_db)
):
    """Move an artifact between draft, reviewed and approved (AD-23).

    Approving needs the owner's sign-off: asking for "approved" opens an approval (or returns the one
    already pending) and answers 202; the artifact becomes approved when that approval is approved.
    """
    artifact = get_artifact(db, project_id, artifact_id)
    target = body.state
    if target != artifact.state and not can_move(artifact.state, target):
        raise ApiError(
            409, "conflict", f"An artifact can't go from {artifact.state} to {target}.",
            [{"field": "state", "message": f"From {artifact.state} it can go to: "
              + ", ".join(sorted(NEXT_STATES[artifact.state])) + "."}],
        )
    if target == "approved" and artifact.state != "approved":
        pending = db.scalar(
            select(Approval).where(Approval.artifact_id == artifact.id, Approval.status == "pending")
        )
        if pending is None:
            pending = approvals.request(
                db, project_id,
                f"Approve {artifact.kind} \"{artifact.title}\" (version {artifact.current_version_number})",
                artifact_id=artifact.id, kind="approve_artifact",
            )
            db.commit()
        response.status_code = 202
        return ArtifactStateResult(artifact=ArtifactDetail.model_validate(artifact), approval_id=pending.id)
    move(artifact, target)
    db.commit()
    return ArtifactStateResult(artifact=ArtifactDetail.model_validate(artifact))
