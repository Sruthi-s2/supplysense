"""Agents service settings, read from environment variables with the prefix AGENTS_."""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTS_")

    # The core API (inside Docker: http://core-api:8000). Every call carries the person's own access token.
    core_api_url: str = "http://localhost:8001"

    # The agents' own database: conversations (LangGraph checkpoints) and the list of threads.
    # Empty = keep everything in memory (tests and quick local runs; lost on restart).
    database_url: str = ""

    # Local model: Qwen through Ollama on the laptop (Docker reaches it at host.docker.internal).
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"

    # Cloud model, used only when the platform admin offers it AND the company owner opts in.
    # If the cloud model fails, the agents fall back to the local model.
    cloud_provider: Literal["bedrock", "anthropic", "openai"] = "bedrock"
    bedrock_region: str = "us-east-1"
    bedrock_model_id: str = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"  # copy yours from the Bedrock console
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    openai_api_key: str = ""
    openai_model: str = "gpt-5-mini"
    openai_base_url: str = "https://api.openai.com/v1"

    # Workflows (scheduled agent runs with nobody signed in): the shared secret the core API accepts for a
    # read-only "agent" member, the time zone of the schedule, and how often to check for due workflows.
    internal_token: str = ""
    mailpit_url: str = ""          # e.g. http://mailpit:8025; empty = no email intake
    mail_domain: str = "supplysense.test"  # orders@<company>.<domain> and invoices@<company>.<domain>
    timezone: str = "UTC"
    scheduler_seconds: int = 60  # 0 = no scheduler (workflows still run with "Run now")

    max_agent_steps: int = 6        # model turns of one specialist per task
    max_delegations: int = 4        # specialist tasks per question
    llm_timeout_seconds: int = 120


settings = Settings()
