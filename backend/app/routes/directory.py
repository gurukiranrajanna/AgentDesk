"""Every agent in the workspace, for @ mentions across projects (AD-41, used by the chat picker in AD-46)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.chat.mentions import project_slug
from app.deps import get_db
from app.models import Agent, Project
from app.schemas import DirectoryAgent

router = APIRouter(tags=["agents"], dependencies=[Depends(require_owner)])


@router.get("/api/agents", response_model=list[DirectoryAgent])
def directory(
    q: str = Query(default="", max_length=100, description="Keep agents whose handle, name or project matches"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Agents in every project of your workspace, by project then handle, with the @ that reaches each one."""
    rows = db.execute(select(Agent, Project).join(Project, Project.id == Agent.project_id)).all()
    needle = q.strip().lstrip("@").lower()
    found = []
    for agent, project in rows:
        slug = project_slug(project.name)
        mention = f"@{slug}/{agent.handle}"
        haystack = (mention[1:], agent.name.lower(), project.name.lower())
        if needle and not any(needle in h for h in haystack):
            continue
        found.append(DirectoryAgent(
            id=agent.id, name=agent.name, handle=agent.handle, colour=agent.colour,
            project_id=project.id, project_name=project.name, mention=mention,
        ))
    found.sort(key=lambda a: (a.project_name.lower(), a.project_id, a.handle))
    return found[:limit]
