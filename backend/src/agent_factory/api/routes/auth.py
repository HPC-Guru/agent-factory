"""Single-owner session auth (multi-user-ready schema)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update

from agent_factory.api.deps import (
    SESSION_COOKIE,
    ContainerDep,
    UserDep,
    current_user_optional,
)
from agent_factory.api.schemas import AuthState, LoginIn, SetupIn, UserOut
from agent_factory.audit import record_audit
from agent_factory.db.models import User, UserSession
from agent_factory.db.session import transaction
from agent_factory.security import hash_password, new_token, token_digest, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str, *, secure: bool, ttl_hours: int) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=ttl_hours * 3600,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )


async def _start_session(container: ContainerDep, user: User, request: Request, response: Response) -> None:
    settings = container.infra.settings
    token = new_token()
    async with transaction(container.infra.sessions) as session:
        session.add(
            UserSession(
                user_id=user.id,
                token_digest=token_digest(settings.session_secret.get_secret_value(), token),
                expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours),
                user_agent=(request.headers.get("user-agent") or "")[:400],
            )
        )
    _set_session_cookie(response, token, secure=settings.cookie_secure, ttl_hours=settings.session_ttl_hours)


@router.get("/state", response_model=AuthState, operation_id="getAuthState")
async def auth_state(
    container: ContainerDep, user: Annotated[User | None, Depends(current_user_optional)]
) -> AuthState:
    async with container.infra.sessions() as session:
        users = await session.scalar(select(func.count()).select_from(User))
    return AuthState(needs_setup=not users, user=UserOut.model_validate(user) if user is not None else None)


@router.post("/setup", response_model=UserOut, status_code=201, operation_id="setupOwner")
async def setup(body: SetupIn, request: Request, response: Response, container: ContainerDep) -> UserOut:
    async with transaction(container.infra.sessions) as session:
        # Serialise concurrent setup attempts; only the very first owner can be created this way.
        await session.execute(select(func.pg_advisory_xact_lock(42_000_001)))
        if await session.scalar(select(func.count()).select_from(User)):
            raise HTTPException(status.HTTP_409_CONFLICT, "Setup is already complete")
        user = User(
            email=body.email.lower(),
            display_name=body.display_name.strip(),
            password_hash=hash_password(body.password),
            is_owner=True,
        )
        session.add(user)
        await session.flush()
        record_audit(session, actor=f"user:{user.email}", action="auth.owner_created")
    await _start_session(container, user, request, response)
    return UserOut.model_validate(user)


@router.post("/login", response_model=UserOut, operation_id="login")
async def login(body: LoginIn, request: Request, response: Response, container: ContainerDep) -> UserOut:
    settings = container.infra.settings
    client = request.client.host if request.client else "unknown"
    key = f"login:{client}:{body.email.lower()}"
    attempts = await container.infra.redis.incr(key)
    if attempts == 1:
        await container.infra.redis.expire(key, 15 * 60)
    if attempts > settings.login_attempts_per_15m:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.")
    async with container.infra.sessions() as session:
        user = await session.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(user.password_hash, body.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect")
    await container.infra.redis.delete(key)
    await _start_session(container, user, request, response)
    return UserOut.model_validate(user)


@router.post("/logout", status_code=204, operation_id="logout")
async def logout(request: Request, response: Response, container: ContainerDep) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        digest = token_digest(container.infra.settings.session_secret.get_secret_value(), token)
        async with transaction(container.infra.sessions) as session:
            await session.execute(
                update(UserSession)
                .where(UserSession.token_digest == digest)
                .values(revoked_at=datetime.now(UTC))
            )
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut, operation_id="getMe")
async def me(user: UserDep) -> UserOut:
    return UserOut.model_validate(user)
