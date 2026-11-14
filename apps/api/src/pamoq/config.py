"""Runtime configuration, read from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres
    app_database_url: str = "postgresql://pamoq:pamoq@localhost:5433/pamoq_app"
    warehouse_database_url: str = "postgresql://pamoq:pamoq@localhost:5433/pamoq_warehouse"

    # Metabase (internal only, never exposed to the browser)
    metabase_url: str = "http://localhost:3030"
    metabase_admin_email: str = "admin@pamoq.local"
    metabase_admin_password: SecretStr = SecretStr("change-me")
    metabase_embedding_secret: SecretStr = SecretStr("change-me")
    metabase_site_name: str = "pamoq"

    # LLM: any OpenAI-compatible endpoint. Ollama locally, OpenRouter in prod.
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5-coder:7b"
    llm_api_key: SecretStr = SecretStr("ollama")
    # How the model returns structured answers. Local Qwen via Ollama only works with "native"
    # (JSON schema); hosted models on OpenRouter usually do best with "tool".
    llm_output_mode: Literal["native", "prompted", "tool"] = "native"
    # Send query results to the model to write the one-sentence answer. Turn off for tenants
    # who don't want their data leaving pamoq (the model then only sees table structure).
    llm_sees_results: bool = True

    # Address the *browser* uses to load embedded dashboards (iframes)
    metabase_public_url: str = "http://localhost:3030"

    # Encrypts secrets at rest (Fernet key: 32 url-safe base64 bytes)
    master_key: SecretStr = SecretStr("")

    uploads_dir: str = "/tmp/pamoq-uploads"
    session_days: int = 14
    cookie_secure: bool = False  # True behind HTTPS in production

    web_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])


@lru_cache
def get_settings() -> Settings:
    return Settings()
