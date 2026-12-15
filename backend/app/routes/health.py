"""Health check (AD-86): reports that the app and its database are up."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.errors import error_body

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health(request: Request):
    try:
        with request.app.state.db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(error_body("database_unavailable", "The database is not reachable."), status_code=503)
    return {"status": "ok", "database": "ok", "version": request.app.version}
