from io import StringIO

import httpx
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.service import authenticate_user, create_account, register_user
from backend.core.db import create_session_factory
from backend.core.enums import UserRole
from backend.main import app
from backend.reviews.models import Review

from .conftest import CONFIG, database_engine, migrate, set_seed_passwords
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
        passwords = set_seed_passwords(monkeypatch, "admin", "user")
        await migrate(engine, command.upgrade, "head")
        assert await table_names(engine) == {
            "alembic_version",
            "auth_sessions",
            "users",
            "reviews",
            "review_keywords",
            "review_import_receipts",
        }
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            admin = (await login(client, "admin@example.com", passwords["admin"])).json()["data"]
            response = await client.get("/auth/admin", headers=bearer_headers(admin))
            assert response.status_code == 200
            assert response.json()["data"]["role"] == "admin"
            user = (await login(client, "user@example.com", passwords["user"])).json()["data"]
            response = await client.get("/auth/user", headers=bearer_headers(user))
            assert response.status_code == 200
            assert response.json()["data"]["role"] == "user"
            assert (
                await client.get("/auth/admin", headers=bearer_headers(user))
            ).status_code == 403
        if attempt == 0:
            monkeypatch.delenv("DEFAULT_ADMIN_PASSWORD")
            monkeypatch.delenv("DEFAULT_USER_PASSWORD")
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


@pytest.mark.parametrize("missing_role", ["admin", "user"])
async def test_missing_initial_password_does_not_create_accounts(
    migration_engine, monkeypatch, missing_role
):
    engine = migration_engine
    await migrate(engine, command.upgrade, "0001_initial_schema")
    if missing_role == "user":
        set_seed_passwords(monkeypatch, "admin")
    with pytest.raises(ValueError, match=f"DEFAULT_{missing_role.upper()}_PASSWORD"):
        await migrate(engine, command.upgrade, "head")

    async with create_session_factory(engine)() as session:
        assert await SqlAlchemyUserRepository(session).list() == []
        assert await session.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
            "0001_initial_schema"
        )


@pytest.mark.parametrize("invalid", ["", "        ", "short"])
async def test_invalid_initial_password_is_rejected_without_echo(
    migration_engine, monkeypatch, invalid
):
    monkeypatch.setenv("DEFAULT_ADMIN_PASSWORD", invalid)
    with pytest.raises(ValueError, match="DEFAULT_ADMIN_PASSWORD") as error:
        await migrate(migration_engine, command.upgrade, "head")
    if invalid:
        assert invalid not in str(error.value)


async def test_existing_accounts_keep_ids_and_credentials_without_password_settings(
    migration_engine, monkeypatch
):
    await migrate(migration_engine, command.upgrade, "0001_initial_schema")
    factory = create_session_factory(migration_engine)
    passwords = set_seed_passwords(monkeypatch, "admin", "user")
    accounts = {}
    async with factory.begin() as session:
        repo = SqlAlchemyUserRepository(session)
        for role in UserRole:
            email = f"{role.value}@example.com"
            accounts[role] = await create_account(repo, role.value, email, passwords[role], role)
    monkeypatch.delenv("DEFAULT_ADMIN_PASSWORD")
    monkeypatch.delenv("DEFAULT_USER_PASSWORD")

    await migrate(migration_engine, command.upgrade, "head")
    async with factory() as session:
        repo = SqlAlchemyUserRepository(session)
        assert len(await repo.list()) == 2
        for role, account in accounts.items():
            assert await authenticate_user(repo, account.email, passwords[role]) == account


def test_offline_migrations_emit_hashes_without_passwords(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/offline")
    passwords = set_seed_passwords(monkeypatch, "admin", "user")
    output = StringIO()
    command.upgrade(Config(CONFIG, output_buffer=output), "head", sql=True)
    sql = output.getvalue()
    assert sql.count("$argon2id$") == 2
    assert all(password not in sql for password in passwords.values())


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


async def test_review_migration_preserves_existing_reviews_and_keywords(
    migration_engine, monkeypatch
):
    engine = migration_engine
    set_seed_passwords(monkeypatch, "admin", "user")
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
    passwords = set_seed_passwords(monkeypatch, "admin")
    await migrate(migration_engine, command.upgrade, "0002_seed_default_admin")
    value = "admin" if field == "username" else "admin@example.com"
    monkeypatch.setenv(f"DEFAULT_USER_{field.upper()}", value)
    await migrate(migration_engine, command.upgrade, "head")

    async with create_session_factory(migration_engine)() as session:
        repo = SqlAlchemyUserRepository(session)
        assert len(await repo.list()) == 1
        account = await authenticate_user(repo, "admin@example.com", passwords["admin"])
        assert account.role == "admin"
        assert account.username == "admin"
