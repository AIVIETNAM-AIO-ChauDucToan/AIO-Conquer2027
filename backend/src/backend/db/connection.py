"Opens the database connection and sets up the tables."

import os
from pathlib import Path

import asyncpg

# The repo root is four folders up from this file.
SCHEMA_PATH = Path(__file__).resolve().parents[4] / "db" / "init.sql"


def database_url() -> str:
    "Reads the database address from DATABASE_URL."
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set, e.g. postgresql://user:pass@localhost:5432/aio"
        )
    return url


async def create_pool(dsn: str | None = None, **kwargs) -> asyncpg.Pool:
    "Opens a connection pool, using DATABASE_URL if no address is given."
    return await asyncpg.create_pool(dsn or database_url(), **kwargs)


async def init_schema(conn: asyncpg.Connection | asyncpg.Pool, path: Path = SCHEMA_PATH) -> None:
    "Creates the tables from db/init.sql. Safe to run again."
    await conn.execute(path.read_text(encoding="utf-8"))
