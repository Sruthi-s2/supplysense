FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Run as a normal user, not root.
RUN useradd --create-home --uid 10001 appuser

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=appuser:appuser app/ app/

USER appuser

EXPOSE 8000
# Trained models are mounted read-only at /models (locally from ml/models; in the cloud from object storage).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
