import os
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from backend.auth.rate_limit import login_rate_limiter
from backend.auth.repository import SqlAlchemyUserRepository
from backend.core.db import create_engine_from_url, create_session_factory
from backend.main import app
from backend.reviews.repository import SqlAlchemyKeywordRepository, SqlAlchemyReviewRepository

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(autouse=True)
def clear_login_rate_limiter():
    login_rate_limiter.clear()
    yield
    login_rate_limiter.clear()


RESET_SQL = (
    "DROP TABLE IF EXISTS alembic_version, auth_sessions, review_import_receipts, "
    "review_keywords, review_analysis, model_runs, reviews, users CASCADE",
    "DROP TYPE IF EXISTS user_role, topic_label, sentiment_label CASCADE",
)


CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


def set_seed_passwords(monkeypatch, *roles):
    passwords = {role: token_urlsafe(24) for role in roles}
    for role, password in passwords.items():
        monkeypatch.setenv(f"DEFAULT_{role.upper()}_PASSWORD", password)
    return passwords


async def migrate(engine, action, revision):
    def apply(connection):
        config = Config(CONFIG)
        config.attributes["connection"] = connection
        action(config, revision)

    async with engine.begin() as connection:
        await connection.run_sync(apply)


def _where(url: str) -> tuple[str, int, str]:
    parts = urlsplit(url)
    return (parts.hostname or "localhost", parts.port or 5432, parts.path.lstrip("/"))


def unsafe_reason(test_url: str, app_url: str | None) -> str | None:
    name = _where(test_url)[2]
    if not name.endswith("_test"):
        return f"TEST_DATABASE_URL points at '{name or '(no name)'}'; its name must end in _test"
    if app_url and _where(test_url) == _where(app_url):
        return "TEST_DATABASE_URL is the same database as DATABASE_URL"
    return None


@asynccontextmanager
async def database_engine(kind, *, initialize=True, sqlite_url="sqlite+aiosqlite:///:memory:"):
    if kind == "postgres":
        if not TEST_DATABASE_URL:
            pytest.skip("set TEST_DATABASE_URL to run PostgreSQL tests")
        reason = unsafe_reason(TEST_DATABASE_URL, os.environ.get("DATABASE_URL"))
        if reason:
            pytest.exit(f"Refusing to wipe the database: {reason}.", returncode=1)
        url = TEST_DATABASE_URL
    else:
        url = sqlite_url
    engine = create_engine_from_url(url)
    try:
        if kind == "postgres":
            async with engine.begin() as conn:
                for statement in RESET_SQL:
                    await conn.execute(text(statement))
        if initialize:
            with pytest.MonkeyPatch.context() as monkeypatch:
                set_seed_passwords(monkeypatch, "admin", "user")
                await migrate(engine, command.upgrade, "head")
            async with engine.begin() as conn:
                await conn.execute(text("DELETE FROM users"))
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture(params=["sqlite", "postgres"])
async def engine(request):
    async with database_engine(request.param) as engine:
        yield engine


@pytest.fixture
async def postgres_engine():
    async with database_engine("postgres") as engine:
        yield engine


@pytest.fixture
async def client():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


@pytest.fixture
def api_database(engine, monkeypatch):
    factory = create_session_factory(engine)
    monkeypatch.setattr(app.state, "session_factory", factory, raising=False)
    return factory


@pytest.fixture
async def session(engine):
    async with create_session_factory(engine)() as session:
        yield session


@pytest.fixture
def users_repo(session):
    return SqlAlchemyUserRepository(session)


@pytest.fixture
def reviews(session):
    return SqlAlchemyReviewRepository(session)


@pytest.fixture
def terms(session):
    return SqlAlchemyKeywordRepository(session)
