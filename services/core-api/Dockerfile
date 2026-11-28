FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Run as a normal user, not root.
RUN useradd --create-home --uid 10001 appuser

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --chown gives the app user ownership, so it can read the code even if the
# files on the host were saved with owner-only permissions.
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser migrations/ migrations/
COPY --chown=appuser:appuser app/ app/

USER appuser

EXPOSE 8000
# Default: run the API. The migration job uses the same image with "alembic upgrade head".
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
