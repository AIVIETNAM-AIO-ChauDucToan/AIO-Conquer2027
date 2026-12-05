"Gives each test a clean database from TEST_DATABASE_URL."

import os

import asyncpg
import pytest

from backend.db import init_schema

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

RESET_SQL = """
DROP TABLE IF EXISTS review_keywords, reviews, users CASCADE;
DROP TYPE IF EXISTS user_role, topic_label, sentiment_label CASCADE;
"""


@pytest.fixture
async def db():
    if not TEST_DATABASE_URL:
        pytest.skip("set TEST_DATABASE_URL to run database tests")
    conn = await asyncpg.connect(TEST_DATABASE_URL)
    try:
        await conn.execute(RESET_SQL)
        await init_schema(conn)
        yield conn
    finally:
        await conn.close()
