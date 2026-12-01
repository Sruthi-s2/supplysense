from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ML_SERVICE_")

    # Trained models, one file per company: <models_dir>/payment_delay/<company id>.joblib (from the notebook).
    models_dir: Path = Path("/models")
    # Shared secret with the core API: this service is internal and is not reachable through the gateway.
    internal_token: str = ""


settings = Settings()
