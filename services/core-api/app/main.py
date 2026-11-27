"""Entry point of the SupplySense core API."""

from fastapi import FastAPI

from app.config import settings
from app.shared import health

app = FastAPI(title=settings.app_name, version=settings.version)

app.include_router(health.router)
