import asyncio
import os

from alembic import context
from sqlalchemy import pool

# Import ORM models to register their tables on Base.metadata.
from backend.auth import models as auth_models  # noqa: F401
from backend.core.db import Base, create_engine_from_url, normalize_database_url
from backend.reviews import models as review_models  # noqa: F401

config = context.config
target_metadata = Base.metadata


def database_url():
    url = config.get_main_option("sqlalchemy.url") or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL before running migrations")
    return normalize_database_url(url)


def migrate(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def migrate_online():
    engine = create_engine_from_url(database_url(), poolclass=pool.NullPool)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(url=database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get("connection") is not None:
    migrate(config.attributes["connection"])
else:
    asyncio.run(migrate_online())
