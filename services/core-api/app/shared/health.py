"""Health check used by Docker Compose now and by Kubernetes later."""

from fastapi import APIRouter

from app.config import settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    """Liveness: the process is up and answering. Database checks are added with the database."""
    return {"status": "ok", "service": "core-api", "version": settings.version, "environment": settings.environment}
