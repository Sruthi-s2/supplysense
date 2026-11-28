"""Health checks used by Docker Compose now and by Kubernetes later.

/health  liveness:  the process is up and answering (restart it if not)
/ready   readiness: the API can serve requests, including reaching the database (send traffic only if so)
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import settings
from app.shared.db import database_is_reachable

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "core-api", "version": settings.version, "environment": settings.environment}


@router.get("/ready")
def ready() -> JSONResponse:
    if database_is_reachable():
        return JSONResponse({"status": "ready", "database": "ok"})
    return JSONResponse({"status": "not ready", "database": "unreachable"}, status_code=503)
