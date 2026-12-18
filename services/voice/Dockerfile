FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models/huggingface

# Run as a normal user, not root.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir /models && chown appuser:appuser /models

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=appuser:appuser app/ app/

USER appuser

EXPOSE 8000
# Speech models are downloaded on first start into /models (a Docker volume, so only once) and loaded into memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
