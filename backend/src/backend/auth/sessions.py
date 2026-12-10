import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import ceil
from secrets import token_urlsafe

from backend.auth.models import AuthSession
from backend.auth.repository import AuthSessionRepository
from backend.auth.schemas import SessionTokens, UserPublic

TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}")
DEFAULT_ACCESS_TOKEN_TTL_SECONDS = 900


def utc_now() -> datetime:
    return datetime.now(UTC)


def token_digest(token: str) -> str:
    return sha256(token.encode("ascii")).hexdigest()


def _lifetime_seconds(variable: str, default: int) -> int:
    value = int(os.environ.get(variable, default))
    if value <= 0:
        raise ValueError(f"{variable} must be a positive number of seconds")
    return value


@dataclass(frozen=True)
class TokenLifetimes:
    access: timedelta
    refresh: timedelta


def get_token_lifetimes() -> TokenLifetimes:
    return TokenLifetimes(
        access=timedelta(
            seconds=_lifetime_seconds("ACCESS_TOKEN_TTL_SECONDS", DEFAULT_ACCESS_TOKEN_TTL_SECONDS)
        ),
        refresh=timedelta(seconds=_lifetime_seconds("REFRESH_TOKEN_TTL_SECONDS", 604800)),
    )


def issue_session(
    sessions: AuthSessionRepository, user: UserPublic, lifetimes: TokenLifetimes
) -> SessionTokens:
    now = utc_now()
    access, refresh = token_urlsafe(32), token_urlsafe(32)
    access_lifetime = min(lifetimes.access, lifetimes.refresh)
    sessions.add(
        AuthSession(
            user_id=user.id,
            access_digest=token_digest(access),
            refresh_digest=token_digest(refresh),
            access_expires_at=now + access_lifetime,
            refresh_expires_at=now + lifetimes.refresh,
        )
    )
    return SessionTokens(
        user=user,
        access_token=access,
        refresh_token=refresh,
        expires_in=int(access_lifetime.total_seconds()),
    )


async def rotate_session(
    sessions: AuthSessionRepository, digest: str, lifetimes: TokenLifetimes
) -> SessionTokens | None:
    now = utc_now()
    access, refresh = token_urlsafe(32), token_urlsafe(32)
    expires_at = now + lifetimes.access
    updated = await sessions.rotate(
        digest, token_digest(access), token_digest(refresh), expires_at, now
    )
    if updated is None:
        return None
    user, session_expires_at = updated
    if session_expires_at.tzinfo is None:
        # SQLite stores timezone-aware columns as naive UTC values.
        session_expires_at = session_expires_at.replace(tzinfo=UTC)
    return SessionTokens(
        user=UserPublic.from_entity(user),
        access_token=access,
        refresh_token=refresh,
        expires_in=ceil((min(expires_at, session_expires_at) - now).total_seconds()),
    )
