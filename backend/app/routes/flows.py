"""Flow registry (AD-120): the flows a project can run, with their @flow handle and inputs."""
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import flows
from app.auth import require_owner
from app.config import Settings
from app.deps import get_app_settings, get_db
from app.errors import ApiError, not_found
from app.flow_templates import STARTER_FLOWS
from app.models import Flow
from app.permissions import require
from app.routes.projects import get_project
from app.schemas import FlowCreate, FlowInput, FlowOut, FlowStarter, FlowUpdate
from app.workflows import store

router = APIRouter(prefix="/api/projects/{project_id}/flows", tags=["flows"], dependencies=[Depends(require_owner)])


def get_flow(db: Session, project_id: int, flow_id: int) -> Flow:
    flow = db.get(Flow, flow_id)
    if flow is None or flow.project_id != project_id:
        raise not_found("Flow", flow_id)
    return flow


def _url(url: str, settings: Settings) -> str:
    try:
        return flows.check_url(url, settings.flow_allowed_hosts)
    except flows.UrlNotAllowed as exc:
        raise ApiError(422, "validation_error", str(exc), [{"field": "webhook_url", "message": str(exc)}]) from exc


def _out(flow: Flow, settings: Settings) -> FlowOut:
    out = FlowOut.model_validate(flow)
    problem = ""
    if not flow.enabled:
        problem = "Turned off."
    else:
        try:
            flows.check_url(flow.webhook_url, settings.flow_allowed_hosts)
        except flows.UrlNotAllowed as exc:
            problem = str(exc)
    return out.model_copy(update={"runnable": not problem, "problem": problem})


@router.get("", response_model=list[FlowOut])
def list_flows(
    project_id: int,
    include_unavailable: Annotated[
        bool, Query(description="Also list flows that can't run now (turned off or not on the allowlist).")
    ] = False,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
):
    """The flows this project can run, by name. Other projects' flows never appear."""
    get_project(db, project_id)
    rows = db.scalars(select(Flow).where(Flow.project_id == project_id).order_by(Flow.name)).all()
    items = [_out(f, settings) for f in rows]
    return items if include_unavailable else [f for f in items if f.runnable]


@router.post("", response_model=FlowOut, status_code=201, dependencies=[Depends(require("edit_flows"))])
def create_flow(
    project_id: int, body: FlowCreate, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
):
    get_project(db, project_id)
    if store.by_name(db, project_id, body.name) is not None:  # AD-117: @flow:name has to mean one thing
        raise ApiError(
            409, "conflict", f"This project already has a workflow called {body.name}, so @flow:{body.name} is taken.",
            [{"field": "name", "message": "Pick another name."}],
        )
    flow = Flow(
        project_id=project_id, name=body.name, webhook_url=_url(body.webhook_url, settings),
        description=body.description, inputs=json.dumps([i.model_dump() for i in body.inputs]),
        enabled=body.enabled, needs_approval=body.needs_approval, send_board=body.send_board,
    )
    db.add(flow)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "conflict", f"This project already has a flow called {body.name}.",
            [{"field": "name", "message": "Pick another name."}],
        ) from exc
    return _out(flow, settings)


@router.post("/starter/{template}", response_model=FlowOut, status_code=201, dependencies=[Depends(require("edit_flows"))])
def add_starter_flow(
    project_id: int, template: str, body: FlowStarter,
    db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings),
):
    """Add one of the starter flows, pointing at the webhook URL of its imported n8n workflow."""
    spec = STARTER_FLOWS.get(template)
    if spec is None:
        raise not_found("Starter flow", template)
    return create_flow(
        project_id,
        FlowCreate(
            name=template, webhook_url=body.webhook_url, description=spec["description"],
            inputs=[FlowInput(**i) for i in spec["inputs"]], needs_approval=spec["needs_approval"],
            send_board=spec.get("send_board", False),
        ),
        db, settings,
    )


@router.get("/{flow_id}", response_model=FlowOut)
def read_flow(project_id: int, flow_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)):
    return _out(get_flow(db, project_id, flow_id), settings)


@router.patch("/{flow_id}", response_model=FlowOut, dependencies=[Depends(require("edit_flows"))])
def update_flow(
    project_id: int, flow_id: int, body: FlowUpdate,
    db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings),
):
    flow = get_flow(db, project_id, flow_id)
    if body.webhook_url is not None:
        flow.webhook_url = _url(body.webhook_url, settings)
    if body.description is not None:
        flow.description = body.description
    if body.inputs is not None:
        flow.inputs = json.dumps([i.model_dump() for i in body.inputs])
    if body.enabled is not None:
        flow.enabled = body.enabled
    if body.needs_approval is not None:
        flow.needs_approval = body.needs_approval
    if body.send_board is not None:
        flow.send_board = body.send_board
    db.commit()
    return _out(flow, settings)


@router.delete("/{flow_id}", status_code=204, dependencies=[Depends(require("edit_flows"))])
def delete_flow(project_id: int, flow_id: int, db: Session = Depends(get_db)):
    db.delete(get_flow(db, project_id, flow_id))
    db.commit()
    return Response(status_code=204)
