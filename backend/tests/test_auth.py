import httpx
import pytest
from fastapi.testclient import TestClient

from backend.auth.dependencies import get_user_repository
from backend.auth.models import User
from backend.auth.repository import SqlAlchemyUserRepository
from backend.core.db import create_session_factory
from backend.core.status_codes import AuthStatus, HealthStatus, SystemStatus
from backend.main import app

from .test_auth_service import FakeUserRepository

ACCOUNT = {"username": "Lan", "email": "lan@example.com", "password": "học:tốt123"}
LOGIN = (ACCOUNT["email"], ACCOUNT["password"])


def success(status, data):
    return {"code": status.code, "message": status.message, "data": data}


def failure(status):
    return {"code": status.code, "message": status.message, "errors": []}


@pytest.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
def users(monkeypatch):
    repo = FakeUserRepository()
    monkeypatch.setitem(app.dependency_overrides, get_user_repository, lambda: repo)
    return repo


async def test_register_and_permissions(client, users):
    response = await client.post("/auth/register", json=ACCOUNT)
    assert response.status_code == 201
    public = {"id": 1, "username": ACCOUNT["username"], "email": ACCOUNT["email"], "role": "user"}
    assert response.json() == success(AuthStatus.REGISTERED, public)
    stored = await users.find_by_email(ACCOUNT["email"])
    assert stored.role == "user"
    assert stored.password_hash.startswith("$argon2id$")
    for path in ("/auth/me", "/auth/user"):
        assert (await client.get(path, auth=LOGIN)).json() == success(
            AuthStatus.AUTHENTICATED, public
        )
    denied = await client.get("/auth/admin", auth=LOGIN)
    assert denied.status_code == 403
    assert denied.json() == failure(AuthStatus.INSUFFICIENT_PERMISSIONS)
    stored.role = "admin"
    for path in ("/auth/admin", "/auth/user", "/auth/me"):
        assert (await client.get(path, auth=LOGIN)).json() == success(
            AuthStatus.AUTHENTICATED, dict(public, role="admin")
        )
    stored.role = "user"
    assert (await client.get("/auth/admin", auth=LOGIN)).status_code == 403


async def test_uniform_auth_failures(client, users):
    await client.post("/auth/register", json=ACCOUNT)
    for options in (
        {},
        {"auth": (LOGIN[0], "wrong")},
        {"auth": ("unknown@example.com", LOGIN[1])},
        {"headers": {"Authorization": "Basic ***"}},
        {"headers": {"Authorization": "Bearer x"}},
    ):
        response = await client.get("/auth/me", **options)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Basic"
        assert response.json() == failure(AuthStatus.INVALID_CREDENTIALS)


async def test_registration_input_and_conflicts(client, users):
    for update in ({"role": "admin"}, {"password": "x7Yq"}, {"email": "invalid"}):
        response = await client.post("/auth/register", json=ACCOUNT | update)
        assert response.status_code == 422
        assert (ACCOUNT | update)["password"] not in response.text
    assert not users.records
    await client.post("/auth/register", json=ACCOUNT)
    for update in ({"email": "other@example.com"}, {"username": "Other"}):
        conflict = await client.post("/auth/register", json=ACCOUNT | update)
        assert conflict.status_code == 409
        assert conflict.json() == failure(AuthStatus.ACCOUNT_CONFLICT)
    assert len(users.records) == 1


def test_without_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == success(HealthStatus.OK, {"status": "ok"})
        response = client.get("/auth/me", auth=LOGIN)
        assert response.status_code == 503
        assert response.json() == failure(SystemStatus.DATABASE_UNAVAILABLE)


async def test_postgres_auth(client, postgres_engine, monkeypatch):
    factory = create_session_factory(postgres_engine)
    monkeypatch.setattr(app.state, "session_factory", factory, raising=False)
    assert (await client.post("/auth/register", json=ACCOUNT)).status_code == 201
    async with factory() as session:
        stored = await SqlAlchemyUserRepository(session).find_by_email(LOGIN[0])
    assert stored.role == "user"
    assert stored.password_hash.startswith("$argon2id$")
    assert (await client.get("/auth/me", auth=LOGIN)).json()["data"]["role"] == "user"
    assert (await client.post("/auth/register", json=ACCOUNT)).status_code == 409


async def test_email_domain_round_trip(client, users):
    await check_email_domain_round_trip(client, users)


async def test_postgres_email_domain_round_trip(client, postgres_engine, monkeypatch):
    factory = create_session_factory(postgres_engine)
    monkeypatch.setattr(app.state, "session_factory", factory, raising=False)
    async with factory.begin() as session:
        await check_email_domain_round_trip(client, SqlAlchemyUserRepository(session), session)


async def check_email_domain_round_trip(client, auth_store, session=None):
    email = "Mixed@EXAMPLE.COM"
    canonical = "Mixed@example.com"
    registered = await client.post("/auth/register", json=ACCOUNT | {"email": email})
    assert registered.status_code == 201
    assert registered.json()["data"]["email"] == canonical
    for spelling in (email, canonical):
        signed_in = await client.get("/auth/me", auth=(spelling, LOGIN[1]))
        assert signed_in.status_code == 200
        assert signed_in.json() == success(AuthStatus.AUTHENTICATED, registered.json()["data"])

    stored = await auth_store.find_by_email(canonical)
    legacy = await auth_store.save(
        User(
            username="legacy",
            email="legacy@EXAMPLE.COM",
            password_hash=stored.password_hash,
            role="user",
        )
    )
    if session is not None:
        await session.commit()
    signed_in = await client.get("/auth/me", auth=("legacy@EXAMPLE.COM", LOGIN[1]))
    assert signed_in.status_code == 200
    assert signed_in.json()["data"]["id"] == legacy.id

    # When both domain-case variants exist, exact stored email takes precedence.
    other_password = "other-password-456"
    lower = await client.post(
        "/auth/register",
        json={
            "username": "legacy_lower",
            "email": "legacy@example.com",
            "password": other_password,
        },
    )
    assert lower.status_code == 201
    legacy_again = await client.get("/auth/me", auth=("legacy@EXAMPLE.COM", LOGIN[1]))
    assert legacy_again.status_code == 200
    assert legacy_again.json()["data"]["id"] == legacy.id
    lower_again = await client.get("/auth/me", auth=("legacy@example.com", other_password))
    assert lower_again.status_code == 200
    assert lower_again.json()["data"]["id"] == lower.json()["data"]["id"]
    assert (
        await client.get("/auth/me", auth=("legacy@EXAMPLE.COM", other_password))
    ).status_code == 401
    assert (await client.get("/auth/me", auth=("legacy@example.com", LOGIN[1]))).status_code == 401
