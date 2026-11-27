"""Settings read from environment variables (set by Docker Compose or the shell)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CORE_API_")

    app_name: str = "SupplySense core API"
    environment: str = "local"  # local, test or cloud
    version: str = "0.1.0"


settings = Settings()
