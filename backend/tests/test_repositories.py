import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import inspect, select, update
from sqlalchemy.exc import DataError, IntegrityError

from backend.auth.models import User
from backend.auth.repository import SqlAlchemyUserRepository
from backend.core.db import create_engine_from_url, create_session_factory, normalize_database_url
from backend.core.repository import DuplicateRecordError
from backend.reviews.models import ModelRun, Review, ReviewAnalysis, ReviewKeyword
from backend.reviews.repository import SqlAlchemyKeywordRepository, SqlAlchemyReviewRepository

from .conftest import database_engine, migrate
from .review_helpers import save_prediction

HASH = "example-hash"


async def create_user(repo, username, email, password_hash, role="user"):
    return await repo.save(
        User(username=username, email=email, password_hash=password_hash, role=role)
    )


async def create_review(repo, user_id, content):
    return await repo.save(Review(user_id=user_id, content=content))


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


async def test_list_and_delete_user_cascades(session, users_repo, reviews, terms):
    a = await create_user(users_repo, "alice", "a@example.com", HASH, role="admin")
    b = await create_user(users_repo, "bob", "b@example.com", HASH)
    review = await create_review(reviews, b.id, "nice")
    await save_prediction(reviews, review.id, "others", "positive", 1, "v1", [("nice", 1)])

    assert [u.username for u in await users_repo.list()] == ["alice", "bob"]
    assert await users_repo.delete_by_id(b.id) is True
    assert await users_repo.delete_by_id(b.id) is False
    assert await reviews.get_by_id(review.id, include_deleted=True) is None
    assert await terms.list_for_review(review.id) == []
    assert await session.scalar(select(ReviewAnalysis)) is None
    assert await session.scalar(select(ReviewKeyword)) is None
    assert [u.id for u in await users_repo.list()] == [a.id]


async def test_create_review_defaults(users_repo, reviews):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "Great lecturer")
    assert review.user_id == user.id
    assert review.is_deleted is False
    assert review.module_type == "General"
    assert await reviews.count_unanalyzed() == 1


async def test_review_requires_existing_user(reviews):
    with pytest.raises(IntegrityError):
        await create_review(reviews, 12345, "orphan")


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
    await save_prediction(reviews, r1.id, "lecturer", "positive", 0.9, "v1")
    await save_prediction(reviews, r2.id, "curriculum", "negative", -0.8, "v1")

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
        saved = await save_prediction(reviews, review.id, topic, "neutral", 0, "v1")
        assert saved.topic == topic
        expected[topic] = review.id

    for topic, review_id in expected.items():
        assert [r.id for r in await reviews.list_filtered(topic=topic)] == [review_id]


@pytest.mark.parametrize("topic", ["program", "other"])
async def test_invalid_topic_rejected(users_repo, reviews, topic):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    with pytest.raises((DataError, IntegrityError)):
        await save_prediction(reviews, review.id, topic, "neutral", 0, "v1")


async def test_save_review_analysis(users_repo, reviews, terms):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "The lecturer explains clearly")
    assert [r.id for r in await reviews.list_unanalyzed()] == [review.id]

    updated = await save_prediction(
        reviews,
        review.id,
        topic="lecturer",
        sentiment="positive",
        sentiment_score=0.87654,
        model_version="numpy-v1",
        topic_score=0.64321,
        keywords=[("lecturer", 0.5), ("clearly", 0.25)],
    )
    assert updated.topic == "lecturer"
    assert updated.sentiment == "positive"
    assert updated.sentiment_score == Decimal("0.8765")
    assert updated.topic_score == Decimal("0.6432")
    _, run, _ = await terms.get_review_analysis(review.id)
    assert run.model_version == "numpy-v1"
    assert await reviews.list_unanalyzed() == []

    keywords = await terms.list_for_review(review.id)
    assert [(k.term, k.tfidf_weight) for k in keywords] == [
        ("lecturer", Decimal("0.500000")),
        ("clearly", Decimal("0.250000")),
    ]

    await save_prediction(
        reviews, review.id, "others", "neutral", 0, "numpy-v2", keywords=[("explains", 0.1)]
    )
    assert [k.term for k in await terms.list_for_review(review.id)] == ["explains"]


async def test_save_review_analysis_missing_review(reviews):
    assert await save_prediction(reviews, 999, "others", "neutral", 0, "v1") is None


async def test_save_review_analysis_is_atomic(users_repo, reviews, terms):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    review_id = review.id
    with pytest.raises(DuplicateRecordError):
        await save_prediction(
            reviews, review.id, "others", "neutral", 0, "v1", keywords=[("a", 1), ("a", 2)]
        )
    stored, run, _ = await terms.get_review_analysis(review_id)
    assert stored is run is None
    assert await terms.list_for_review(review.id) == []


async def test_invalid_sentiment_score_rejected(users_repo, reviews):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    with pytest.raises(IntegrityError):
        await save_prediction(reviews, review.id, "others", "neutral", 1.5, "v1")


async def test_prediction_reuses_model_config_and_replaces_only_its_keywords(
    session, users_repo, reviews, terms
):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    r1 = await create_review(reviews, user.id, "text")
    r2 = await create_review(reviews, user.id, "other text")

    first = await save_prediction(reviews, r1.id, "others", "negative", -1, "v1", [("old", 0.1)])
    other = await save_prediction(reviews, r2.id, "others", "negative", -1, "v1", [("other", 0.1)])
    different = await save_prediction(
        reviews,
        r1.id,
        "others",
        "negative",
        -0.3,
        "v1",
        [("other variant", 0.3)],
        variant="uit_vsfc",
    )
    repeated = await save_prediction(reviews, r1.id, "others", "positive", 1, "v1", [("new", 0.9)])
    assert first.run_id == other.run_id == repeated.run_id
    assert different.run_id != first.run_id
    assert len(list(await session.scalars(select(ModelRun)))) == 2
    assert len(list(await session.scalars(select(ReviewAnalysis)))) == 4
    assert [(k.term, k.tfidf_weight) for k in await terms.list_for_review(r1.id)] == [
        ("new", Decimal("0.900000"))
    ]
    stored_terms = select(ReviewKeyword.term).where(ReviewKeyword.review_id == r1.id)
    assert set(await session.scalars(stored_terms)) == {"new", "other variant"}

    await save_prediction(reviews, r1.id, "others", "positive", 1, "v1")
    assert await terms.list_for_review(r1.id) == []
    assert set(await session.scalars(stored_terms)) == {"other variant"}


async def test_latest_analysis_orders_by_timestamp_then_id(session, users_repo, reviews, terms):
    user = await create_user(users_repo, "alice", "a@example.com", HASH)
    review = await create_review(reviews, user.id, "text")
    ai = await save_prediction(
        reviews, review.id, "lecturer", "negative", -1, "v1", [("superseded", 1)]
    )
    await reviews.update_labels(review.id, topic="others", sentiment="positive")
    await session.execute(
        update(ReviewAnalysis)
        .where(ReviewAnalysis.review_id == review.id)
        .values(created_at=ai.created_at)
    )
    assert await reviews.list_filtered(topic="lecturer") == []
    assert [r.id for r in await reviews.list_filtered(topic="others")] == [review.id]
    assert await reviews.sentiment_counts() == {"positive": 1, "neutral": 0, "negative": 0}
    assert await reviews.list_urgent() == []
    assert await terms.top_keywords() == []
    assert await reviews.count_unanalyzed() == 0
    assert await reviews.list_unanalyzed() == []
    assert await session.scalar(select(ReviewKeyword.term)) == "superseded"

    await session.execute(
        update(ReviewAnalysis)
        .where(ReviewAnalysis.id == ai.id)
        .values(created_at=ai.created_at + timedelta(seconds=1))
    )
    assert [r.id for r in await reviews.list_filtered(topic="lecturer")] == [review.id]
    assert [k["term"] for k in await terms.top_keywords()] == ["superseded"]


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
        await save_prediction(reviews, r.id, topic, sentiment, 0.5, "v1", kws)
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
    await save_prediction(reviews, analyzed.id, "lecturer", "positive", 0.9, "v1", [])

    assert await reviews.count_unanalyzed() == 2

    await reviews.soft_delete(pending_one.id)
    assert await reviews.count_unanalyzed() == 1

    await save_prediction(reviews, pending_two.id, "others", "neutral", 0.0, "v1", [])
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


async def test_concurrent_predictions_reuse_run_and_replace_keywords(postgres_engine):
    factory = create_session_factory(postgres_engine)
    async with factory.begin() as session:
        user = await create_user(SqlAlchemyUserRepository(session), "alice", "a@example.com", HASH)
        repo = SqlAlchemyReviewRepository(session)
        first_id = (await create_review(repo, user.id, "first")).id
        second_id = (await create_review(repo, user.id, "second")).id

    async def predict(review_id, term):
        async with factory.begin() as session:
            return await save_prediction(
                SqlAlchemyReviewRepository(session),
                review_id,
                "others",
                "negative",
                -0.5,
                "v1",
                [(term, 0.5)],
            )

    first, second = await asyncio.gather(predict(first_id, "first"), predict(second_id, "second"))
    assert first.run_id == second.run_id
    await asyncio.gather(predict(first_id, "retry A"), predict(first_id, "retry B"))

    async with factory() as session:
        assert len(list(await session.scalars(select(ModelRun)))) == 1
        assert len(list(await session.scalars(select(ReviewAnalysis)))) == 4
        repo = SqlAlchemyKeywordRepository(session)
        assert [item.term for item in await repo.list_for_review(second_id)] == ["second"]
        latest = await repo.list_for_review(first_id)
        assert len(latest) == 1
        assert latest[0].term in {"retry A", "retry B"}
