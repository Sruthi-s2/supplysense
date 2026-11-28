"""Gateway settings, read from environment variables with the prefix GATEWAY_."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATEWAY_")

    # The gateway's own address as the browser sees it (Keycloak sends the browser back here).
    public_url: str = "http://localhost:8000"
    # Where the browser lands after login and logout (the web app; the gateway itself for now).
    web_app_url: str = "http://localhost:8000"

    # Keycloak has two addresses (ADR 0001): the browser uses localhost:8080 for the login page,
    # while the gateway talks to Keycloak inside Docker as keycloak:8080 (token exchange, public keys).
    keycloak_public_url: str = "http://localhost:8080/realms/supplysense"
    keycloak_internal_url: str = "http://localhost:8080/realms/supplysense"
    client_id: str = "supplysense-web"
    client_secret: str = ""
    # "organization:*" asks for all of the person's companies in the token.
    scopes: str = "openid profile email organization:*"

    redis_url: str = "redis://localhost:6379/0"
    core_api_url: str = "http://localhost:8001"

    # Session cookie. Idle timeout and absolute maximum match the Keycloak realm (30 minutes, 10 hours).
    cookie_name: str = "ss_session"
    cookie_secure: bool = False  # True in the cloud (HTTPS only)
    session_idle_seconds: int = 1800
    session_max_seconds: int = 36000

    @property
    def callback_url(self) -> str:
        return f"{self.public_url}/auth/callback"

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset({self.public_url, self.web_app_url})


settings = Settings()
