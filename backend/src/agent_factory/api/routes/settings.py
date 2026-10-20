"""Settings: environment status, provider keys (write-only), Telegram linking."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import delete, func, select, text

from agent_factory.api.deps import ContainerDep, UserDep, actor_for, parse_uuid
from agent_factory.api.schemas import (
    CredentialIn,
    CredentialOut,
    LinkCodeOut,
    ServiceStatus,
    SettingsOut,
    TelegramLinkOut,
    TelegramStatus,
)
from agent_factory.audit import record_audit
from agent_factory.db.models import ProviderCredential, TelegramLink, TelegramLinkCode
from agent_factory.db.session import transaction
from agent_factory.errors import ProviderError
from agent_factory.providers.registry import CREDENTIAL_NAMES, breaker_states
from agent_factory.security import new_link_code, token_digest

router = APIRouter(prefix="/api/settings", tags=["settings"])

_PROBE_TIMEOUT_S = 4.0


async def _probe(name: str, url: str, *, expect_json: bool = False) -> ServiceStatus:
    try:
        async with httpx.AsyncClient(timeout=_PROBE_TIMEOUT_S) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        return ServiceStatus(name=name, status="down", detail=type(exc).__name__)
    if response.is_success:
        if expect_json and "json" not in response.headers.get("content-type", ""):
            return ServiceStatus(name=name, status="degraded", detail="responded without JSON")
        return ServiceStatus(name=name, status="ok", detail=f"HTTP {response.status_code}")
    return ServiceStatus(name=name, status="degraded", detail=f"HTTP {response.status_code}")


async def service_statuses(container: ContainerDep) -> list[ServiceStatus]:
    settings = container.infra.settings
    checks: list[ServiceStatus] = []
    try:
        async with container.infra.sessions() as session:
            await session.execute(text("SELECT 1"))
        checks.append(ServiceStatus(name="postgres", status="ok", detail="connected"))
    except OSError as exc:
        checks.append(ServiceStatus(name="postgres", status="down", detail=type(exc).__name__))
    try:
        await container.infra.redis.ping()
        checks.append(ServiceStatus(name="redis", status="ok", detail="connected"))
    except OSError as exc:
        checks.append(ServiceStatus(name="redis", status="down", detail=type(exc).__name__))

    probes = []
    credentials = await container.infra.credentials()
    if settings.llm_provider == "ollama" or settings.embedding_provider == "ollama":
        probes.append(_probe("ollama", f"{settings.ollama_base_url.rstrip('/')}/api/tags"))
    if settings.llm_provider == "anthropic":
        has_key = bool(credentials.get("anthropic_api_key") or settings.anthropic_api_key)
        checks.append(
            ServiceStatus(
                name="anthropic",
                status="ok" if has_key else "not_configured",
                detail="API key set" if has_key else "ANTHROPIC_API_KEY missing",
            )
        )
    if settings.llm_provider == "openai_compatible":
        has_key = bool(credentials.get("openai_compat_api_key") or settings.openai_compat_api_key)
        configured = has_key and bool(settings.openai_compat_base_url)
        checks.append(
            ServiceStatus(
                name="openai_compatible",
                status="ok" if configured else "not_configured",
                detail=settings.openai_compat_base_url or "OPENAI_COMPAT_BASE_URL missing",
            )
        )
    if settings.search_provider == "searxng":
        probes.append(
            _probe(
                "searxng",
                f"{settings.searxng_url.rstrip('/')}/search?q=agent+factory&format=json",
                expect_json=True,
            )
        )
    else:
        has_key = bool(credentials.get("tavily_api_key") or settings.tavily_api_key)
        checks.append(
            ServiceStatus(name="tavily", status="ok" if has_key else "not_configured", detail="search API")
        )
    checks.extend(await asyncio.gather(*probes))
    if container.telegram is None:
        checks.append(
            ServiceStatus(name="telegram", status="not_configured", detail="TELEGRAM_BOT_TOKEN not set")
        )
    else:
        detail = f"@{container.bot_username}" if container.bot_username else "token set"
        checks.append(
            ServiceStatus(name="telegram", status="ok", detail=f"{detail} · {settings.telegram_mode.value}")
        )
    return checks


@router.get("", response_model=SettingsOut, operation_id="getSettings")
async def get_settings_view(container: ContainerDep, _: UserDep) -> SettingsOut:
    settings = container.infra.settings
    if settings.app_env_override:
        source = "explicit"
    elif os.environ.get("CODESPACES", "").lower() == "true":
        source = "codespaces"
    else:
        source = "default"
    async with container.infra.sessions() as session:
        linked = await session.scalar(select(func.count()).select_from(TelegramLink))
    return SettingsOut(
        app_env=settings.app_env.value,
        app_env_source=source,
        llm_provider=settings.llm_provider,
        research_model=settings.resolved_research_model,
        verifier_model=settings.resolved_verifier_model,
        agent_model=settings.resolved_agent_model,
        embedding_provider=settings.embedding_provider,
        embedding_model=settings.embedding_model,
        search_provider=settings.search_provider,
        extract_provider=settings.extract_provider,
        youtube_transcripts=settings.enable_youtube_transcripts,
        budgets={
            "run_token_budget": settings.run_token_budget,
            "run_cost_budget_usd": settings.run_cost_budget_usd,
            "research_token_budget": settings.research_token_budget,
            "research_cost_budget_usd": settings.research_cost_budget_usd,
        },
        research_limits={
            "max_coverage_loops": settings.research_max_coverage_loops,
            "max_domains": settings.research_max_domains,
            "queries_per_domain": settings.research_queries_per_domain,
            "results_per_query": settings.research_results_per_query,
            "coverage_threshold": settings.research_coverage_threshold,
            "verify_max_revise_loops": settings.verify_max_revise_loops,
        },
        telegram=TelegramStatus(
            enabled=container.telegram is not None,
            mode=settings.telegram_mode.value,
            bot_username=container.bot_username,
            webhook_url=settings.telegram_webhook_url,
            linked_chats=int(linked or 0),
        ),
        services=await service_statuses(container),
        circuit_breakers=breaker_states(),
    )


@router.get("/credentials", response_model=list[CredentialOut], operation_id="listCredentials")
async def list_credentials(container: ContainerDep, _: UserDep) -> list[CredentialOut]:
    settings = container.infra.settings
    async with container.infra.sessions() as session:
        rows = {r.name: r for r in await session.scalars(select(ProviderCredential))}
    result = []
    for name in CREDENTIAL_NAMES:
        row = rows.get(name)
        env_value = getattr(settings, name, None)
        env_set = env_value is not None and bool(env_value.get_secret_value().strip())
        if row is not None:
            result.append(
                CredentialOut(
                    name=name, configured=True, source="database", last4=row.last4, updated_at=row.updated_at
                )
            )
        else:
            result.append(
                CredentialOut(
                    name=name,
                    configured=env_set,
                    source="environment" if env_set else None,
                    last4=None,
                    updated_at=None,
                )
            )
    return result


@router.put("/credentials/{name}", response_model=CredentialOut, operation_id="setCredential")
async def set_credential(
    name: str, body: CredentialIn, container: ContainerDep, user: UserDep
) -> CredentialOut:
    if name not in CREDENTIAL_NAMES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown credential")
    value = body.value.strip()
    async with transaction(container.infra.sessions) as session:
        row = await session.get(ProviderCredential, name)
        ciphertext = container.infra.cipher.encrypt(value)
        if row is None:
            row = ProviderCredential(
                name=name, ciphertext=ciphertext, last4=value[-4:], updated_by=actor_for(user)
            )
            session.add(row)
        else:
            row.ciphertext = ciphertext
            row.last4 = value[-4:]
            row.updated_by = actor_for(user)
            row.updated_at = datetime.now(UTC)
        record_audit(session, actor=actor_for(user), action="credential.set", target=name)
        await session.flush()
        out = CredentialOut(
            name=name, configured=True, source="database", last4=row.last4, updated_at=row.updated_at
        )
    container.invalidate_providers()
    return out


@router.delete("/credentials/{name}", status_code=204, operation_id="deleteCredential")
async def delete_credential(name: str, container: ContainerDep, user: UserDep) -> Response:
    if name not in CREDENTIAL_NAMES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown credential")
    async with transaction(container.infra.sessions) as session:
        await session.execute(delete(ProviderCredential).where(ProviderCredential.name == name))
        record_audit(session, actor=actor_for(user), action="credential.deleted", target=name)
    container.invalidate_providers()
    return Response(status_code=204)


@router.post(
    "/telegram/link-code", response_model=LinkCodeOut, status_code=201, operation_id="createLinkCode"
)
async def create_link_code(container: ContainerDep, user: UserDep) -> LinkCodeOut:
    if container.telegram is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Telegram is not configured (set TELEGRAM_BOT_TOKEN)")
    settings = container.infra.settings
    code = new_link_code()
    expires = datetime.now(UTC) + timedelta(seconds=settings.telegram_link_code_ttl_s)
    async with transaction(container.infra.sessions) as session:
        session.add(
            TelegramLinkCode(
                code_digest=token_digest(settings.session_secret.get_secret_value(), code),
                user_id=user.id,
                expires_at=expires,
            )
        )
        record_audit(session, actor=actor_for(user), action="telegram.link_code_created")
    username = container.bot_username
    return LinkCodeOut(
        code=code,
        expires_at=expires,
        bot_username=username,
        deep_link=f"https://t.me/{username}" if username else None,
    )


@router.get("/telegram/links", response_model=list[TelegramLinkOut], operation_id="listTelegramLinks")
async def list_links(container: ContainerDep, user: UserDep) -> list[TelegramLinkOut]:
    async with container.infra.sessions() as session:
        rows = await session.scalars(select(TelegramLink).where(TelegramLink.user_id == user.id))
        return [TelegramLinkOut.model_validate(r) for r in rows]


@router.delete("/telegram/links/{link_id}", status_code=204, operation_id="deleteTelegramLink")
async def delete_link(link_id: str, container: ContainerDep, user: UserDep) -> Response:
    link_uuid = parse_uuid(link_id, "link")
    async with transaction(container.infra.sessions) as session:
        result = await session.execute(
            delete(TelegramLink).where(TelegramLink.id == link_uuid, TelegramLink.user_id == user.id)
        )
        if not result.rowcount:  # type: ignore[attr-defined]
            raise HTTPException(status.HTTP_404_NOT_FOUND, "link not found")
        record_audit(session, actor=actor_for(user), action="telegram.unlinked", target=link_id)
    return Response(status_code=204)


async def resolve_bot_username(container: ContainerDep) -> None:
    if container.telegram is None:
        return
    try:
        me = await container.telegram.get_me()
    except ProviderError as exc:
        container.bot_username = None
        raise exc
    container.bot_username = str(me.get("username") or "") or None
