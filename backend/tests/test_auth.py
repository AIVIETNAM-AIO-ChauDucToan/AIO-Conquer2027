import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from backend.auth.dependencies import get_user_repository
from backend.auth.models import AuthSession, User
from backend.auth.rate_limit import LoginRateLimitConfig, LoginRateLimiter
from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.sessions import get_token_lifetimes, token_digest
from backend.core.db import create_session_factory
from backend.core.status_codes import AuthStatus, HealthStatus, SystemStatus
from backend.main import app

from .test_auth_service import FakeUserRepository

ACCOUNT = {"username": "Lan", "email": "lan@example.com", "password": "học:tốt123"}
LOGIN = (ACCOUNT["email"], ACCOUNT["password"])


def test_default_access_token_lifetime_is_fifteen_minutes(monkeypatch):
    monkeypatch.delenv("ACCESS_TOKEN_TTL_SECONDS", raising=False)
    assert get_token_lifetimes().access.total_seconds() == 900


def success(status, data):
    return {"code": status.code, "message": status.message, "data": data}


def failure(status):
    return {"code": status.code, "message": status.message, "errors": []}


async def login(client, email, password):
    return await client.post("/auth/login", json={"email": email, "password": password})


def bearer_headers(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def refresh_body(tokens):
    return {"refresh_token": tokens["refresh_token"]}


@pytest.fixture
def users(monkeypatch):
    repo = FakeUserRepository()
    monkeypatch.setitem(app.dependency_overrides, get_user_repository, lambda: repo)
    return repo


async def test_register_and_permissions(client, api_database):
    response = await client.post("/auth/register", json=ACCOUNT)
    assert response.status_code == 201
    public = {
        "id": response.json()["data"]["id"],
        "username": ACCOUNT["username"],
        "email": ACCOUNT["email"],
        "role": "user",
    }
    assert response.json() == success(AuthStatus.REGISTERED, public)

    signed_in = await login(client, *LOGIN)
    assert signed_in.status_code == 200
    assert signed_in.headers["Cache-Control"] == "no-store"
    tokens = signed_in.json()["data"]
    assert tokens["user"] == public
    assert tokens["token_type"] == "bearer"
    async with api_database() as session:
        stored = await SqlAlchemyUserRepository(session).find_by_email(ACCOUNT["email"])
        assert stored.role == "user"
        assert stored.password_hash.startswith("$argon2id$")
        auth_session = await session.scalar(select(AuthSession))
        assert auth_session.access_digest == token_digest(tokens["access_token"])
        assert auth_session.refresh_digest == token_digest(tokens["refresh_token"])
    assert (await client.post("/auth/register", json=ACCOUNT)).status_code == 409

    auth = bearer_headers(tokens)
    for path in ("/auth/me", "/auth/user"):
        assert (await client.get(path, headers=auth)).json() == success(
            AuthStatus.AUTHENTICATED, public
        )
    denied = await client.get("/auth/admin", headers=auth)
    assert denied.status_code == 403
    assert denied.json() == failure(AuthStatus.INSUFFICIENT_PERMISSIONS)
    async with api_database.begin() as session:
        await session.execute(update(User).where(User.id == public["id"]).values(role="admin"))
    for path in ("/auth/admin", "/auth/user", "/auth/me"):
        assert (await client.get(path, headers=auth)).json() == success(
            AuthStatus.AUTHENTICATED, dict(public, role="admin")
        )
    async with api_database.begin() as session:
        assert await SqlAlchemyUserRepository(session).delete_by_id(public["id"])
    assert (await client.get("/auth/me", headers=auth)).status_code == 401


async def test_uniform_auth_failures(client, api_database):
    await client.post("/auth/register", json=ACCOUNT)
    for email, password in ((LOGIN[0], "wrong"), ("unknown@example.com", LOGIN[1])):
        response = await login(client, email, password)
        assert response.status_code == 401
        assert response.json() == failure(AuthStatus.INVALID_CREDENTIALS)
    tokens = (await login(client, *LOGIN)).json()["data"]
    for options in (
        {},
        {"auth": LOGIN},
        {"headers": {"Authorization": "Bearer x"}},
        {"headers": {"Authorization": "Bearer " + "a" * 43}},
        {"headers": {"Authorization": "Bearer " + tokens["refresh_token"]}},
    ):
        response = await client.get("/auth/me", **options)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json() == failure(AuthStatus.INVALID_TOKEN)
    for token in ("", "a" * 43, tokens["access_token"]):
        response = await client.post("/auth/refresh", json={"refresh_token": token})
        assert response.status_code == 401
        assert response.json() == failure(AuthStatus.INVALID_TOKEN)


async def test_login_rate_limit_blocks_repeated_failures(client, api_database):
    await client.post("/auth/register", json=ACCOUNT)
    for _ in range(5):
        response = await login(client, LOGIN[0], "wrong")
        assert response.status_code == 401

    limited = await login(client, LOGIN[0], "wrong")
    assert limited.status_code == 429
    assert limited.headers["Retry-After"]
    assert limited.json() == failure(AuthStatus.RATE_LIMITED)
    # The lock applies even to the correct password.
    assert (await login(client, *LOGIN)).status_code == 429


def test_login_limit_is_per_account():
    limiter = LoginRateLimiter(LoginRateLimitConfig(max_failures=5, window_seconds=900))
    for _ in range(5):
        assert limiter.record_failure("Lan@Example.com ", now=0) is None
    assert limiter.retry_after("lan@example.com", now=100) == 800
    # Another account is unaffected, even though every login shares one client address.
    assert limiter.retry_after("other@example.com", now=100) is None
    assert limiter.retry_after("lan@example.com", now=900) is None


async def test_successful_login_resets_account_failures(client, api_database):
    await client.post("/auth/register", json=ACCOUNT)
    for _ in range(4):
        assert (await login(client, LOGIN[0], "wrong")).status_code == 401
    assert (await login(client, *LOGIN)).status_code == 200
    for _ in range(5):
        assert (await login(client, LOGIN[0], "wrong")).status_code == 401
    assert (await login(client, LOGIN[0], "wrong")).status_code == 429


async def test_locked_account_does_not_block_other_accounts(client, api_database):
    await client.post("/auth/register", json=ACCOUNT)
    for _ in range(6):
        await login(client, "someone@example.com", "wrong")
    assert (await login(client, "someone@example.com", "wrong")).status_code == 429
    assert (await login(client, *LOGIN)).status_code == 200


async def test_registration_input_and_conflicts(client, users):
    for change in ({"role": "admin"}, {"password": "x7Yq"}, {"email": "invalid"}):
        response = await client.post("/auth/register", json=ACCOUNT | change)
        assert response.status_code == 422
        assert (ACCOUNT | change)["password"] not in response.text
    assert not users.records
    await client.post("/auth/register", json=ACCOUNT)
    for change in ({"email": "other@example.com"}, {"username": "Other"}):
        conflict = await client.post("/auth/register", json=ACCOUNT | change)
        assert conflict.status_code == 409
        assert conflict.json() == failure(AuthStatus.ACCOUNT_CONFLICT)
    assert len(users.records) == 1


def test_without_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == success(HealthStatus.OK, {"status": "ok"})
        assert client.get("/auth/me").status_code == 401
        response = client.get("/auth/me", headers={"Authorization": "Bearer " + "a" * 43})
        assert response.status_code == 503
        assert response.json() == failure(SystemStatus.DATABASE_UNAVAILABLE)


async def test_refresh_and_logout_are_limited_to_one_session(client, api_database, monkeypatch):
    monkeypatch.setenv("ACCESS_TOKEN_TTL_SECONDS", "10")
    monkeypatch.setenv("REFRESH_TOKEN_TTL_SECONDS", "90")
    await client.post("/auth/register", json=ACCOUNT)
    first = (await login(client, *LOGIN)).json()["data"]
    second = (await login(client, *LOGIN)).json()["data"]
    assert first["expires_in"] == 10
    assert first["access_token"] != second["access_token"]
    assert first["refresh_token"] != second["refresh_token"]
    past = datetime.now(UTC) - timedelta(seconds=1)
    async with api_database.begin() as session:
        await session.execute(
            update(AuthSession)
            .where(AuthSession.access_digest == token_digest(first["access_token"]))
            .values(access_expires_at=past)
        )

    assert (await client.get("/auth/me", headers=bearer_headers(first))).status_code == 401
    response = await client.post("/auth/refresh", json=refresh_body(first))
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    renewed = response.json()["data"]
    assert renewed["user"] == first["user"]
    assert renewed["expires_in"] == 10
    assert (await client.get("/auth/me", headers=bearer_headers(renewed))).status_code == 200
    assert (await client.post("/auth/refresh", json=refresh_body(first))).status_code == 401

    logout = await client.post("/auth/logout", json=refresh_body(renewed))
    assert logout.status_code == 204
    assert logout.content == b""
    assert (await client.post("/auth/refresh", json=refresh_body(renewed))).status_code == 401
    assert (await client.get("/auth/me", headers=bearer_headers(renewed))).status_code == 401
    assert (await client.get("/auth/me", headers=bearer_headers(second))).status_code == 200

    async with api_database.begin() as session:
        await session.execute(update(AuthSession).values(refresh_expires_at=past))
    assert (await client.post("/auth/refresh", json=refresh_body(second))).status_code == 401
    assert (await client.post("/auth/logout", json=refresh_body(second))).status_code == 401
    assert (await client.get("/auth/me", headers=bearer_headers(second))).status_code == 401


async def test_concurrent_refresh_has_one_winner(client, postgres_engine, monkeypatch):
    factory = create_session_factory(postgres_engine)
    monkeypatch.setattr(app.state, "session_factory", factory, raising=False)
    await client.post("/auth/register", json=ACCOUNT)
    tokens = (await login(client, *LOGIN)).json()["data"]
    responses = await asyncio.gather(
        client.post("/auth/refresh", json=refresh_body(tokens)),
        client.post("/auth/refresh", json=refresh_body(tokens)),
    )
    assert sorted(response.status_code for response in responses) == [200, 401]
    winner = next(response.json()["data"] for response in responses if response.status_code == 200)
    assert (await client.get("/auth/me", headers=bearer_headers(winner))).status_code == 200
    assert (await client.get("/auth/me", headers=bearer_headers(tokens))).status_code == 401


async def test_email_domain_round_trip(client, api_database):
    mixed, canonical = "Mixed@EXAMPLE.COM", "Mixed@example.com"
    registered = await client.post("/auth/register", json=ACCOUNT | {"email": mixed})
    assert registered.status_code == 201
    public = registered.json()["data"]
    assert public["email"] == canonical
    for email in (mixed, canonical):
        response = await login(client, email, LOGIN[1])
        assert response.status_code == 200
        assert response.json()["data"]["user"] == public

    async with api_database.begin() as session:
        users = SqlAlchemyUserRepository(session)
        stored = await users.find_by_email(canonical)
        legacy = await users.save(
            User(
                username="legacy",
                email="legacy@EXAMPLE.COM",
                password_hash=stored.password_hash,
                role="user",
            )
        )

    lower_account = {
        "username": "legacy_lower",
        "email": "legacy@example.com",
        "password": "other-password-456",
    }
    lower = await client.post("/auth/register", json=lower_account)
    assert lower.status_code == 201
    legacy_login = await login(client, legacy.email, LOGIN[1])
    assert legacy_login.json()["data"]["user"]["id"] == legacy.id
    lower_login = await login(client, lower_account["email"], lower_account["password"])
    assert lower_login.json()["data"]["user"] == lower.json()["data"]
    assert (await login(client, legacy.email, lower_account["password"])).status_code == 401
    assert (await login(client, lower_account["email"], LOGIN[1])).status_code == 401
