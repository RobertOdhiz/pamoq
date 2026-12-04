import httpx
import httpx2
import pytest
from openai import AsyncOpenAI
from pydantic_ai import Agent

from pamoq import model_providers
from pamoq.ask import make_model
from pamoq.config import Settings
from pamoq.health import check_llm


@pytest.mark.parametrize("provider", ["groq", "ollama"])
def test_provider_switch_uses_its_own_settings(monkeypatch, provider):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("LLM_MODEL", "qwen2.5-coder:7b")
    monkeypatch.setenv("LLM_API_KEY", "ollama")
    monkeypatch.setenv("LLM_OUTPUT_MODE", "native")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")

    settings = Settings(_env_file=None)
    model = make_model(settings)

    if provider == "groq":
        assert str(model.client.base_url) == "https://api.groq.com/openai/v1/"
        assert model.model_name == "openai/gpt-oss-20b"
        assert model.client.api_key == "test-groq-key"
        assert settings.llm_output_mode == "tool"
    else:
        assert str(model.client.base_url) == "http://localhost:11434/v1/"
        assert model.model_name == "qwen2.5-coder:7b"
        assert model.client.api_key == "ollama"
        assert settings.llm_output_mode == "native"


@pytest.mark.anyio
async def test_groq_health_uses_configured_key_and_model():
    settings = Settings(_env_file=None, llm_provider="groq", groq_api_key="test-groq-key")

    def list_models(request):
        assert str(request.url) == "https://api.groq.com/openai/v1/models"
        assert request.headers["Authorization"] == "Bearer test-groq-key"
        return httpx.Response(200, json={"data": [{"id": settings.groq_model}]})

    assert (await check_llm(settings, httpx.MockTransport(list_models)))["ok"]


@pytest.mark.anyio
async def test_platform_falls_back_on_rate_limit(monkeypatch):
    settings = Settings(
        _env_file=None, llm_provider="hosted",
        platform_model_order=["groq", "openrouter", "gemini"],
        groq_api_key="test-platform-groq", openrouter_api_key="test-platform-openrouter",
        gemini_api_key="",
    )
    calls = []

    def complete(request):
        calls.append((str(request.url), request.headers["authorization"]))
        if request.url.host == "api.groq.com":
            return httpx2.Response(429, json={"error": {"message": "Rate limited"}})
        return httpx2.Response(200, json={
            "id": "test", "created": 1, "object": "chat.completion", "model": "test-model",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "Fallback worked"}}],
        })

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(complete)) as client:
        monkeypatch.setattr(model_providers, "AsyncOpenAI",
                            lambda **kwargs: AsyncOpenAI(http_client=client, **kwargs))
        out = await Agent(make_model(settings)).run("Say hello.")

    assert out.output == "Fallback worked"
    assert calls == [
        ("https://api.groq.com/openai/v1/chat/completions", "Bearer test-platform-groq"),
        ("https://openrouter.ai/api/v1/chat/completions", "Bearer test-platform-openrouter"),
    ]


@pytest.mark.anyio
async def test_platform_health_hides_model_identity():
    settings = Settings(_env_file=None, llm_provider="hosted", groq_api_key="test-key",
                        platform_model_order=["groq"])

    def list_models(request):
        return httpx.Response(200, json={"data": [{"id": settings.groq_model}]})

    health = await check_llm(settings, httpx.MockTransport(list_models))
    assert health["ok"]
    assert "slowly" in health["detail"]
    assert settings.groq_model not in health["detail"]
    assert "groq" not in health["detail"].lower()


@pytest.mark.parametrize("provider", list(model_providers.PROVIDERS))
@pytest.mark.anyio
async def test_connection_probe_exercises_structured_output(monkeypatch, provider):
    import json

    from pamoq.routes.models import verify

    url, model = model_providers.PROVIDERS[provider]
    connection = model_providers.Connection(provider, "test-workspace-key", model)
    requests = []

    def complete(request):
        requests.append(request)
        body = json.loads(request.content)
        assert body["model"] == model
        tool = body["tools"][0]["function"]["name"]
        return httpx2.Response(200, json={
            "id": "test", "created": 1, "object": "chat.completion", "model": model,
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "tool_calls": [{
                    "id": "probe", "type": "function",
                    "function": {"name": tool, "arguments": '{"value": 7}'},
                }],
            }}],
        })

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(complete)) as client:
        monkeypatch.setattr(model_providers, "AsyncOpenAI",
                            lambda **kwargs: AsyncOpenAI(http_client=client, **kwargs))
        await verify(connection)

    assert len(requests) == 1
    assert str(requests[0].url) == f"{url}/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer test-workspace-key"
