"""Application configuration and deployment-profile detection.

Every tunable value lives here and is read from the environment (or `.env`). Nothing else in
the codebase reads `os.environ` directly, so the full configuration surface is visible in one
place and mirrored in `.env.example`.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(StrEnum):
    LOCAL = "local"
    CODESPACES = "codespaces"
    AWS = "aws"


class TelegramMode(StrEnum):
    POLLING = "polling"
    WEBHOOK = "webhook"


def detect_app_env(explicit: str | None, environ: Mapping[str, str]) -> AppEnv:
    """Explicit APP_ENV always wins; otherwise Codespaces is detected, else local."""
    if explicit and explicit.strip():
        return AppEnv(explicit.strip().lower())
    if environ.get("CODESPACES", "").strip().lower() == "true":
        return AppEnv.CODESPACES
    return AppEnv.LOCAL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    # ── Environment ──────────────────────────────────────────────────────────
    app_env_override: str | None = Field(default=None, validation_alias="APP_ENV")
    log_level: str = "INFO"
    public_base_url: str = "http://localhost:3000"

    # ── Database / queue ─────────────────────────────────────────────────────
    database_url: str = "postgresql://agentfactory:agentfactory@127.0.0.1:5432/agentfactory"
    redis_url: str = "redis://127.0.0.1:6379/0"
    db_pool_size: int = 10

    # ── Local LLM ────────────────────────────────────────────────────────────
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1:8b"
    ollama_model_codespaces: str = "llama3.2:3b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_num_ctx: int = 8192

    # ── Providers ────────────────────────────────────────────────────────────
    llm_provider: Literal["ollama", "anthropic", "openai_compatible"] = "ollama"
    anthropic_api_key: SecretStr | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_api_version: str = "2023-06-01"
    anthropic_default_model: str | None = None
    # Any OpenAI-compatible Chat Completions endpoint (Groq, Gemini, Mistral, OpenRouter, vLLM...).
    openai_compat_base_url: str | None = None
    openai_compat_api_key: SecretStr | None = None
    # json_schema: send the schema as response_format; json_object: JSON mode plus schema in the prompt.
    openai_compat_structured_mode: Literal["json_schema", "json_object"] = "json_schema"
    research_model: str | None = None
    verifier_model: str | None = None
    agent_model: str | None = None
    llm_max_output_tokens: int = 4096
    llm_cost_input_per_mtok: float = 0.0
    llm_cost_output_per_mtok: float = 0.0

    embedding_provider: Literal["ollama", "voyage"] = "ollama"
    voyage_api_key: SecretStr | None = None
    voyage_base_url: str = "https://api.voyageai.com"
    voyage_model: str = "voyage-3.5"

    search_provider: Literal["searxng", "tavily"] = "searxng"
    searxng_url: str = "http://127.0.0.1:8080"
    tavily_api_key: SecretStr | None = None
    tavily_base_url: str = "https://api.tavily.com"

    extract_provider: Literal["builtin", "firecrawl"] = "builtin"
    firecrawl_api_key: SecretStr | None = None
    firecrawl_base_url: str = "https://api.firecrawl.dev"

    provider_timeout_s: float = 60.0
    llm_timeout_s: float = 300.0
    provider_max_attempts: int = 4
    circuit_failure_threshold: int = 5
    circuit_reset_after_s: float = 30.0
    provider_rate_per_minute: int = 120

    # ── Research behaviour ───────────────────────────────────────────────────
    research_user_agent: str = "AgentFactoryBot/0.1 (+https://github.com/agent-factory/agent-factory)"
    research_max_coverage_loops: int = 3
    research_max_domains: int = 6
    research_queries_per_domain: int = 2
    research_results_per_query: int = 3
    research_coverage_threshold: float = 0.7
    research_domain_rate_per_minute: int = 12
    research_fetch_timeout_s: float = 20.0
    research_max_bytes: int = 8_000_000
    research_max_source_chars: int = 12_000
    research_allow_private_hosts: bool = False
    research_concurrency: int = 4
    enable_youtube_transcripts: bool = True
    verify_max_revise_loops: int = 2
    verify_max_claims: int = 8
    runtime_max_act_steps: int = 5
    chunk_max_chars: int = 900
    synthesis_evidence_chars: int = 14_000

    # ── Skills (Agent Skills / SKILL.md export) ──────────────────────────────
    skills_max_per_agent: int = 6
    skills_auto_generate: bool = True
    skills_license: str = "Proprietary"
    skills_publisher: str = ""

    # ── Budgets ──────────────────────────────────────────────────────────────
    run_token_budget: int = 200_000
    run_cost_budget_usd: float = 2.0
    research_token_budget: int = 2_000_000
    research_cost_budget_usd: float = 10.0

    # ── Telegram ─────────────────────────────────────────────────────────────
    telegram_bot_token: SecretStr | None = None
    telegram_mode_override: TelegramMode | None = Field(default=None, validation_alias="TELEGRAM_MODE")
    telegram_webhook_url: str | None = None
    telegram_webhook_secret: SecretStr | None = None
    telegram_api_base_url: str = "https://api.telegram.org"
    telegram_link_code_ttl_s: int = 600

    # ── Web console auth / crypto ────────────────────────────────────────────
    session_secret: SecretStr = SecretStr("dev-only-session-secret-change-me")
    data_encryption_key: SecretStr = SecretStr("0" * 64)
    session_ttl_hours: int = 24 * 14
    login_attempts_per_15m: int = 10

    # ── Observability ────────────────────────────────────────────────────────
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "agent-factory"
    langsmith_tracing: bool = False
    langsmith_api_key: SecretStr | None = None

    # ── HTTP server ──────────────────────────────────────────────────────────
    api_host: str = "0.0.0.0"  # noqa: S104 - bound inside the container; compose publishes on 127.0.0.1
    api_port: int = 8000
    cors_origins: list[str] = Field(default_factory=list)

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        return value.upper()

    # ── Derived values ───────────────────────────────────────────────────────
    @property
    def app_env(self) -> AppEnv:
        return detect_app_env(self.app_env_override, os.environ)

    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnv.AWS

    @property
    def sqlalchemy_url(self) -> str:
        """SQLAlchemy needs an explicit async driver; compose and AWS hand us plain postgresql://."""
        url = self.database_url
        for prefix in ("postgresql+psycopg://", "postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @property
    def libpq_url(self) -> str:
        """psycopg / the LangGraph checkpointer take a plain libpq URL."""
        url = self.database_url
        for prefix in ("postgresql+psycopg://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql://" + url[len(prefix) :]
        return url

    @property
    def default_chat_model(self) -> str:
        if self.llm_provider == "anthropic":
            return self.anthropic_default_model or self.research_model or ""
        if self.llm_provider == "openai_compatible":
            return self.research_model or ""
        if self.app_env is AppEnv.CODESPACES:
            return self.ollama_model_codespaces
        return self.ollama_model

    @property
    def resolved_research_model(self) -> str:
        return self.research_model or self.default_chat_model

    @property
    def resolved_verifier_model(self) -> str:
        return self.verifier_model or self.resolved_research_model

    @property
    def resolved_agent_model(self) -> str:
        return self.agent_model or self.resolved_research_model

    @property
    def embedding_model(self) -> str:
        return self.voyage_model if self.embedding_provider == "voyage" else self.ollama_embed_model

    @property
    def telegram_mode(self) -> TelegramMode:
        if self.telegram_mode_override is not None:
            return self.telegram_mode_override
        return TelegramMode.WEBHOOK if self.app_env is AppEnv.AWS else TelegramMode.POLLING

    @property
    def telegram_enabled(self) -> bool:
        return self.telegram_bot_token is not None and bool(
            self.telegram_bot_token.get_secret_value().strip()
        )

    @property
    def cookie_secure(self) -> bool:
        return self.public_base_url.startswith("https://")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
