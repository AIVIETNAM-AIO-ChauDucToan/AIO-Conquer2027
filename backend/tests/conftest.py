"Gives each test a clean database from TEST_DATABASE_URL."

import os
from urllib.parse import urlsplit

import asyncpg
import pytest

from backend.db import init_schema

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

RESET_SQL = """
DROP TABLE IF EXISTS review_keywords, reviews, users CASCADE;
DROP TYPE IF EXISTS user_role, topic_label, sentiment_label CASCADE;
"""


def _where(url: str) -> tuple[str, int, str]:
    parts = urlsplit(url)
    return (parts.hostname or "localhost", parts.port or 5432, parts.path.lstrip("/"))


def unsafe_reason(test_url: str, app_url: str | None) -> str | None:
    "Says why the tests must not wipe this database, or None if it's safe."
    name = _where(test_url)[2]
    if not name.endswith("_test"):
        return f"TEST_DATABASE_URL points at '{name or '(no name)'}'; its name must end in _test"
    if app_url and _where(test_url) == _where(app_url):
        return "TEST_DATABASE_URL is the same database as DATABASE_URL"
    return None


@pytest.fixture
async def db():
    if not TEST_DATABASE_URL:
        pytest.skip("set TEST_DATABASE_URL to run database tests")
    reason = unsafe_reason(TEST_DATABASE_URL, os.environ.get("DATABASE_URL"))
    if reason:
        pytest.exit(f"Refusing to wipe the database: {reason}.", returncode=1)
    conn = await asyncpg.connect(TEST_DATABASE_URL)
    try:
        await conn.execute(RESET_SQL)
        await init_schema(conn)
        yield conn
    finally:
        await conn.close()
