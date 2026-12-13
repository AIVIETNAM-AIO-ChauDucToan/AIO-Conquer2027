from decimal import Decimal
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
from backend.reviews.models import ModelRun, Review, ReviewAnalysis
from backend.reviews.repository import (
    PredictionAnalysis,
    SqlAlchemyKeywordRepository,
    SqlAlchemyReviewRepository,
)

from .conftest import CONFIG, database_engine, migrate, set_seed_passwords
from .review_helpers import save_prediction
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
            "review_analysis",
            "model_runs",
            "review_import_receipts",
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


async def test_existing_accounts_keep_ids_and_get_demo_passwords(migration_engine, monkeypatch):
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
            expected = "admin1234" if role == UserRole.ADMIN else "user1234"
            assert await authenticate_user(repo, account.email, expected) == account
            assert await authenticate_user(repo, account.email, passwords[role]) is None


def test_offline_migrations_emit_hashes_without_passwords(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/offline")
    passwords = set_seed_passwords(monkeypatch, "admin", "user")
    output = StringIO()
    command.upgrade(Config(CONFIG, output_buffer=output), "head", sql=True)
    sql = output.getvalue()
    assert sql.count("$argon2id$") == 4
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


async def test_analysis_migration_preserves_legacy_rows_and_reuses_config(migration_engine):
    engine = migration_engine
    legacy_revision = "0007_default_demo_passwords"
    await migrate(engine, command.upgrade, legacy_revision)
    async with engine.begin() as conn:
        user_id = await conn.scalar(sa.text("SELECT id FROM users WHERE role = 'user'"))
        await conn.execute(
            sa.text("""
                INSERT INTO reviews
                    (id, user_id, content, module_type, seed_source_id, rating, is_deleted,
                     topic, sentiment, sentiment_score, model_version)
                VALUES
                    (10, :user_id, 'first AI', 'M01', 'legacy-10', 2, false,
                     'facility', 'negative', -0.75, 'tfidf_linear_svc-v1:augmented'),
                    (11, :user_id, 'deleted AI', 'M02', NULL, NULL, true,
                     'facility', 'negative', -0.25, 'tfidf_linear_svc-v1:augmented'),
                    (12, :user_id, 'manual', 'General', NULL, NULL, false,
                     'lecturer', 'positive', NULL, 'manual'),
                    (13, :user_id, 'pending', 'General', NULL, NULL, false,
                     NULL, NULL, NULL, NULL)
            """),
            {"user_id": user_id},
        )
        await conn.execute(
            sa.text("""
                INSERT INTO review_keywords (id, review_id, term, weight)
                VALUES (8, 10, 'facility', 0.6), (9, 11, 'room', 0.4)
            """)
        )
        original_times = dict(
            (await conn.execute(sa.text("SELECT id, created_at FROM reviews"))).all()
        )

    await migrate(engine, command.upgrade, "head")
    factory = create_session_factory(engine)
    async with engine.connect() as conn:
        fields = await conn.run_sync(lambda sync: sa.inspect(sync).get_columns("reviews"))
        assert {field["name"] for field in fields} == {
            "id",
            "user_id",
            "content",
            "module_type",
            "seed_source_id",
            "is_deleted",
            "created_at",
        }
        assert dict((await conn.execute(sa.text("SELECT id, created_at FROM reviews"))).all()) == (
            original_times
        )

    version = "tfidf_linear_svc-v1:augmented"
    async with factory.begin() as session:
        analyses = (
            await session.scalars(sa.select(ReviewAnalysis).order_by(ReviewAnalysis.review_id))
        ).all()
        assert [item.review_id for item in analyses] == [10, 11, 12]
        ai, deleted, manual = analyses
        run = (await session.scalars(sa.select(ModelRun))).one()
        assert ai.run_id == deleted.run_id == run.id
        assert (run.model_name, run.parameters) == (
            "tfidf_linear_svc",
            {"model_version": version, "variant": "augmented"},
        )
        assert (ai.topic, ai.sentiment, float(ai.sentiment_score), ai.topic_score) == (
            "facility",
            "negative",
            -0.75,
            None,
        )
        assert (manual.run_id, manual.sentiment_score, manual.topic_score) == (None, None, None)
        assert (await session.get(Review, 11)).is_deleted
        term_repo = SqlAlchemyKeywordRepository(session)
        keywords = await term_repo.list_for_review(10)
        assert [(k.id, k.term, k.run_id, float(k.tfidf_weight)) for k in keywords] == [
            (8, "facility", run.id, 0.6)
        ]
        assert await term_repo.list_for_review(11) == []
        saved = await save_prediction(
            SqlAlchemyReviewRepository(session),
            10,
            "facility",
            "positive",
            0.5,
            version,
            [("different", 0.3)],
            model_name=run.model_name,
            topic_score=0.42,
        )
        assert saved.run_id == run.id
        await save_prediction(
            SqlAlchemyReviewRepository(session),
            10,
            "lecturer",
            "positive",
            0.9,
            "other-v1:augmented",
            [("latest", 0.5)],
            model_name="other",
        )

    await migrate(engine, command.downgrade, legacy_revision)
    async with engine.connect() as conn:
        reviews = await conn.execute(
            sa.text("SELECT id, topic, sentiment, model_version FROM reviews ORDER BY id")
        )
        assert reviews.all() == [
            (10, "lecturer", "positive", "other-v1:augmented"),
            (11, "facility", "negative", version),
            (12, "lecturer", "positive", "manual"),
            (13, None, None, None),
        ]
        terms = await conn.execute(
            sa.text("SELECT review_id, term FROM review_keywords ORDER BY review_id")
        )
        assert terms.all() == [(10, "latest"), (11, "room")]

    await migrate(engine, command.upgrade, "head")
    async with factory() as session:
        assert await SqlAlchemyReviewRepository(session).count_unanalyzed() == 1
        assert [
            term["term"] for term in await SqlAlchemyKeywordRepository(session).top_keywords()
        ] == ["latest"]


LEGACY_REVISION = "0007_default_demo_passwords"


@pytest.fixture
async def legacy_api(migration_engine, monkeypatch):
    factory = create_session_factory(migration_engine)
    monkeypatch.setattr(app.state, "session_factory", factory, raising=False)
    await migrate(migration_engine, command.upgrade, LEGACY_REVISION)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, factory


async def add_legacy_review(
    connection, content, *, topic=None, sentiment=None, version=None, seed_id=None, keyword=None
):
    review_id = await connection.scalar(
        sa.text("""
            INSERT INTO reviews (user_id, content, topic, sentiment, model_version, seed_source_id)
            SELECT id, :content, :topic, :sentiment, :version, :seed_id
            FROM users WHERE role = 'user'
            RETURNING id
        """),
        {
            "content": content,
            "topic": topic,
            "sentiment": sentiment,
            "version": version,
            "seed_id": seed_id,
        },
    )
    if keyword is not None:
        await connection.execute(
            sa.text("""
                INSERT INTO review_keywords (review_id, term, weight) VALUES (:id, :term, 0.6)
            """),
            {"id": review_id, "term": keyword},
        )
    return review_id


async def legacy_admin(client):
    return bearer_headers((await login(client, "admin@example.com", "admin1234")).json()["data"])


async def review_detail(client, headers, review_id):
    response = await client.get(f"/admin/reviews/{review_id}/analysis", headers=headers)
    assert response.status_code == 200
    return response.json()["data"]


async def test_future_dated_review_keeps_submission_time_and_accepts_manual_override(
    migration_engine, legacy_api
):
    client, _ = legacy_api
    async with migration_engine.begin() as conn:
        review_id = await add_legacy_review(
            conn,
            "Future submission",
            topic="facility",
            sentiment="negative",
            version="tfidf_linear_svc-v1:augmented",
            keyword="wifi",
        )
        original_time = await conn.scalar(
            sa.text("""
                UPDATE reviews SET created_at = '2100-01-01 12:00:00+00'
                WHERE id = :id RETURNING created_at
            """),
            {"id": review_id},
        )

    await migrate(migration_engine, command.upgrade, "head")
    admin = await legacy_admin(client)
    before = await review_detail(client, admin, review_id)
    assert before["sentiment"] == "negative"
    assert before["keywords"] == [{"term": "wifi", "weight": 0.6}]
    response = await client.patch(
        f"/admin/reviews/{review_id}",
        headers=admin,
        json={"topic": "lecturer", "sentiment": "positive"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["sentiment"] == "positive"
    assert response.json()["data"]["timestamp"] == "2100-01-01T12:00:00Z"
    detail = await review_detail(client, admin, review_id)
    assert detail["topic"] == "lecturer"
    assert detail["sentiment"] == "positive"
    assert detail["model_name"] is detail["model_version"] is None
    assert detail["keywords"] == []
    assert (await client.get("/admin/keywords/top", headers=admin)).json()["data"] == []

    await migrate(migration_engine, command.downgrade, LEGACY_REVISION)
    async with migration_engine.connect() as conn:
        row = (
            await conn.execute(
                sa.text(
                    "SELECT created_at, topic, sentiment, model_version FROM reviews WHERE id = :id"
                ),
                {"id": review_id},
            )
        ).one()
        assert row == (original_time, "lecturer", "positive", "manual")
        assert await conn.scalar(sa.text("SELECT COUNT(*) FROM review_keywords")) == 0


async def test_legacy_labels_keep_pending_status_provenance_and_nulls(migration_engine, legacy_api):
    client, factory = legacy_api
    version = "tfidf_linear_svc-v1:augmented"
    async with migration_engine.begin() as conn:
        seeded = await add_legacy_review(
            conn, "Dataset label", topic="lecturer", sentiment="positive", seed_id="test_legacy"
        )
        topic_only = await add_legacy_review(conn, "Topic only", topic="facility")
        sentiment_only = await add_legacy_review(conn, "Sentiment only", sentiment="negative")
        ai_partial = await add_legacy_review(conn, "AI topic only", topic="others", version=version)
        manual = await add_legacy_review(
            conn, "Manual", topic="curriculum", sentiment="neutral", version="manual"
        )
        blank = await add_legacy_review(conn, "Pending without labels")

    await migrate(migration_engine, command.upgrade, "head")
    admin = await legacy_admin(client)
    async with factory() as session:
        repo = SqlAlchemyReviewRepository(session)
        assert {review.id for review in await repo.list_unanalyzed()} == {
            seeded,
            topic_only,
            sentiment_only,
            blank,
        }
        assert await repo.count_unanalyzed() == 4
        assert await repo.sentiment_counts() == {"positive": 1, "negative": 1, "neutral": 1}
    for review_id, topic, sentiment in (
        (seeded, "lecturer", "positive"),
        (topic_only, "facility", None),
        (sentiment_only, None, "negative"),
    ):
        detail = await review_detail(client, admin, review_id)
        assert (detail["topic"], detail["sentiment"]) == (topic, sentiment)
        assert detail["source"] == "legacy"
        assert detail["model_name"] is detail["model_version"] is None
    partial = await review_detail(client, admin, ai_partial)
    assert (partial["topic"], partial["sentiment"], partial["model_version"]) == (
        "others",
        None,
        version,
    )
    assert "source" not in await review_detail(client, admin, manual)
    assert "source" not in await review_detail(client, admin, blank)

    async with factory.begin() as session:
        repo = SqlAlchemyReviewRepository(session)
        saved = await repo.save_analyses(
            {
                seeded: PredictionAnalysis(
                    model_name="tfidf_linear_svc",
                    model_version=version,
                    variant="augmented",
                    topic="others",
                    sentiment="negative",
                    sentiment_score=Decimal("-0.5"),
                ),
            },
            only_unanalyzed=True,
        )
        assert set(saved) == {seeded}
        assert await repo.count_unanalyzed() == 3
    latest = await review_detail(client, admin, seeded)
    assert (latest["sentiment"], latest["topic"], latest["model_version"]) == (
        "negative",
        "others",
        version,
    )
    assert "source" not in latest

    await migrate(migration_engine, command.downgrade, LEGACY_REVISION)
    async with migration_engine.connect() as conn:
        rows = await conn.execute(
            sa.text("SELECT id, topic, sentiment, model_version FROM reviews ORDER BY id")
        )
        assert rows.all() == [
            (seeded, "others", "negative", version),
            (topic_only, "facility", None, None),
            (sentiment_only, None, "negative", None),
            (ai_partial, "others", None, version),
            (manual, "curriculum", "neutral", "manual"),
            (blank, None, None, None),
        ]


async def test_keyword_only_legacy_review_stays_visible_in_detail_and_survives_downgrade(
    migration_engine, legacy_api
):
    client, factory = legacy_api
    async with migration_engine.begin() as conn:
        review_id = await add_legacy_review(conn, "Historical keywords", keyword="service")
    await migrate(migration_engine, command.upgrade, "head")
    admin = await legacy_admin(client)
    detail = await review_detail(client, admin, review_id)
    assert detail["keywords"] == [{"term": "service", "weight": 0.6}]
    assert detail["source"] == "legacy"
    assert detail["topic"] is detail["sentiment"] is None
    assert detail["model_name"] is detail["model_version"] is None
    assert detail["sentiment_score"] is detail["topic_score"] is None
    assert (await client.get("/admin/keywords/top", headers=admin)).json()["data"] == []
    async with factory() as session:
        assert await SqlAlchemyReviewRepository(session).count_unanalyzed() == 1

    await migrate(migration_engine, command.downgrade, LEGACY_REVISION)
    async with migration_engine.connect() as conn:
        row = (
            await conn.execute(
                sa.text("""
                SELECT review.topic, review.sentiment, review.model_version,
                       keyword.term, keyword.weight
                FROM reviews AS review
                JOIN review_keywords AS keyword ON keyword.review_id = review.id
                WHERE review.id = :id
            """),
                {"id": review_id},
            )
        ).one()
        assert row[:4] == (None, None, None, "service")
        assert float(row.weight) == 0.6


async def test_legacy_manual_keywords_only_return_on_downgrade_while_override_is_current(
    migration_engine, legacy_api
):
    client, factory = legacy_api
    async with migration_engine.begin() as conn:
        unchanged = await add_legacy_review(
            conn,
            "Original manual override",
            topic="lecturer",
            sentiment="positive",
            version="manual",
            keyword="wifi",
        )
        reedited = await add_legacy_review(
            conn,
            "Manual override with old score",
            topic="facility",
            sentiment="negative",
            version="manual",
            keyword="projector",
        )
        reanalyzed = await add_legacy_review(
            conn,
            "Manual override to reanalyze",
            topic="facility",
            sentiment="negative",
            version="manual",
            keyword="lab",
        )
        await conn.execute(
            sa.text("UPDATE reviews SET sentiment_score = -0.77 WHERE id = :id"), {"id": reedited}
        )

    await migrate(migration_engine, command.upgrade, "head")
    admin = await legacy_admin(client)
    for review_id in (unchanged, reedited, reanalyzed):
        detail = await review_detail(client, admin, review_id)
        assert detail["keywords"] == []
        assert detail["model_name"] is detail["model_version"] is None
        assert detail["sentiment_score"] is detail["topic_score"] is None
    async with factory() as session:
        analyses = (await session.scalars(sa.select(ReviewAnalysis))).all()
        assert len(analyses) == 3
        assert all(analysis.source == "manual" for analysis in analyses)
        assert all(analysis.run_id is None for analysis in analyses)
        assert await SqlAlchemyReviewRepository(session).count_unanalyzed() == 0

    assert (await client.get("/admin/keywords/top", headers=admin)).json()["data"] == []
    urgent = (await client.get("/admin/reviews/urgent", headers=admin)).json()["data"]
    assert {row["id"] for row in urgent} == {reedited, reanalyzed}
    assert all(row["sentiment_score"] is None for row in urgent)

    edited = await client.patch(
        f"/admin/reviews/{reedited}",
        headers=admin,
        json={"topic": "curriculum", "sentiment": "neutral"},
    )
    assert edited.status_code == 200
    assert (await review_detail(client, admin, reedited))["keywords"] == []
    async with factory.begin() as session:
        await save_prediction(
            SqlAlchemyReviewRepository(session),
            reanalyzed,
            "facility",
            "negative",
            -0.5,
            "test-v1:augmented",
            [("new analysis", 0.75)],
        )
    assert (await review_detail(client, admin, reanalyzed))["keywords"] == [
        {"term": "new analysis", "weight": 0.75}
    ]
    top = (await client.get("/admin/keywords/top", headers=admin)).json()["data"]
    assert [row["term"] for row in top] == ["new analysis"]

    await migrate(migration_engine, command.downgrade, LEGACY_REVISION)
    async with migration_engine.connect() as conn:
        keywords = await conn.execute(
            sa.text("SELECT review_id, term, weight FROM review_keywords ORDER BY review_id")
        )
        assert [(row.review_id, row.term, float(row.weight)) for row in keywords] == [
            (unchanged, "wifi", 0.6),
            (reanalyzed, "new analysis", 0.75),
        ]
        labels = await conn.execute(
            sa.text("SELECT id, topic, sentiment, model_version FROM reviews ORDER BY id")
        )
        assert labels.all() == [
            (unchanged, "lecturer", "positive", "manual"),
            (reedited, "curriculum", "neutral", "manual"),
            (reanalyzed, "facility", "negative", "test-v1:augmented"),
        ]
