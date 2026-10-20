"""LLM providers (Ollama, Anthropic) and the structured-output helper used by both graphs."""

from __future__ import annotations

import copy
import json
import re
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from agent_factory.errors import ProviderError, StructuredOutputError
from agent_factory.providers.protocols import ChatMessage, LLMProvider, LLMResponse, LLMUsage
from agent_factory.resilience import ResilientCaller, raise_for_status
from agent_factory.usage import UsageMeter


def inline_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve local `$ref`s into `$defs` so every provider's schema support can handle it."""
    defs: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                target = copy.deepcopy(defs[ref.removeprefix("#/$defs/")])
                merged = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
                return resolve(merged)
            return {k: resolve(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(item) for item in node]
        return node

    resolved = resolve(schema)
    assert isinstance(resolved, dict)
    return resolved


class OllamaLLM:
    name = "ollama"

    def __init__(
        self, client: httpx.AsyncClient, base_url: str, num_ctx: int, caller: ResilientCaller
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._num_ctx = num_ctx
        self._call = caller

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_ctx": self._num_ctx,
                "num_predict": max_tokens,
            },
        }
        if json_schema is not None:
            body["format"] = json_schema

        async def send() -> LLMResponse:
            response = await self._client.post(f"{self._base_url}/api/chat", json=body)
            raise_for_status(self.name, response)
            data = response.json()
            message = data.get("message") or {}
            text = message.get("content")
            if not isinstance(text, str):
                raise ProviderError(self.name, "response has no message content")
            return LLMResponse(
                text=text,
                usage=LLMUsage(
                    input_tokens=int(data.get("prompt_eval_count", 0)),
                    output_tokens=int(data.get("eval_count", 0)),
                ),
                model=model,
            )

        return await self._call(send)


class AnthropicLLM:
    """Anthropic Messages API over HTTP. Structured output uses a forced tool call."""

    name = "anthropic"

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_url: str,
        api_key: str,
        api_version: str,
        caller: ResilientCaller,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._headers = {
            "x-api-key": api_key,
            "anthropic-version": api_version,
            "content-type": "application/json",
        }
        self._call = caller

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages if m.role != "system"],
        }
        # Temperature is deliberately not sent: newer Claude models constrain sampling parameters,
        # and the defaults are appropriate for every call this application makes.
        del temperature
        if system:
            body["system"] = system
        if json_schema is not None:
            body["tools"] = [
                {
                    "name": "emit_result",
                    "description": "Return the result as structured data.",
                    "input_schema": json_schema,
                }
            ]
            body["tool_choice"] = {"type": "tool", "name": "emit_result"}

        async def send() -> LLMResponse:
            response = await self._client.post(
                f"{self._base_url}/v1/messages", json=body, headers=self._headers
            )
            raise_for_status(self.name, response)
            data = response.json()
            text = _anthropic_text(data, structured=json_schema is not None)
            usage = data.get("usage") or {}
            return LLMResponse(
                text=text,
                usage=LLMUsage(
                    input_tokens=int(usage.get("input_tokens", 0)),
                    output_tokens=int(usage.get("output_tokens", 0)),
                ),
                model=str(data.get("model", model)),
            )

        return await self._call(send)


class OpenAICompatibleLLM:
    """OpenAI Chat Completions wire format, served by many hosted and self-hosted providers.

    Structured output uses `response_format`. Support differs between providers, so the mode is
    configurable: `json_schema` sends the schema itself; `json_object` asks for JSON mode and puts
    the schema in a system message. Either way the result is validated (and retried) by
    `generate_structured`.
    """

    name = "openai_compatible"

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_url: str,
        api_key: str,
        structured_mode: str,
        caller: ResilientCaller,
    ) -> None:
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._headers = {"authorization": f"Bearer {api_key}", "content-type": "application/json"}
        self._structured_mode = structured_mode
        self._call = caller

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        json_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        wire = [{"role": m.role, "content": m.content} for m in messages]
        body: dict[str, Any] = {"model": model, "temperature": temperature, "max_tokens": max_tokens}
        if json_schema is not None:
            if self._structured_mode == "json_schema":
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": re.sub(r"[^A-Za-z0-9_-]", "_", str(json_schema.get("title", "result")))[:64],
                        "schema": json_schema,
                    },
                }
            else:
                body["response_format"] = {"type": "json_object"}
                wire.insert(
                    0,
                    {
                        "role": "system",
                        "content": "Respond with one JSON object that validates against this JSON schema:\n"
                        + json.dumps(json_schema),
                    },
                )
        body["messages"] = wire

        async def send() -> LLMResponse:
            response = await self._client.post(
                f"{self._base_url}/chat/completions", json=body, headers=self._headers
            )
            raise_for_status(self.name, response)
            data = response.json()
            choices = data.get("choices") or []
            message = (choices[0].get("message") or {}) if choices else {}
            text = message.get("content")
            if not isinstance(text, str):
                raise ProviderError(self.name, "response has no message content")
            usage = data.get("usage") or {}
            return LLMResponse(
                text=text,
                usage=LLMUsage(
                    input_tokens=int(usage.get("prompt_tokens", 0)),
                    output_tokens=int(usage.get("completion_tokens", 0)),
                ),
                model=str(data.get("model", model)),
            )

        return await self._call(send)


def _anthropic_text(data: dict[str, Any], *, structured: bool) -> str:
    blocks = data.get("content") or []
    if structured:
        for block in blocks:
            if block.get("type") == "tool_use":
                return json.dumps(block.get("input", {}))
        raise ProviderError("anthropic", "structured call returned no tool_use block")
    texts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
    if not texts:
        raise ProviderError("anthropic", "response has no text content")
    return "".join(texts)


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def _extract_json(text: str) -> str:
    stripped = _FENCE_RE.sub("", text.strip()).strip()
    if stripped.startswith("{"):
        return stripped
    start, end = stripped.find("{"), stripped.rfind("}")
    if start != -1 and end > start:
        return stripped[start : end + 1]
    return stripped


async def complete_text(
    llm: LLMProvider,
    messages: list[ChatMessage],
    *,
    model: str,
    meter: UsageMeter,
    max_tokens: int = 2048,
    temperature: float = 0.3,
) -> str:
    meter.check()
    response = await llm.complete(messages, model=model, max_tokens=max_tokens, temperature=temperature)
    meter.record(response.usage)
    return response.text


async def generate_structured[T: BaseModel](
    llm: LLMProvider,
    messages: list[ChatMessage],
    schema: type[T],
    *,
    model: str,
    meter: UsageMeter,
    max_tokens: int = 2048,
    temperature: float = 0.2,
    parse_retries: int = 2,
) -> T:
    """Ask for JSON matching `schema`; on a parse failure, show the model the error and retry."""
    json_schema = inline_json_schema(schema.model_json_schema())
    conversation = list(messages)
    last_error = ""
    for _ in range(parse_retries + 1):
        meter.check()
        response = await llm.complete(
            conversation,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            json_schema=json_schema,
        )
        meter.record(response.usage)
        try:
            return schema.model_validate_json(_extract_json(response.text))
        except ValidationError as exc:
            last_error = _compact_validation_error(exc)
            conversation = [
                *messages,
                ChatMessage(role="assistant", content=response.text[:6000]),
                ChatMessage(
                    role="user",
                    content=(
                        "That output did not match the required JSON schema. Errors:\n"
                        f"{last_error}\nReturn only the corrected JSON object."
                    ),
                ),
            ]
    raise StructuredOutputError(llm.name, f"{schema.__name__}: {last_error}")


def _compact_validation_error(exc: ValidationError) -> str:
    lines = []
    for err in exc.errors()[:8]:
        location = ".".join(str(part) for part in err["loc"]) or "(root)"
        lines.append(f"- {location}: {err['msg']}")
    return "\n".join(lines)
