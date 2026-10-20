"""OpenAI-compatible LLM provider: wire format, both structured-output modes, and config errors."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx
from pydantic import SecretStr

from agent_factory.config import Settings
from agent_factory.errors import ConfigError, ProviderError
from agent_factory.providers.llm import OpenAICompatibleLLM, generate_structured
from agent_factory.providers.protocols import ChatMessage
from agent_factory.providers.registry import build_providers
from agent_factory.resilience import CircuitBreaker, ResilientCaller
from agent_factory.schemas.research import SourceNotes
from agent_factory.usage import UsageMeter

BASE = "https://llm.example.test/openai/v1"
NOTES = {"relevant": True, "summary": "A summary.", "key_points": ["One"], "excerpts": []}


def _caller() -> ResilientCaller:
    return ResilientCaller(
        name="openai_compatible",
        breaker=CircuitBreaker(name="openai_compatible", failure_threshold=5, reset_after_s=30),
        limiter=None,
        per_minute=0,
        attempts=1,
    )


def _completion(content: str) -> dict[str, Any]:
    return {
        "model": "served-model",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
    }


@pytest.mark.parametrize("mode", ["json_schema", "json_object"])
@respx.mock
async def test_structured_output_in_both_modes(mode: str) -> None:
    route = respx.post(f"{BASE}/chat/completions").mock(
        return_value=httpx.Response(200, json=_completion(json.dumps(NOTES)))
    )
    async with httpx.AsyncClient() as client:
        llm = OpenAICompatibleLLM(
            client, base_url=BASE, api_key="sk-test", structured_mode=mode, caller=_caller()
        )
        meter = UsageMeter(
            token_budget=10_000, cost_budget_usd=1.0, cost_input_per_mtok=0, cost_output_per_mtok=0
        )
        notes = await generate_structured(
            llm, [ChatMessage(role="user", content="Summarise.")], SourceNotes, model="m", meter=meter
        )
    assert notes.summary == "A summary."
    sent = json.loads(route.calls.last.request.content)
    assert route.calls.last.request.headers["authorization"] == "Bearer sk-test"
    assert sent["model"] == "m"
    if mode == "json_schema":
        assert sent["response_format"]["type"] == "json_schema"
        assert sent["response_format"]["json_schema"]["name"] == "SourceNotes"
        assert sent["messages"][0]["role"] == "user"
    else:
        assert sent["response_format"] == {"type": "json_object"}
        assert sent["messages"][0]["role"] == "system"
        assert "SourceNotes" in sent["messages"][0]["content"]
    assert meter.tokens == 18


@respx.mock
async def test_missing_content_is_a_typed_error() -> None:
    respx.post(f"{BASE}/chat/completions").mock(return_value=httpx.Response(200, json={"choices": []}))
    async with httpx.AsyncClient() as client:
        llm = OpenAICompatibleLLM(
            client, base_url=BASE, api_key="k", structured_mode="json_schema", caller=_caller()
        )
        with pytest.raises(ProviderError):
            await llm.complete([ChatMessage(role="user", content="hi")], model="m")


def test_registry_requires_url_key_and_model() -> None:
    base = Settings(_env_file=None, llm_provider="openai_compatible", research_model="m")
    with pytest.raises(ConfigError, match="OPENAI_COMPAT_BASE_URL"):
        build_providers(base, redis=None, credentials={})
    with pytest.raises(ConfigError, match="OPENAI_COMPAT_API_KEY"):
        build_providers(base.model_copy(update={"openai_compat_base_url": BASE}), redis=None, credentials={})
    no_model = Settings(_env_file=None, llm_provider="openai_compatible", openai_compat_base_url=BASE)
    with pytest.raises(ConfigError, match="RESEARCH_MODEL"):
        build_providers(no_model, redis=None, credentials={"openai_compat_api_key": "k"})
    configured = base.model_copy(
        update={"openai_compat_base_url": BASE, "openai_compat_api_key": SecretStr("k")}
    )
    providers = build_providers(configured, redis=None, credentials={})
    assert isinstance(providers.llm, OpenAICompatibleLLM)
    assert providers.research_model == "m"
