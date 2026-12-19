"""Workflows API (AD-117): list, save a draft, publish it as @flow:name, and test-run a draft."""
from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import flows
from app.auth import require_owner
from app.config import Settings
from app.deps import get_app_settings, get_db
from app.errors import ApiError, conflict, not_found
from app.models import Agent, User, Workflow, utcnow
from app.permissions import require
from app.routes.projects import get_project
from app.schemas import FLOW_NAME, In, WorkflowOut, WorkflowRunDetail
from app.workflows import store
from app.workflows.definition import AgentStep, Definition, WebhookStep, dump, layout_problems, load
from app.workflows.engine import InputError
from app.workflows.steps import engine_for

router = APIRouter(tags=["workflows"], dependencies=[Depends(require_owner)])


class WorkflowCreate(In):
    name: str = Field(pattern=FLOW_NAME, description="Used as @flow:name in chat once published.")
    description: str = Field(default="", max_length=2000)
    definition: Definition = Field(default_factory=Definition)


class WorkflowUpdate(In):
    """Save the draft. Chat keeps running the published version until it is published again."""

    name: str | None = Field(default=None, pattern=FLOW_NAME)
    description: str | None = Field(default=None, max_length=2000)
    definition: Definition | None = None


class WorkflowTestRun(In):
    inputs: dict[str, str] = Field(default_factory=dict)


def get_workflow(db: Session, workflow_id: int) -> Workflow:
    workflow = db.get(Workflow, workflow_id)
    if workflow is None:
        raise not_found("Workflow", workflow_id)
    get_project(db, workflow.project_id)  # another workspace's workflow is "not found" too
    return workflow


def _name_free(db: Session, project_id: int, name: str, workflow_id: int | None = None) -> None:
    problem = store.name_in_use(db, project_id, name, workflow_id=workflow_id)
    if problem:
        raise conflict(problem, [{"field": "name", "message": "Pick another name."}])


def _commit(db: Session, name: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:  # two saves raced for the same name
        db.rollback()
        raise conflict(
            f"This project already has a workflow called {name}.", [{"field": "name", "message": "Pick another name."}]
        ) from exc


def publish_problems(db: Session, workflow: Workflow, definition: Definition, settings: Settings) -> list[dict]:
    """Why this draft can't run from chat yet, one entry per problem; empty means it can."""
    if not definition.steps:
        return [{"field": "definition.steps", "message": "Add at least one step before publishing."}]
    problems = []
    handles = set(db.scalars(select(Agent.handle).where(Agent.project_id == workflow.project_id)))
    for n, step in enumerate(definition.steps, start=1):
        field = f"definition.steps.{n - 1}"
        if isinstance(step, AgentStep) and step.agent not in handles:
            problems.append({"field": field, "message": f"Step {n} ({step.id}) asks @{step.agent}, who isn't in this project."})
        if isinstance(step, WebhookStep):
            try:
                flows.check_url(step.url, settings.flow_allowed_hosts)
            except flows.UrlNotAllowed as exc:
                problems.append({"field": field, "message": f"Step {n} ({step.id}): {exc}"})
    for index, message in layout_problems(definition):
        field = "definition.layout.edges" if index is None else f"definition.steps.{index}"
        problems.append({"field": field, "message": message})
    return problems


@router.get("/api/projects/{project_id}/workflows", response_model=list[WorkflowOut])
def list_workflows(project_id: int, db: Session = Depends(get_db)):
    """This project's workflows by name, drafts included. Other projects' workflows never appear."""
    get_project(db, project_id)
    return db.scalars(select(Workflow).where(Workflow.project_id == project_id).order_by(Workflow.name)).all()


@router.post(
    "/api/projects/{project_id}/workflows", response_model=WorkflowOut, status_code=201,
    dependencies=[Depends(require("edit_flows"))],
)
def create_workflow(project_id: int, body: WorkflowCreate, db: Session = Depends(get_db)):
    get_project(db, project_id)
    _name_free(db, project_id, body.name)
    workflow = Workflow(project_id=project_id, name=body.name, description=body.description, definition=dump(body.definition))
    db.add(workflow)
    _commit(db, body.name)
    return workflow


@router.get("/api/workflows/{workflow_id}", response_model=WorkflowOut)
def read_workflow(workflow_id: int, db: Session = Depends(get_db)):
    return get_workflow(db, workflow_id)


@router.patch("/api/workflows/{workflow_id}", response_model=WorkflowOut, dependencies=[Depends(require("edit_flows"))])
def update_workflow(workflow_id: int, body: WorkflowUpdate, db: Session = Depends(get_db)):
    workflow = get_workflow(db, workflow_id)
    if body.name is not None and body.name != workflow.name:
        _name_free(db, workflow.project_id, body.name, workflow.id)
        workflow.name = body.name
    if body.description is not None:
        workflow.description = body.description
    if body.definition is not None:
        workflow.definition = dump(body.definition)
    _commit(db, workflow.name)
    return workflow


@router.delete("/api/workflows/{workflow_id}", status_code=204, dependencies=[Depends(require("edit_flows"))])
def delete_workflow(workflow_id: int, db: Session = Depends(get_db)):
    """Past runs stay in the run history with the definition they ran."""
    db.delete(get_workflow(db, workflow_id))
    db.commit()
    return Response(status_code=204)


@router.post(
    "/api/workflows/{workflow_id}/publish", response_model=WorkflowOut, dependencies=[Depends(require("edit_flows"))]
)
def publish_workflow(workflow_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)):
    """Make the draft what @flow:name runs in chat. Refused with the reasons if it couldn't run."""
    workflow = get_workflow(db, workflow_id)
    definition = load(workflow.definition)
    problems = publish_problems(db, workflow, definition, settings)
    if problems:
        raise ApiError(422, "validation_error", f"{workflow.name} can't be published yet.", problems)
    workflow.published_definition = dump(definition)
    workflow.published_at = utcnow()
    db.commit()
    return workflow


@router.post(
    "/api/workflows/{workflow_id}/test-run", response_model=WorkflowRunDetail,
    dependencies=[Depends(require("edit_flows"))],
)
def test_run_workflow(
    workflow_id: int, body: WorkflowTestRun, request: Request,
    user: User = Depends(require_owner), db: Session = Depends(get_db),
):
    """Run the draft with sample inputs and return each step's output. It is marked as a test in the history.

    Agent steps use the project's key and count toward the daily cap like any run. A run that reaches an
    approval step comes back waiting, and carries on once the approval is decided.
    """
    workflow = get_workflow(db, workflow_id)
    project = get_project(db, workflow.project_id)
    try:
        run = engine_for(db, request.app.state).start(
            project, load(workflow.definition), body.inputs, name=workflow.name, workflow_id=workflow.id,
            user_id=user.id, test=True,
        )
    except InputError as exc:
        raise ApiError(422, "validation_error", str(exc), [{"field": "inputs", "message": str(exc)}]) from exc
    db.refresh(run)
    return run
