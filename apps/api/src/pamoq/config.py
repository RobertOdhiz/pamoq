"""Runtime configuration, read from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PrivateAttr, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from pamoq.model_providers import PROVIDERS, Connection, PlatformProvider


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres
    app_database_url: str = "postgresql://pamoq:pamoq@localhost:5433/pamoq_app"
    warehouse_database_url: str = "postgresql://pamoq:pamoq@localhost:5433/pamoq_warehouse"

    # Platform routing. A workspace can select its own model independently.
    llm_provider: Literal["ollama", "groq", "hosted"] = "ollama"
    groq_model: str = PROVIDERS["groq"][1]
    groq_api_key: SecretStr = SecretStr("")
    openrouter_model: str = PROVIDERS["openrouter"][1]
    openrouter_api_key: SecretStr = SecretStr("")
    gemini_model: str = PROVIDERS["gemini"][1]
    gemini_api_key: SecretStr = SecretStr("")
    platform_model_order: list[PlatformProvider] = Field(
        default_factory=lambda: ["groq", "openrouter", "gemini"])
    _linked_model: Connection | None = PrivateAttr(default=None)

    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5-coder:7b"
    llm_api_key: SecretStr = SecretStr("ollama")
    # Local Qwen uses native JSON schema output.
    llm_output_mode: Literal["native", "prompted", "tool"] = "native"
    # Send query results to the model to write the one-sentence answer. Turn off for tenants
    # who want to omit query result rows from model prompts.
    llm_sees_results: bool = True

    # Encrypts secrets at rest (Fernet key: 32 url-safe base64 bytes)
    master_key: SecretStr = SecretStr("")

    # Optional: pamoq's own Google service account (JSON key, or a path to the key file). Users can
    # share private sheets with its email. Workspaces can also add their own in Settings.
    google_service_account: SecretStr = SecretStr("")

    brevo_api_key: SecretStr = SecretStr("")
    brevo_sender_email: str = ""
    legacy_password_auth: bool = False

    # Optional "Continue with Google" sign-in: an OAuth client (Web application) from Google Cloud
    # Console, with {PUBLIC_URL}/api/v1/auth/google/callback as its authorised redirect URI
    google_oauth_client_id: str = ""
    google_oauth_client_secret: SecretStr = SecretStr("")
    # The address people open pamoq at (used to build the Google redirect address)
    public_url: str = "http://localhost:3000"

    # Where customer data is stored, shown to users (data residency). Set to the real region in prod.
    data_region: str = "Local development machine"

    uploads_dir: str = "/tmp/pamoq-uploads"
    ai_plan_timeout_s: int = 90              # the AI dashboard plan; after this the rules' plan stays
    processing_concurrency: int = 2          # uploads/rebuilds processed at once (small servers: 1)
    max_upload_mb: int = 50                  # small servers: 15–20 (a 15 MB file peaks near 500 MB)
    dlt_dir: str = "/tmp/pamoq-dlt"          # dlt pipeline state per tenant/connection
    sync_check_minutes: int = 1              # how often the scheduler looks for due syncs
    # Sync queue: workers scale with the backlog (one per `sync_per_worker` waiting) within these bounds
    sync_workers_min: int = 1
    sync_workers_max: int = 6
    sync_per_worker: int = 3
    sync_per_tenant: int = 2                 # max concurrent syncs for one workspace (fairness)
    sync_timeout_minutes: int = 15
    # Who runs syncs: the api itself ("api"), or separate `python -m pamoq.worker` processes ("worker")
    sync_runner: Literal["api", "worker"] = "api"
    # During an overlapping release, the previous API still owns in-flight work.
    resume_interrupted_on_startup: bool = True
    reset_stuck_on_startup: bool = True
    worker_poll_seconds: int = 5             # how quickly a worker picks up "Sync now"
    # Connections per pool (app database and warehouse). Small servers: 4 (see docker-compose.prod.yml)
    db_pool_size: int = 10
    session_days: int = 14
    cookie_secure: bool = False  # True behind HTTPS in production

    # Database connections: by default pamoq only connects to databases on public addresses, so a
    # workspace can't use it to reach internal services. Self-hosted installs next to their database
    # can allow private network addresses (10.x, 192.168.x, …). pamoq's own services stay blocked.
    db_allow_private_hosts: bool = False
    # Replicas (database connections kept in sync inside pamoq): limits per workspace and per table
    replica_max_mb: int = 1024
    replica_max_rows: int = 5_000_000

    web_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @model_validator(mode="after")
    def configure_llm(self) -> "Settings":
        if self.llm_provider == "hosted":
            self.llm_output_mode = "tool"
        elif self.llm_provider == "groq":
            self.llm_base_url = PROVIDERS["groq"][0]
            self.llm_model = self.groq_model
            self.llm_api_key = self.groq_api_key
            self.llm_output_mode = "tool"
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
