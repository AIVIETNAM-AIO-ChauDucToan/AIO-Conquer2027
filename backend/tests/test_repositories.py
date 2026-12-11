from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import inspect
from sqlalchemy.exc import DataError, IntegrityError

from backend.auth.models import User
from backend.core.db import create_engine_from_url, normalize_database_url
from backend.core.repository import DuplicateRecordError
from backend.reviews.models import Review

from .conftest import database_engine, migrate

HASH = "example-hash"


async def create_user(repo, username, email, password_hash, role="user"):
    return await repo.save(
        User(username=username, email=email, password_hash=password_hash, role=role)
    )


async def create_review(repo, user_id, content, rating=None):
    return await repo.save(Review(user_id=user_id, content=content, rating=rating))


async def test_initial_upgrade_is_idempotent():
    async with database_engine("postgres", initialize=False) as engine:
        await migrate(engine, command.upgrade, "0001_initial_schema")
        await migrate(engine, command.upgrade, "0001_initial_schema")
        async with engine.connect() as connection:
            tables = await connection.run_sync(lambda conn: inspect(conn).get_table_names())
            assert sorted(tables) == ["alembic_version", "review_keywords", "reviews", "users"]


async def test_create_and_get_user(users_repo):
    user = await create_user(users_repo, "alice", "alice@example.com", HASH)
    assert user.id > 0
    assert user.role == "user"
    assert user.created_at is not None

    assert await users_repo.get_by_id(user.id) == user
    assert await users_repo.find_by_username("alice") == user
    assert await users_repo.get_by_id(999) is None


async def test_get_user_credentials(users_repo):
    user = await create_user(users_repo, "alice", "alice@example.com", HASH, role="admin")
    creds = await users_repo.find_by_email("alice@example.com")
    assert creds.password_hash == HASH
    assert creds.id == user.id
    assert creds.role == "admin"
    assert await users_repo.find_by_email("nobody@example.com") is None


async def test_update_password_hash(users_repo):
    user = await create_user(users_repo, "alice", "alice@example.com", HASH)
    assert await users_repo.update_password_hash(user.id, "new-hash") is True
    assert (await users_repo.find_by_email("alice@example.com")).password_hash == "new-hash"
    assert await users_repo.update_password_hash(999, "x") is False


async def test_password_hash_required(users_repo):
    with pytest.raises(IntegrityError):
        await create_user(users_repo, "alice", "alice@example.com", None)


async def test_user_username_and_email_unique(users_repo):
    await create_user(users_repo, "alice", "alice@example.com", HASH)
    with pytest.raises(DuplicateRecordError):
        await create_user(users_repo, "alice", "other@example.com", HASH)
    with pytest.raises(DuplicateRecordError):
        await create_user(users_repo, "bob", "alice@example.com", HASH)


async def test_conflicting_edit_preserves_transaction(users_repo):
    await create_user(users_repo, "alice", "alice@example.com", HASH)
    bob = await create_user(users_repo, "bob", "bob@example.com", HASH)
    bob.username = "alice"
    with pytest.raises(DuplicateRecordError):
        await users_repo.save(bob)
    assert (await users_repo.find_by_email("bob@example.com")).username == "bob"


async def test_outer_rollback_undoes_repository_save(session, users_repo):
    await create_user(users_repo, "alice", "alice@example.com", HASH)
    await session.rollback()
    assert await users_repo.list() == []


@pytest.mark.parametrize("role", ["superuser", "customer", "student"])
async def test_invalid_role_rejected(users_repo, role):
    with pytest.raises((DataError, IntegrityError)):
        await create_user(users_repo, "eve", "eve@example.com", HASH, role=role)


async def test_list_and_delete_user_cascades(users_repo, reviews, terms):
    a = await create_user(users_repo, "alice", "a@example.com", HASH, role="admin")
    b = await create_user(users_repo, "bob", "b@example.com", HASH)
    review = await create_review(reviews, b.id, "nice")
    await terms.upsert_keywords(review.id, [("nice", 1)])

    assert [u.username for u in await users_repo.list()] == ["alice", "bob"]
    assert await users_repo.delete_by_id(b.id) is True
    assert await users_repo.delete_by_id(b.id) is False
    assert await reviews.get_by_id(review.id, include_deleted=True) is None
    assert await terms.list_for_review(review.id) == []
    assert [u.id for u in await users_repo.list()] == [a.id]


async def test_create_review_defaults(users_repo, reviews):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "Great lecturer", rating=5)
    assert review.user_id == user.id
    assert review.rating == 5
    assert review.is_deleted is False
    assert review.module_type == "General"
    assert review.topic is None
    assert review.sentiment is None
    assert review.model_version is None


async def test_review_requires_existing_user(reviews):
    with pytest.raises(IntegrityError):
        await create_review(reviews, 12345, "orphan")


async def test_rating_must_be_1_to_5(users_repo, reviews):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    with pytest.raises(IntegrityError):
        await create_review(reviews, user.id, "bad", rating=6)
    assert (await create_review(reviews, user.id, "no rating")).rating is None


async def test_soft_delete_and_restore(users_repo, reviews):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")

    assert await reviews.soft_delete(review.id) is True
    assert await reviews.soft_delete(review.id) is False
    assert await reviews.get_by_id(review.id) is None
    assert (await reviews.get_by_id(review.id, include_deleted=True)).is_deleted
    assert await reviews.list_filtered() == []
    assert len(await reviews.list_filtered(include_deleted=True)) == 1

    assert await reviews.restore(review.id) is True
    assert await reviews.get_by_id(review.id) is not None


async def test_list_reviews_filters(users_repo, reviews):
    alice = await create_user(users_repo, "alice", "a@example.com", HASH)
    bob = await create_user(users_repo, "bob", "b@example.com", HASH)
    r1 = await create_review(reviews, alice.id, "lecturer is great")
    r2 = await create_review(reviews, bob.id, "curriculum is bad")
    await reviews.save_analysis(r1.id, "lecturer", "positive", 0.9, "v1")
    await reviews.save_analysis(r2.id, "curriculum", "negative", -0.8, "v1")

    assert [r.id for r in await reviews.list_filtered()] == [r2.id, r1.id]
    assert [r.id for r in await reviews.list_filtered(user_id=alice.id)] == [r1.id]
    assert [r.id for r in await reviews.list_filtered(topic="curriculum")] == [r2.id]
    assert [r.id for r in await reviews.list_filtered(sentiment="positive")] == [r1.id]
    assert len(await reviews.list_filtered(limit=1)) == 1


async def test_all_topics_save_and_filter(users_repo, reviews):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    expected = {}
    for topic in ("lecturer", "curriculum", "facility", "others"):
        review = await create_review(reviews, user.id, topic)
        saved = await reviews.save_analysis(review.id, topic, "neutral", 0, "v1")
        assert saved.topic == topic
        expected[topic] = review.id

    for topic, review_id in expected.items():
        assert [r.id for r in await reviews.list_filtered(topic=topic)] == [review_id]


@pytest.mark.parametrize("topic", ["program", "other"])
async def test_invalid_topic_rejected(users_repo, reviews, topic):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    with pytest.raises((DataError, IntegrityError)):
        await reviews.save_analysis(review.id, topic, "neutral", 0, "v1")


async def test_save_review_analysis(users_repo, reviews, terms):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "The lecturer explains clearly")
    assert [r.id for r in await reviews.list_unanalyzed()] == [review.id]

    updated = await reviews.save_analysis(
        review.id,
        topic="lecturer",
        sentiment="positive",
        sentiment_score=0.87654,
        model_version="numpy-v1",
        keywords=[("lecturer", 0.5), ("clearly", 0.25)],
    )
    assert updated.topic == "lecturer"
    assert updated.sentiment == "positive"
    assert updated.sentiment_score == Decimal("0.8765")
    assert updated.model_version == "numpy-v1"
    assert await reviews.list_unanalyzed() == []

    keywords = await terms.list_for_review(review.id)
    assert [(k.term, k.weight) for k in keywords] == [
        ("lecturer", Decimal("0.500000")),
        ("clearly", Decimal("0.250000")),
    ]

    await reviews.save_analysis(
        review.id, "others", "neutral", 0, "numpy-v2", keywords=[("explains", 0.1)]
    )
    assert [k.term for k in await terms.list_for_review(review.id)] == ["explains"]


async def test_save_review_analysis_missing_review(reviews):
    assert await reviews.save_analysis(999, "others", "neutral", 0, "v1") is None


async def test_save_review_analysis_is_atomic(users_repo, reviews, terms):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    review_id = review.id
    with pytest.raises(DuplicateRecordError):
        await reviews.save_analysis(
            review.id, "others", "neutral", 0, "v1", keywords=[("a", 1), ("a", 2)]
        )
    stored = await reviews.get_by_id(review_id)
    assert stored.model_version is None
    assert await terms.list_for_review(review.id) == []


async def test_invalid_sentiment_score_rejected(users_repo, reviews):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    with pytest.raises(IntegrityError):
        await reviews.save_analysis(review.id, "others", "neutral", 1.5, "v1")


async def test_add_keywords_upserts(users_repo, reviews, terms):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    await terms.upsert_keywords(review.id, [("good", 0.1)])
    await terms.upsert_keywords(review.id, [("good", 0.9), ("bad", 0.2)])
    assert [(k.term, float(k.weight)) for k in await terms.list_for_review(review.id)] == [
        ("good", 0.9),
        ("bad", 0.2),
    ]


async def test_statistics(users_repo, reviews, terms):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    data = [
        ("lecturer", "positive", [("lecturer", 0.5), ("kind", 0.3)]),
        ("lecturer", "positive", [("lecturer", 0.4)]),
        ("curriculum", "negative", [("homework", 0.6)]),
    ]
    ids = []
    for topic, sentiment, kws in data:
        r = await create_review(reviews, user.id, "text")
        await reviews.save_analysis(r.id, topic, sentiment, 0.5, "v1", kws)
        ids.append(r.id)

    assert await reviews.sentiment_counts() == {"positive": 2, "neutral": 0, "negative": 1}
    assert await reviews.sentiment_counts(topic="curriculum") == {
        "positive": 0,
        "neutral": 0,
        "negative": 1,
    }

    top = await terms.top_keywords(limit=2)
    assert [(k["term"], k["review_count"]) for k in top] == [("lecturer", 2), ("homework", 1)]
    assert [k["term"] for k in await terms.top_keywords(sentiment="negative")] == ["homework"]

    await reviews.soft_delete(ids[2])
    assert (await reviews.sentiment_counts())["negative"] == 0
    assert [k["term"] for k in await terms.top_keywords(sentiment="negative")] == []


async def test_count_unanalyzed(users_repo, reviews):
    user = await create_user(users_repo, "alice", "alice@example.com", HASH)
    pending_one = await create_review(reviews, user.id, "first pending")
    pending_two = await create_review(reviews, user.id, "second pending")
    analyzed = await create_review(reviews, user.id, "done")
    await reviews.save_analysis(analyzed.id, "lecturer", "positive", 0.9, "v1", [])

    assert await reviews.count_unanalyzed() == 2

    await reviews.soft_delete(pending_one.id)
    assert await reviews.count_unanalyzed() == 1

    await reviews.save_analysis(pending_two.id, "others", "neutral", 0.0, "v1", [])
    assert await reviews.count_unanalyzed() == 0


@pytest.mark.parametrize(
    "scheme", ["postgres", "postgresql", "postgresql+asyncpg", "mysql+aiomysql", "sqlite+aiosqlite"]
)
def test_database_url(scheme):
    expected = "postgresql+asyncpg" if scheme in {"postgres", "postgresql"} else scheme
    assert normalize_database_url(scheme + "://host/db") == expected + "://host/db"


def test_database_url_missing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_engine_from_url()


@pytest.mark.parametrize(
    "test_url, app_url, safe",
    [
        (
            "postgresql://tester@localhost:5433/aio_test",
            "postgresql://tester@localhost:5433/aio",
            True,
        ),
        ("postgresql://localhost/aio_conquer_test", None, True),
        ("postgresql://tester@localhost:5433/aio", None, False),
        ("postgresql://localhost/", None, False),
        ("postgresql://localhost", None, False),
        (
            "postgresql://a:x@localhost:5433/aio_test",
            "postgresql://b:y@localhost:5433/aio_test",
            False,
        ),
        ("postgresql://localhost/aio_test", "postgresql://localhost:5432/aio_test", False),
        ("postgresql://localhost:5434/aio_test", "postgresql://localhost:5433/aio_test", True),
    ],
)
def test_unsafe_reason(test_url, app_url, safe):
    from .conftest import unsafe_reason

    assert (unsafe_reason(test_url, app_url) is None) is safe
