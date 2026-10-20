"""Builds the provider set for a deployment profile from Settings and stored credentials.

Credentials saved in the Settings screen (encrypted in the database) take precedence over
environment variables, so keys can be rotated without a redeploy.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import httpx
from redis.asyncio import Redis

from agent_factory.config import Settings
from agent_factory.errors import ConfigError
from agent_factory.providers.embeddings import OllamaEmbeddings, VoyageEmbeddings
from agent_factory.providers.extract import BuiltinExtractor, FirecrawlExtractor, YouTubeTranscripts
from agent_factory.providers.llm import AnthropicLLM, OllamaLLM, OpenAICompatibleLLM
from agent_factory.providers.protocols import (
    EmbeddingProvider,
    Extractor,
    LLMProvider,
    SearchProvider,
    TranscriptProvider,
)
from agent_factory.providers.search import SearxngSearch, TavilySearch
from agent_factory.research.fetcher import CompliantFetcher
from agent_factory.resilience import CircuitBreaker, RateLimiter, ResilientCaller

CREDENTIAL_NAMES: tuple[str, ...] = (
    "anthropic_api_key",
    "openai_compat_api_key",
    "tavily_api_key",
    "firecrawl_api_key",
    "voyage_api_key",
)

# Breakers are process-wide so repeated failures across jobs open the circuit.
_BREAKERS: dict[str, CircuitBreaker] = {}


def breaker_for(settings: Settings, name: str) -> CircuitBreaker:
    if name not in _BREAKERS:
        _BREAKERS[name] = CircuitBreaker(
            name=name,
            failure_threshold=settings.circuit_failure_threshold,
            reset_after_s=settings.circuit_reset_after_s,
        )
    return _BREAKERS[name]


def breaker_states() -> dict[str, str]:
    return {name: breaker.state for name, breaker in _BREAKERS.items()}


def resolve_secret(settings: Settings, credentials: Mapping[str, str], name: str) -> str | None:
    stored = credentials.get(name)
    if stored:
        return stored
    value = getattr(settings, name, None)
    if value is None:
        return None
    secret = value.get_secret_value().strip()
    return secret or None


@dataclass
class Providers:
    llm: LLMProvider
    embeddings: EmbeddingProvider
    search: SearchProvider
    extractor: Extractor
    transcripts: TranscriptProvider
    fetcher: CompliantFetcher
    research_model: str
    verifier_model: str
    agent_model: str
    http: httpx.AsyncClient

    async def aclose(self) -> None:
        await self.http.aclose()


def build_providers(
    settings: Settings,
    *,
    redis: Redis | None,
    credentials: Mapping[str, str],
    http_client: httpx.AsyncClient | None = None,
) -> Providers:
    http = http_client or httpx.AsyncClient(
        timeout=httpx.Timeout(settings.provider_timeout_s, read=settings.llm_timeout_s),
        limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
    )
    limiter = RateLimiter(redis) if redis is not None else None

    def caller(name: str) -> ResilientCaller:
        return ResilientCaller(
            name=name,
            breaker=breaker_for(settings, name),
            limiter=limiter,
            per_minute=settings.provider_rate_per_minute,
            attempts=settings.provider_max_attempts,
        )

    llm: LLMProvider
    if settings.llm_provider == "anthropic":
        key = resolve_secret(settings, credentials, "anthropic_api_key")
        if not key:
            raise ConfigError("LLM_PROVIDER=anthropic requires ANTHROPIC_API_KEY")
        if not settings.resolved_research_model:
            raise ConfigError("LLM_PROVIDER=anthropic requires RESEARCH_MODEL")
        llm = AnthropicLLM(
            http,
            base_url=settings.anthropic_base_url,
            api_key=key,
            api_version=settings.anthropic_api_version,
            caller=caller("anthropic"),
        )
    elif settings.llm_provider == "openai_compatible":
        key = resolve_secret(settings, credentials, "openai_compat_api_key")
        if not settings.openai_compat_base_url:
            raise ConfigError("LLM_PROVIDER=openai_compatible requires OPENAI_COMPAT_BASE_URL")
        if not key:
            raise ConfigError("LLM_PROVIDER=openai_compatible requires OPENAI_COMPAT_API_KEY")
        if not settings.resolved_research_model:
            raise ConfigError("LLM_PROVIDER=openai_compatible requires RESEARCH_MODEL")
        llm = OpenAICompatibleLLM(
            http,
            base_url=settings.openai_compat_base_url,
            api_key=key,
            structured_mode=settings.openai_compat_structured_mode,
            caller=caller("openai_compatible"),
        )
    else:
        llm = OllamaLLM(http, settings.ollama_base_url, settings.ollama_num_ctx, caller("ollama"))

    embeddings: EmbeddingProvider
    if settings.embedding_provider == "voyage":
        key = resolve_secret(settings, credentials, "voyage_api_key")
        if not key:
            raise ConfigError("EMBEDDING_PROVIDER=voyage requires VOYAGE_API_KEY")
        embeddings = VoyageEmbeddings(
            http,
            base_url=settings.voyage_base_url,
            api_key=key,
            model=settings.voyage_model,
            caller=caller("voyage"),
        )
    else:
        embeddings = OllamaEmbeddings(
            http, settings.ollama_base_url, settings.ollama_embed_model, caller("ollama-embed")
        )

    search: SearchProvider
    if settings.search_provider == "tavily":
        key = resolve_secret(settings, credentials, "tavily_api_key")
        if not key:
            raise ConfigError("SEARCH_PROVIDER=tavily requires TAVILY_API_KEY")
        search = TavilySearch(http, base_url=settings.tavily_base_url, api_key=key, caller=caller("tavily"))
    else:
        search = SearxngSearch(http, settings.searxng_url, caller("searxng"))

    fetcher = CompliantFetcher(
        http,
        user_agent=settings.research_user_agent,
        limiter=limiter,
        per_domain_per_minute=settings.research_domain_rate_per_minute,
        timeout_s=settings.research_fetch_timeout_s,
        max_bytes=settings.research_max_bytes,
        allow_private_hosts=settings.research_allow_private_hosts,
    )

    extractor: Extractor
    if settings.extract_provider == "firecrawl":
        key = resolve_secret(settings, credentials, "firecrawl_api_key")
        if not key:
            raise ConfigError("EXTRACT_PROVIDER=firecrawl requires FIRECRAWL_API_KEY")
        extractor = FirecrawlExtractor(
            http,
            fetcher,
            base_url=settings.firecrawl_base_url,
            api_key=key,
            caller=caller("firecrawl"),
        )
    else:
        extractor = BuiltinExtractor(fetcher)

    return Providers(
        llm=llm,
        embeddings=embeddings,
        search=search,
        extractor=extractor,
        transcripts=YouTubeTranscripts(fetcher),
        fetcher=fetcher,
        research_model=settings.resolved_research_model,
        verifier_model=settings.resolved_verifier_model,
        agent_model=settings.resolved_agent_model,
        http=http,
    )
