"""Gateway settings, read from environment variables with the prefix GATEWAY_."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATEWAY_")

    # The gateway's own address as the browser sees it (Keycloak sends the browser back here).
    public_url: str = "http://localhost:8000"
    # Where the browser lands after login and logout (the web app, served through the gateway).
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
    # The AI agents service (ADR 0004, 0005); it only ever acts with the signed-in person's own token.
    agents_url: str = "http://localhost:8003"
    # The voice service (live calls). Only the gateway connects to it, with this shared secret and the person's token.
    voice_url: str = "ws://localhost:8002"
    voice_internal_token: str = ""
    voice_max_call_seconds: int = 1800     # a call ends after 30 minutes
    voice_check_seconds: int = 30          # how often a call re-checks the login and refreshes the token
    # The built web app (nginx). Every address that is not /auth, /api or /health is fetched from here.
    web_url: str = "http://localhost:3000"
    # Other pages allowed to send changes (comma separated), e.g. the Vite dev server http://localhost:5173.
    extra_origins: str = ""

    # The read-only demo company on the landing page ("Try the live demo"): a viewer account whose sign-in is shown
    # to visitors on purpose. Empty password = the demo button is hidden.
    demo_username: str = "demo"
    demo_password: str = ""
    # "Request a demo" from the public page: at most this many per visitor address per hour (spam protection).
    demo_requests_per_hour: int = 5
    # Partner API (/partner-api/...): calls per API key per minute, counted in Redis.
    partner_api_per_minute: int = 60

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
        extra = {origin.strip() for origin in self.extra_origins.split(",") if origin.strip()}
        return frozenset({self.public_url, self.web_app_url, *extra})


settings = Settings()
