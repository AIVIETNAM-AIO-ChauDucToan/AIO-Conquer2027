import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from backend import seed_demo
from backend.auth.models import User
from backend.core.db import create_session_factory
from backend.core.exceptions import AppError
from backend.reviews.ai_client import AiClient
from backend.reviews.models import AnalysisSource, ModelRun, Review, ReviewAnalysis, ReviewKeyword
from backend.reviews.modules import ReviewModule
from backend.reviews.repository import SqlAlchemyReviewRepository
from backend.seed_demo import HEADERS, MEMBERS, read_split, run_seed

MODEL = "configured_model"
VARIANT = "uit_vsfc"


def test_padded_split_preserves_commas_and_quotes(tmp_path):
    split = tmp_path / "test.csv"
    split.write_text(
        "id   , source , origin , text_raw , sentiment , topic , sentiment_label , topic_label\n"
        'test_01, source , origin , "One, two, ""three"""  , 2 , 3 , positive , others\n',
        encoding="utf-8",
    )
    assert list(read_split(split)) == [("test_01", 'One, two, "three"', "positive", "others")]


def write_test_split(directory, count):
    (directory / "test.csv").write_text(
        ", ".join(HEADERS)
        + "\n"
        + "".join(
            f'test_{idx:04d}, source , origin , "Feedback {idx}"  , 2 , 3 , positive , others\n'
            for idx in range(count)
        ),
        encoding="utf-8",
    )


class StubAi:
    def __init__(self):
        self.calls = []
        self.batches = []
        self.fail_at_batch = None
        self.omit_topic_score_at_batch = None
        self.before_prediction = None

    async def __call__(self, request):
        self.calls.append((request.method, request.url.path))
        payload = json.loads(request.content)
        assert payload["model_name"] == MODEL
        if request.url.path == "/v1/prewarm":
            return httpx.Response(
                200,
                json={
                    "model_name": MODEL,
                    "status": "pre-warm",
                    "variants": [VARIANT],
                    "tasks": ["sentiment", "topic"],
                },
            )

        assert request.url.path == "/v1/predict/batch"
        assert payload["variant"] == VARIANT
        self.batches.append(payload["texts"])
        if len(self.batches) == self.fail_at_batch:
            return httpx.Response(503, json={"detail": "AI temporarily unavailable"})
        if self.before_prediction is not None:
            await self.before_prediction()
        return httpx.Response(
            200,
            json=[
                {
                    "model_name": MODEL,
                    "variant": VARIANT,
                    "model_version": f"{MODEL}-v1:{VARIANT}",
                    "topic": "facility",
                    "sentiment": "negative",
                    "sentiment_score": -0.821,
                    "topic_score": (
                        None if len(self.batches) == self.omit_topic_score_at_batch else 0.6543
                    ),
                    "sentiment_probabilities": {"negative": 0.9, "positive": 0.079},
                    "topic_probabilities": {"facility": 0.75},
                    "keywords": [{"term": text.lower(), "weight": 0.731}],
                }
                for text in payload["texts"]
            ],
        )


@pytest.fixture
async def seed_database(postgres_engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", postgres_engine.url.render_as_string(hide_password=False))
    monkeypatch.setenv("DEFAULT_USER_EMAIL", "user@example.com")
    monkeypatch.setenv("DEFAULT_USER_USERNAME", "user")
    monkeypatch.setenv("DEMO_MEMBER_PASSWORD", "demo-password")
    monkeypatch.setenv("AI_DEFAULT_MODEL", MODEL)
    monkeypatch.setenv("AI_DEFAULT_VARIANT", VARIANT)
    factory = create_session_factory(postgres_engine)
    async with factory.begin() as session:
        for role in ("admin", "user"):
            session.add(
                User(username=role, email=f"{role}@example.com", password_hash="unused", role=role)
            )
    return factory


async def test_seed_test_split_persists_batched_predictions_and_rerun_is_noop(
    seed_database, tmp_path, monkeypatch
):
    write_test_split(tmp_path, 3166)
    (tmp_path / "train.csv").write_text("must not read")
    (tmp_path / "validation.csv").write_text("must not read")
    stub = StubAi()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(stub), base_url="http://ai.test"
    ) as http:
        ai = AiClient("http://ai.test", http_client=http)
        assert await run_seed(tmp_path, ai_client=ai) == (5, 3166, 3166)
        assert stub.calls == [("POST", "/v1/prewarm")] + [("POST", "/v1/predict/batch")] * 16
        assert [len(batch) for batch in stub.batches] == [200] * 15 + [166]
        assert [text for batch in stub.batches for text in batch] == [
            f"Feedback {idx}" for idx in range(3166)
        ]

        async def snapshot():
            async with seed_database() as session:
                return [
                    (await session.execute(select(model.__table__).order_by(model.id))).all()
                    for model in (User, Review, ModelRun, ReviewAnalysis, ReviewKeyword)
                ]

        before = await snapshot()
        users, reviews, runs, analyses, keywords = before
        assert {user.email for user in users} == {"admin@example.com", "user@example.com"} | set(
            MEMBERS.values()
        )
        assert len(reviews) == len(analyses) == len(keywords) == 3166
        assert [review.seed_source_id for review in reviews] == [
            f"test_{idx:04d}" for idx in range(3166)
        ]
        assert reviews[0].created_at == datetime(2026, 1, 1, tzinfo=UTC)
        assert reviews[-1].created_at == datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)
        modules = tuple(ReviewModule)
        assert [review.module_type for review in reviews] == [
            modules[idx % len(modules)].value for idx in range(3166)
        ]
        (run,) = runs
        assert run.model_name == MODEL
        assert run.parameters == {"model_version": f"{MODEL}-v1:{VARIANT}", "variant": VARIANT}
        assert {
            (
                analysis.source,
                analysis.run_id,
                analysis.topic,
                analysis.sentiment,
                analysis.topic_score,
                analysis.sentiment_score,
            )
            for analysis in analyses
        } == {
            (
                AnalysisSource.AI,
                run.id,
                "facility",
                "negative",
                Decimal("0.6543"),
                Decimal("-0.8210"),
            )
        }
        terms_by_review = {keyword.review_id: keyword for keyword in keywords}
        assert all(
            terms_by_review[review.id].term == review.content.lower()
            and terms_by_review[review.id].run_id == run.id
            and terms_by_review[review.id].tfidf_weight == Decimal("0.731000")
            for review in reviews
        )
        assert {review.id for review in reviews} == {analysis.review_id for analysis in analyses}

        monkeypatch.delenv("DEMO_MEMBER_PASSWORD")
        assert await run_seed(tmp_path, ai_client=ai) == (0, 0, 0)
        assert len(stub.calls) == 17
        assert await snapshot() == before


@pytest.mark.parametrize("failure", ["unavailable", "missing_topic_score"])
async def test_seed_resumes_completed_chunks_and_preserves_existing_reviews(
    seed_database, tmp_path, monkeypatch, failure
):
    count = 6
    write_test_split(tmp_path, count)
    monkeypatch.setattr(seed_demo, "TEST_REVIEW_COUNT", count)
    monkeypatch.setattr(seed_demo, "AI_BATCH_SIZE", 2)
    original_time = datetime(2026, 4, 2, tzinfo=UTC)
    async with seed_database.begin() as session:
        owner_id = await session.scalar(select(User.id).where(User.username == "user"))
        originals = [
            Review(
                user_id=owner_id,
                seed_source_id=source_id,
                content=content,
                module_type="M08",
                created_at=original_time,
                is_deleted=deleted,
            )
            for source_id, content, deleted in (
                ("test_0000", "Manual override", False),
                ("test_0001", "Deleted review", True),
                ("test_0002", "Legacy label", False),
                ("train_0001", "From a previous seed", False),
                (None, "Unrelated feedback", False),
            )
        ]
        session.add_all(originals)
        await session.flush()
        await SqlAlchemyReviewRepository(session).update_labels(
            originals[0].id, topic="lecturer", sentiment="positive"
        )
        session.add(
            ReviewAnalysis(
                review_id=originals[2].id,
                source=AnalysisSource.LEGACY,
                topic="others",
                sentiment="positive",
            )
        )

    stub = StubAi()
    if failure == "unavailable":
        stub.fail_at_batch = 2
        expected_error = pytest.raises(AppError, match="AI temporarily unavailable")
    else:
        stub.omit_topic_score_at_batch = 2
        expected_error = pytest.raises(ValueError, match="omitted a topic score")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(stub), base_url="http://ai.test"
    ) as http:
        ai = AiClient("http://ai.test", http_client=http)
        with expected_error:
            await run_seed(tmp_path, ai_client=ai)
        assert stub.batches == [["Legacy label", "Feedback 3"], ["Feedback 4", "Feedback 5"]]
        async with seed_database() as session:
            checkpoint = {
                analysis.review_id: analysis.id
                for analysis in await session.scalars(
                    select(ReviewAnalysis).where(ReviewAnalysis.source == AnalysisSource.AI)
                )
            }
            assert len(checkpoint) == 2
            concurrent_id = await session.scalar(
                select(Review.id).where(Review.seed_source_id == "test_0004")
            )

        async def override_during_inference():
            async with seed_database.begin() as session:
                repo = SqlAlchemyReviewRepository(session)
                assert await repo.update_labels(
                    concurrent_id, topic="curriculum", sentiment="neutral"
                )

        stub.before_prediction = override_during_inference
        assert await run_seed(tmp_path, ai_client=ai) == (0, 0, 1)
        assert stub.batches[-1] == ["Feedback 4", "Feedback 5"]
        assert [path for _, path in stub.calls].count("/v1/prewarm") == 2
        assert await run_seed(tmp_path, ai_client=ai) == (0, 0, 0)
        assert len(stub.batches) == 3

    async with seed_database() as session:
        reviews = {review.id: review for review in await session.scalars(select(Review))}
        assert len(reviews) == 8
        for original in originals:
            review = reviews[original.id]
            assert (review.content, review.module_type, review.created_at, review.is_deleted) == (
                original.content,
                "M08",
                original_time,
                original.is_deleted,
            )
        sources = {}
        for analysis in await session.scalars(select(ReviewAnalysis).order_by(ReviewAnalysis.id)):
            sources[analysis.review_id] = analysis.source
        assert [sources.get(item.id) for item in originals] == [
            AnalysisSource.MANUAL,
            None,
            AnalysisSource.AI,
            None,
            None,
        ]
        assert sources[concurrent_id] == AnalysisSource.MANUAL
        ai_analyses = {
            analysis.review_id: analysis.id
            for analysis in await session.scalars(
                select(ReviewAnalysis).where(ReviewAnalysis.source == AnalysisSource.AI)
            )
        }
        assert len(ai_analyses) == 3
        assert checkpoint.items() <= ai_analyses.items()
        assert set(await session.scalars(select(ReviewKeyword.review_id))) == set(ai_analyses)
        assert len(list(await session.scalars(select(ModelRun)))) == 1
