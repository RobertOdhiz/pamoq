"""Provider defaults and model routing for analysis."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from openai import APIConnectionError, AsyncOpenAI
from pydantic_ai.exceptions import (
    FallbackExceptionGroup,
    ModelAPIError,
    ModelHTTPError,
    ModelRequestRejectedError,
)
from pydantic_ai.models import Model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

if TYPE_CHECKING:
    from pamoq.config import Settings
    from pamoq.deps import Services

Provider = Literal["claude", "chatgpt", "groq", "openrouter", "gemini"]
PlatformProvider = Literal["groq", "openrouter", "gemini"]

PROVIDERS: dict[Provider, tuple[str, str]] = {
    "claude": ("https://api.anthropic.com/v1", "claude-haiku-4-5"),
    "chatgpt": ("https://api.openai.com/v1", "gpt-5-mini"),
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    "openrouter": ("https://openrouter.ai/api/v1", "openrouter/auto"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.1-flash-lite"),
}


@dataclass(frozen=True)
class Connection:
    provider: Provider
    key: str = field(repr=False)
    model: str

    @property
    def url(self) -> str:
        return PROVIDERS[self.provider][0]

    def build(self) -> OpenAIChatModel:
        return OpenAIChatModel(self.model, provider=OpenAIProvider(openai_client=AsyncOpenAI(
            base_url=self.url, api_key=self.key, max_retries=0, timeout=25.0)))


def platform_connections(settings: "Settings") -> list[Connection]:
    configured = []
    for provider in dict.fromkeys(settings.platform_model_order):
        key = getattr(settings, f"{provider}_api_key").get_secret_value()
        if key:
            configured.append(Connection(provider, key, getattr(settings, f"{provider}_model")))
    return configured


def can_fail_over(error: Exception) -> bool:
    if isinstance(error, ModelRequestRejectedError):
        return True
    if isinstance(error, ModelHTTPError):
        return error.status_code in {401, 402, 403, 404, 408, 413, 429} or error.status_code >= 500
    return isinstance(error, (ModelAPIError, APIConnectionError, TimeoutError))


class AnalysisUnavailable(Exception):
    pass


def unavailable(settings: "Settings") -> AnalysisUnavailable:
    if settings._linked_model is not None:
        return AnalysisUnavailable(
            "Your selected AI provider is unavailable or has reached a usage limit. "
            "Switch providers in Settings → AI providers, or use platform AI.")
    return AnalysisUnavailable(
        "Platform AI is busy or temporarily unavailable. Try again shortly, or connect your own "
        "AI provider in Settings → AI providers.")


def is_unavailable(error: Exception) -> bool:
    return isinstance(error, (AnalysisUnavailable, FallbackExceptionGroup)) or can_fail_over(error)


def platform_model(settings: "Settings") -> Model:
    models = [connection.build() for connection in platform_connections(settings)]
    if not models:
        raise unavailable(settings)
    return FallbackModel(*models, fallback_on=can_fail_over) if len(models) > 1 else models[0]


async def for_tenant(svc: "Services", tenant_id) -> "Settings":
    async with svc.app_db.connection() as conn:
        row = await (await conn.execute(
            """SELECT p.provider, p.key_enc FROM model_connections p
               JOIN tenants t ON t.id = p.tenant_id AND t.primary_model_provider = p.provider
               WHERE p.tenant_id = %s""",
            (tenant_id,),
        )).fetchone()
    if row is None:
        return svc.settings
    provider = row["provider"]
    scoped = svc.settings.model_copy(update={"llm_output_mode": "tool"})
    scoped._linked_model = Connection(provider, svc.vault.decrypt(row["key_enc"]), PROVIDERS[provider][1])
    return scoped
