"""Project chat messages: paged history and posting (AD-88).

A posted message is answered in the background by the chat service (AD-11).
"""
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.chat.service import dispatch
from app.deps import get_db
from app.models import Message
from app.routes.projects import get_project
from app.schemas import MessageCreate, MessageOut, MessagePage

router = APIRouter(prefix="/api/projects/{project_id}/messages", tags=["messages"], dependencies=[Depends(require_owner)])

DEFAULT_PAGE = 50
MAX_PAGE = 200


@router.get("", response_model=MessagePage)
def list_messages(
    project_id: int,
    before: Annotated[int | None, Query(ge=1, description="Return messages older than this message id.")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = DEFAULT_PAGE,
    db: Session = Depends(get_db),
):
    get_project(db, project_id)
    q = select(Message).where(Message.project_id == project_id)
    if before is not None:
        q = q.where(Message.id < before)
    # Ids only grow, so they order messages exactly and make a stable cursor.
    rows = db.scalars(q.order_by(Message.id.desc()).limit(limit + 1)).all()
    page = rows[:limit]
    return MessagePage(
        items=[MessageOut.model_validate(m) for m in page],
        next_cursor=page[-1].id if len(rows) > limit else None,
    )


@router.post("", response_model=MessageOut, status_code=201)
def post_message(
    project_id: int,
    body: MessageCreate,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    get_project(db, project_id)
    message = Message(project_id=project_id, sender_type="user", content=body.content)
    db.add(message)
    db.commit()
    background.add_task(dispatch, request.app.state, message.id)
    return message
