"""Project chat messages: paged history and posting (AD-88).

A posted message is answered in the background by the chat service (AD-11).
"""
from typing import Annotated

import anyio
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.auth import Membership, current_membership, require_owner
from app.chat.service import dispatch
from app.deps import get_db
from app.errors import ApiError, not_found
from app.models import Message, SlackThread, Task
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
    m: Membership = Depends(current_membership),
):
    get_project(db, project_id)
    if body.task_id is not None:
        task = db.get(Task, body.task_id)
        if task is None or task.project_id != project_id:
            raise ApiError(
                422, "validation_error", "The task must belong to this project.",
                [{"field": "task_id", "message": f"Task {body.task_id} is not in this project."}],
            )
    if body.slack_thread_id is not None:
        thread = db.get(SlackThread, body.slack_thread_id)
        if thread is None or thread.project_id != project_id:
            raise ApiError(
                422, "validation_error", "The Slack thread must belong to this project.",
                [{"field": "slack_thread_id", "message": f"Slack thread {body.slack_thread_id} is not in this project."}],
            )
    message = Message(
        project_id=project_id, sender_type="user", content=body.content, task_id=body.task_id, user_id=m.user.id,
        slack_thread_id=body.slack_thread_id,
    )
    db.add(message)
    db.commit()
    # AD-160: a new message has no review yet. Saying so here keeps the response from loading it, which would
    # take a connection that this request then holds until the background reply finishes.
    set_committed_value(message, "evaluation", None)
    request.app.state.streams.open(message.id)  # open now, so a browser that connects right away sees it all
    background.add_task(answer, request.app.state, message.id)
    return message


async def answer(state, message_id: int) -> None:
    """AD-66: run the chat work on its own threads, so waiting messages never hold the threads page loads use."""
    if state.chat_limiter is None:
        state.chat_limiter = anyio.CapacityLimiter(state.settings.chat_workers)
    await anyio.to_thread.run_sync(dispatch, state, message_id, limiter=state.chat_limiter)


HEARTBEAT_SECONDS = 15.0


@router.get("/{message_id}/stream")
async def stream_message(project_id: int, message_id: int, request: Request, db: Session = Depends(get_db)):
    """Server-sent events for one owner message (AD-91): runs, reply tokens, new messages, then done."""
    message = db.get(Message, message_id)
    if message is None or message.project_id != project_id:
        raise not_found("Message", message_id)
    stream = request.app.state.streams.get(message_id)
    db.close()  # AD-66: give the connection back; the stream can stay open for minutes

    async def events():
        if stream is None:  # finished before this server started, or long ago
            yield "event: done\ndata: {}\n\n"
            return
        seen = 0
        while True:
            new, done = await stream.wait_async(seen, HEARTBEAT_SECONDS)
            for event in new:
                yield event.sse()
            seen += len(new)
            if done and not new:
                return
            if not new:
                if await request.is_disconnected():
                    return
                yield ": keep-alive\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
