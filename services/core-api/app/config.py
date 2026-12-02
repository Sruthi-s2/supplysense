"""Settings read from environment variables (set by Docker Compose or the shell)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CORE_API_")

    app_name: str = "SupplySense core API"
    environment: str = "local"  # local, test or cloud
    version: str = "0.1.0"

    # Connection for the running API. Uses the restricted core_app account, never the owner.
    # Example: postgresql+psycopg://core_app:PASSWORD@postgres:5432/supplysense
    database_url: str = ""

    # Token checks (ADR 0001). The issuer is what Keycloak writes into every token ("iss");
    # the JWKS address is where the API downloads Keycloak's public keys. Inside Docker the two
    # differ: tokens say localhost:8080, but the API reaches Keycloak as keycloak:8080.
    keycloak_issuer: str = "http://localhost:8080/realms/supplysense"
    keycloak_jwks_url: str = "http://localhost:8080/realms/supplysense/protocol/openid-connect/certs"
    # Apps (Keycloak clients) whose tokens are accepted, comma separated ("azp" claim).
    allowed_clients: str = "supplysense-web"

    # Outgoing email (payment reminders). Empty host = email is off: reminders are recorded but not sent.
    # Locally Docker Compose points this at Mailpit, which catches every message (http://localhost:8025).
    smtp_host: str = ""
    smtp_port: int = 1025
    mail_from: str = "billing@supplysense.local"
    # Where "Request a demo" from the public website is announced (the platform team). Mailpit locally.
    platform_team_email: str = "platform-team@supplysense.local"

    # The internal ML service (payment-delay risk on Collections). Empty URL = no predictions are shown.
    ml_service_url: str = ""
    ml_service_token: str = ""

    # Inviting new people: the core API's Keycloak service account (client credentials) creates their sign-in and
    # Keycloak emails them a link to choose a password. Empty secret = invitations are off.
    keycloak_admin_url: str = "http://localhost:8080"
    keycloak_realm: str = "supplysense"
    keycloak_admin_client_id: str = "supplysense-core-api"
    keycloak_admin_client_secret: str = ""
    public_url: str = "http://localhost:8000"   # the web app, where people land after choosing a password

    # Shared secret of the AI agents service, for workflows that run with nobody signed in (ADR 0005).
    # With it the agents read one company's data as a read-only "agent" member; they can never change anything:
    # every change is approved and made later by a person with their own token. Empty = turned off.
    agents_token: str = ""

    @property
    def allowed_client_ids(self) -> frozenset[str]:
        return frozenset(client.strip() for client in self.allowed_clients.split(",") if client.strip())


settings = Settings()
