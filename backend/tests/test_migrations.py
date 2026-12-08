import httpx
import pytest
import sqlalchemy as sa
from alembic import command

from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.service import authenticate_user, register_user
from backend.core.db import create_session_factory
from backend.main import app
from backend.reviews.models import Review

from .conftest import database_engine, migrate
from .test_auth import bearer_headers, login


async def table_names(engine):
    async with engine.connect() as connection:
        return await connection.run_sync(lambda conn: set(sa.inspect(conn).get_table_names()))


@pytest.fixture(params=["sqlite", "postgres"])
async def migration_engine(request, tmp_path, monkeypatch):
    for name in ("USERNAME", "EMAIL", "PASSWORD"):
        for role in ("ADMIN", "USER"):
            monkeypatch.delenv(f"DEFAULT_{role}_{name}", raising=False)
    url = f"sqlite+aiosqlite:///{tmp_path / 'migration.db'}"
    async with database_engine(request.param, initialize=False, sqlite_url=url) as engine:
        yield engine


async def test_migration_cycle(migration_engine, monkeypatch):
    engine = migration_engine
    factory = create_session_factory(engine)
    monkeypatch.setattr(app.state, "session_factory", factory, raising=False)
    for attempt in range(2):
        await migrate(engine, command.upgrade, "head")
        assert await table_names(engine) == {
            "alembic_version",
            "auth_sessions",
            "users",
            "reviews",
            "review_keywords",
        }
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            admin = (await login(client, "admin@example.com", "admin1234")).json()["data"]
            response = await client.get("/auth/admin", headers=bearer_headers(admin))
            assert response.status_code == 200
            assert response.json()["data"]["role"] == "admin"
            user = (await login(client, "user@example.com", "user1234")).json()["data"]
            response = await client.get("/auth/user", headers=bearer_headers(user))
            assert response.status_code == 200
            assert response.json()["data"]["role"] == "user"
            assert (
                await client.get("/auth/admin", headers=bearer_headers(user))
            ).status_code == 403
        if attempt == 0:
            await migrate(engine, command.downgrade, "0002_seed_default_admin")
            async with factory() as session:
                accounts = await SqlAlchemyUserRepository(session).list()
                assert [(user.email, user.role) for user in accounts] == [
                    ("admin@example.com", "admin")
                ]
            await migrate(engine, command.downgrade, "-1")
            async with factory() as session:
                assert await SqlAlchemyUserRepository(session).list() == []
            await migrate(engine, command.downgrade, "base")
            assert await table_names(engine) == {"alembic_version"}


@pytest.mark.parametrize(
    "username,email", [("existing", "ops@example.com"), ("operator", "other@example.com")]
)
async def test_migration_preserves_existing_account(migration_engine, monkeypatch, username, email):
    monkeypatch.setenv("DEFAULT_ADMIN_EMAIL", "ops@EXAMPLE.COM")
    monkeypatch.setenv("DEFAULT_ADMIN_USERNAME", "operator")
    await migrate(migration_engine, command.upgrade, "0001_initial_schema")
    factory = create_session_factory(migration_engine)
    async with factory.begin() as session:
        account = await register_user(
            SqlAlchemyUserRepository(session),
            username,
            email,
            "original password",
        )
    await migrate(migration_engine, command.upgrade, "0002_seed_default_admin")
    async with factory() as session:
        repo = SqlAlchemyUserRepository(session)
        assert len(await repo.list()) == 1
        assert await authenticate_user(repo, email, "original password") == account


async def test_review_migration_preserves_existing_reviews_and_keywords(migration_engine):
    engine = migration_engine
    await migrate(engine, command.upgrade, "0003_seed_default_user")
    async with engine.begin() as connection:
        user_id = await connection.scalar(sa.text("SELECT id FROM users WHERE role = 'user'"))
        review_id = await connection.scalar(
            sa.text(
                "INSERT INTO reviews (user_id, content) VALUES (:user_id, 'Existing') RETURNING id"
            ),
            {"user_id": user_id},
        )
        await connection.execute(
            sa.text(
                "INSERT INTO review_keywords (review_id, term, weight) VALUES (:id, 'existing', 1)"
            ),
            {"id": review_id},
        )
    await migrate(engine, command.upgrade, "head")
    async with create_session_factory(engine)() as session:
        review = await session.get(Review, review_id)
        assert (review.content, review.module_type, review.seed_source_id) == (
            "Existing",
            "General",
            None,
        )
    await migrate(engine, command.downgrade, "0003_seed_default_user")
    async with engine.connect() as connection:
        assert await connection.scalar(sa.text("SELECT term FROM review_keywords")) == "existing"


@pytest.mark.parametrize("field", ["username", "email"])
async def test_user_seed_preserves_conflicting_admin(migration_engine, monkeypatch, field):
    await migrate(migration_engine, command.upgrade, "0002_seed_default_admin")
    value = "admin" if field == "username" else "admin@example.com"
    monkeypatch.setenv(f"DEFAULT_USER_{field.upper()}", value)
    await migrate(migration_engine, command.upgrade, "head")

    async with create_session_factory(migration_engine)() as session:
        repo = SqlAlchemyUserRepository(session)
        assert len(await repo.list()) == 1
        account = await authenticate_user(repo, "admin@example.com", "admin1234")
        assert account.role == "admin"
        assert account.username == "admin"
