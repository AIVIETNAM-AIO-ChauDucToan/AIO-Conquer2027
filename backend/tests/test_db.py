"Tests for the database schema and functions."

from decimal import Decimal

import asyncpg
import pytest

from backend import db as repo

HASH = "$argon2id$v=19$m=65536,t=3,p=4$fake-salt$fake-hash"


# schema
async def test_schema_is_idempotent(db):
    await repo.init_schema(db)  # second run must not fail
    tables = await db.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    )
    assert [t["tablename"] for t in tables] == ["review_keywords", "reviews", "users"]


# users
async def test_create_and_get_user(db):
    user = await repo.create_user(db, "alice", "alice@example.com", HASH)
    assert user["id"] > 0
    assert user["role"] == "customer"
    assert user["created_at"] is not None

    assert await repo.get_user(db, user["id"]) == user
    assert await repo.get_user_by_username(db, "alice") == user
    assert await repo.get_user(db, 999) is None


async def test_password_hash_is_not_returned(db):
    user = await repo.create_user(db, "alice", "alice@example.com", HASH)
    assert "password_hash" not in user
    assert "password_hash" not in await repo.get_user(db, user["id"])
    assert "password_hash" not in await repo.get_user_by_username(db, "alice")
    assert all("password_hash" not in u for u in await repo.list_users(db))


async def test_get_user_credentials(db):
    user = await repo.create_user(db, "alice", "alice@example.com", HASH, role="admin")
    creds = await repo.get_user_credentials(db, "alice@example.com")
    assert creds["password_hash"] == HASH
    assert creds["id"] == user["id"]
    assert creds["role"] == "admin"
    assert await repo.get_user_credentials(db, "nobody@example.com") is None


async def test_update_password_hash(db):
    user = await repo.create_user(db, "alice", "alice@example.com", HASH)
    assert await repo.update_password_hash(db, user["id"], "new-hash") is True
    assert (await repo.get_user_credentials(db, "alice@example.com"))["password_hash"] == "new-hash"
    assert await repo.update_password_hash(db, 999, "x") is False


async def test_password_hash_required(db):
    with pytest.raises(asyncpg.NotNullViolationError):
        await repo.create_user(db, "alice", "alice@example.com", None)


async def test_user_username_and_email_unique(db):
    await repo.create_user(db, "alice", "alice@example.com", HASH)
    with pytest.raises(asyncpg.UniqueViolationError):
        await repo.create_user(db, "alice", "other@example.com", HASH)
    with pytest.raises(asyncpg.UniqueViolationError):
        await repo.create_user(db, "bob", "alice@example.com", HASH)


async def test_invalid_role_rejected(db):
    with pytest.raises(asyncpg.DataError):
        await repo.create_user(db, "eve", "eve@example.com", HASH, role="superuser")


async def test_list_and_delete_user_cascades(db):
    a = await repo.create_user(db, "alice", "a@example.com", HASH, role="admin")
    b = await repo.create_user(db, "bob", "b@example.com", HASH)
    review = await repo.create_review(db, b["id"], "nice")
    await repo.add_keywords(db, review["id"], [("nice", 1)])

    assert [u["username"] for u in await repo.list_users(db)] == ["alice", "bob"]
    assert await repo.delete_user(db, b["id"]) is True
    assert await repo.delete_user(db, b["id"]) is False
    assert await repo.get_review(db, review["id"], include_deleted=True) is None
    assert await repo.get_keywords(db, review["id"]) == []
    assert [u["id"] for u in await repo.list_users(db)] == [a["id"]]


# reviews
async def test_create_review_defaults(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    review = await repo.create_review(db, user["id"], "Great lecturer", rating=5)
    assert review["user_id"] == user["id"]
    assert review["rating"] == 5
    assert review["is_deleted"] is False
    assert review["topic"] is None
    assert review["sentiment"] is None
    assert review["model_version"] is None


async def test_review_requires_existing_user(db):
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await repo.create_review(db, 12345, "orphan")


async def test_rating_must_be_1_to_5(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    with pytest.raises(asyncpg.CheckViolationError):
        await repo.create_review(db, user["id"], "bad", rating=6)
    assert (await repo.create_review(db, user["id"], "no rating"))["rating"] is None


async def test_soft_delete_and_restore(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    review = await repo.create_review(db, user["id"], "text")

    assert await repo.soft_delete_review(db, review["id"]) is True
    assert await repo.soft_delete_review(db, review["id"]) is False
    assert await repo.get_review(db, review["id"]) is None
    assert (await repo.get_review(db, review["id"], include_deleted=True))["is_deleted"]
    assert await repo.list_reviews(db) == []
    assert len(await repo.list_reviews(db, include_deleted=True)) == 1

    assert await repo.restore_review(db, review["id"]) is True
    assert await repo.get_review(db, review["id"]) is not None


async def test_list_reviews_filters(db):
    alice = await repo.create_user(db, "alice", "a@example.com", HASH)
    bob = await repo.create_user(db, "bob", "b@example.com", HASH)
    r1 = await repo.create_review(db, alice["id"], "lecturer is great")
    r2 = await repo.create_review(db, bob["id"], "program is bad")
    await repo.save_review_analysis(db, r1["id"], "lecturer", "positive", 0.9, "v1")
    await repo.save_review_analysis(db, r2["id"], "program", "negative", -0.8, "v1")

    assert [r["id"] for r in await repo.list_reviews(db)] == [r2["id"], r1["id"]]
    assert [r["id"] for r in await repo.list_reviews(db, user_id=alice["id"])] == [r1["id"]]
    assert [r["id"] for r in await repo.list_reviews(db, topic="program")] == [r2["id"]]
    assert [r["id"] for r in await repo.list_reviews(db, sentiment="positive")] == [r1["id"]]
    assert len(await repo.list_reviews(db, limit=1)) == 1


# model results
async def test_save_review_analysis(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    review = await repo.create_review(db, user["id"], "The lecturer explains clearly")
    assert [r["id"] for r in await repo.list_unanalyzed_reviews(db)] == [review["id"]]

    updated = await repo.save_review_analysis(
        db,
        review["id"],
        topic="lecturer",
        sentiment="positive",
        sentiment_score=0.87654,
        model_version="numpy-v1",
        keywords=[("lecturer", 0.5), ("clearly", 0.25)],
    )
    assert updated["topic"] == "lecturer"
    assert updated["sentiment"] == "positive"
    assert updated["sentiment_score"] == Decimal("0.8765")  # numeric(5,4) rounds
    assert updated["model_version"] == "numpy-v1"
    assert await repo.list_unanalyzed_reviews(db) == []

    keywords = await repo.get_keywords(db, review["id"])
    assert [(k["term"], k["weight"]) for k in keywords] == [
        ("lecturer", Decimal("0.500000")),
        ("clearly", Decimal("0.250000")),
    ]

    # Re-running replaces the old keywords.
    await repo.save_review_analysis(
        db, review["id"], "other", "neutral", 0, "numpy-v2", keywords=[("explains", 0.1)]
    )
    assert [k["term"] for k in await repo.get_keywords(db, review["id"])] == ["explains"]


async def test_save_review_analysis_missing_review(db):
    assert await repo.save_review_analysis(db, 999, "other", "neutral", 0, "v1") is None


async def test_save_review_analysis_is_atomic(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    review = await repo.create_review(db, user["id"], "text")
    with pytest.raises(asyncpg.UniqueViolationError):  # duplicate term
        await repo.save_review_analysis(
            db, review["id"], "other", "neutral", 0, "v1", keywords=[("a", 1), ("a", 2)]
        )
    stored = await repo.get_review(db, review["id"])
    assert stored["model_version"] is None
    assert await repo.get_keywords(db, review["id"]) == []


async def test_invalid_sentiment_score_rejected(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    review = await repo.create_review(db, user["id"], "text")
    with pytest.raises(asyncpg.CheckViolationError):
        await repo.save_review_analysis(db, review["id"], "other", "neutral", 1.5, "v1")


async def test_add_keywords_upserts(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    review = await repo.create_review(db, user["id"], "text")
    await repo.add_keywords(db, review["id"], [("good", 0.1)])
    await repo.add_keywords(db, review["id"], [("good", 0.9), ("bad", 0.2)])
    assert [(k["term"], float(k["weight"])) for k in await repo.get_keywords(db, review["id"])] == [
        ("good", 0.9),
        ("bad", 0.2),
    ]


# statistics
async def test_statistics(db):
    user = await repo.create_user(db, "alice", "a@example.com", HASH)
    data = [
        ("lecturer", "positive", [("lecturer", 0.5), ("kind", 0.3)]),
        ("lecturer", "positive", [("lecturer", 0.4)]),
        ("program", "negative", [("homework", 0.6)]),
    ]
    ids = []
    for topic, sentiment, kws in data:
        r = await repo.create_review(db, user["id"], "text")
        await repo.save_review_analysis(db, r["id"], topic, sentiment, 0.5, "v1", kws)
        ids.append(r["id"])

    assert await repo.sentiment_counts(db) == {"positive": 2, "neutral": 0, "negative": 1}
    assert await repo.sentiment_counts(db, topic="program") == {
        "positive": 0,
        "neutral": 0,
        "negative": 1,
    }

    top = await repo.top_keywords(db, limit=2)
    assert [(k["term"], k["review_count"]) for k in top] == [("lecturer", 2), ("homework", 1)]
    assert [k["term"] for k in await repo.top_keywords(db, sentiment="negative")] == ["homework"]

    # Soft-deleted reviews are excluded from statistics.
    await repo.soft_delete_review(db, ids[2])
    assert (await repo.sentiment_counts(db))["negative"] == 0
    assert [k["term"] for k in await repo.top_keywords(db, sentiment="negative")] == []


# pool
async def test_works_with_pool(db):
    from .conftest import TEST_DATABASE_URL

    pool = await repo.create_pool(TEST_DATABASE_URL, min_size=1, max_size=2)
    try:
        user = await repo.create_user(pool, "alice", "a@example.com", HASH)
        review = await repo.create_review(pool, user["id"], "via pool")
        updated = await repo.save_review_analysis(
            pool, review["id"], "other", "neutral", 0.1, "v1", keywords=[("pool", 1)]
        )
        assert updated["sentiment"] == "neutral"
        assert len(await repo.get_keywords(pool, review["id"])) == 1
    finally:
        await pool.close()


# settings
def test_database_url_reads_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example/aio")
    assert repo.database_url() == "postgresql://example/aio"


def test_database_url_missing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        repo.database_url()


async def test_create_pool_uses_env(db, monkeypatch):
    from .conftest import TEST_DATABASE_URL

    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
    pool = await repo.create_pool()
    try:
        assert await pool.fetchval("SELECT 1") == 1
    finally:
        await pool.close()


# test database guard
@pytest.mark.parametrize(
    "test_url, app_url, safe",
    [
        ("postgresql://aio:aio@localhost:5433/aio_test", "postgresql://aio:aio@localhost:5433/aio", True),
        ("postgresql://localhost/aio_conquer_test", None, True),
        ("postgresql://aio:aio@localhost:5433/aio", None, False),
        ("postgresql://localhost/", None, False),
        ("postgresql://localhost", None, False),
        ("postgresql://a:x@localhost:5433/aio_test", "postgresql://b:y@localhost:5433/aio_test", False),
        ("postgresql://localhost/aio_test", "postgresql://localhost:5432/aio_test", False),
        ("postgresql://localhost:5434/aio_test", "postgresql://localhost:5433/aio_test", True),
    ],
)
def test_unsafe_reason(test_url, app_url, safe):
    from .conftest import unsafe_reason

    assert (unsafe_reason(test_url, app_url) is None) is safe
