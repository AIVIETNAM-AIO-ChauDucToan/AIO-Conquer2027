"""Load and analyze the held-out feedback in a migrated PostgreSQL demo database."""

import argparse
import asyncio
import csv
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import TypedDict

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.service import UserConflict, register_user
from backend.core.db import AsyncSession, create_engine_from_url, create_session_factory
from backend.core.enums import SentimentLabel, TopicLabel, UserRole
from backend.core.exceptions import AppError
from backend.reviews.ai_client import AiClient
from backend.reviews.analysis import default_ai_model, default_ai_variant, prepare_prediction
from backend.reviews.models import Review, ReviewAnalysis
from backend.reviews.modules import ReviewModule
from backend.reviews.repository import (
    SqlAlchemyReviewRepository,
    latest_analysis_id,
    pending_analysis,
)

TEST_REVIEW_COUNT = 3_166
AI_BATCH_SIZE = 200
DEFAULT_SEED_MODEL = "tfidf_linear_svc"
HEADERS = (
    "id",
    "source",
    "origin",
    "text_raw",
    "sentiment",
    "topic",
    "sentiment_label",
    "topic_label",
)
MEMBERS = {
    "Qui Huynh": "qui.huynh@example.com",
    "Bao Ho": "bao.ho@example.com",
    "Long Truong": "long.truong@example.com",
    "Long Ho": "long.ho@example.com",
    "Toan Chau": "toan.chau@example.com",
}


class SeedReview(TypedDict):
    seed_source_id: str
    content: str
    module_type: str
    created_at: datetime


def read_split(path: Path) -> Iterator[tuple[str, str, str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = tuple(field.strip() for field in next(csv.reader(stream), []))
        if header != HEADERS:
            raise ValueError(f"{path.name} has unexpected headers")
        # The test export pads fields outside the CSV quotes. The body lies between
        # three metadata columns on the left and four label columns on the right.
        for row_number, line in enumerate(stream, 2):
            try:
                source_id, _, _, remainder = line.split(",", 3)
                body, _, _, sentiment, topic = remainder.rsplit(",", 4)
                (content,) = next(csv.reader([body.strip()], strict=True))
            except ValueError, csv.Error, StopIteration:
                raise ValueError(f"{path.name} row {row_number} is malformed") from None
            yield source_id.strip(), content, sentiment.strip(), topic.strip()


def load_reviews(directory: Path) -> list[SeedReview]:
    path = directory / "test.csv"
    start = datetime(2026, 1, 1, tzinfo=UTC)
    seconds = int((datetime(2027, 1, 1, tzinfo=UTC) - start).total_seconds()) - 1
    modules = tuple(ReviewModule)
    reviews = []
    seen = set()
    for index, (source_id, content, sentiment, topic) in enumerate(read_split(path)):
        if (
            not source_id.startswith("test_")
            or source_id in seen
            or len(source_id) > 64
            or not content.strip()
            or "\x00" in content
            or sentiment not in SentimentLabel
            or topic not in TopicLabel
        ):
            raise ValueError(f"{path.name} row {index + 2} has invalid data")
        reviews.append(
            {
                "seed_source_id": source_id,
                "content": content,
                "module_type": modules[index % len(modules)].value,
                "created_at": start + timedelta(seconds=index * seconds // (TEST_REVIEW_COUNT - 1)),
            }
        )
        seen.add(source_id)
    if len(reviews) != TEST_REVIEW_COUNT:
        raise ValueError(f"{path.name} has {len(reviews)} reviews, expected {TEST_REVIEW_COUNT}")
    return reviews


async def ensure_members(users: SqlAlchemyUserRepository, password: str | None) -> int:
    created = 0
    for username, email in MEMBERS.items():
        by_name = await users.find_by_username(username)
        by_email = await users.find_by_email(email)
        if by_name or by_email:
            if not (by_name is by_email and by_email.role == UserRole.USER):
                raise ValueError(f"Demo account identifiers conflict for {username}")
            continue
        if password is None or not 8 <= len(password) <= 256:
            raise ValueError("DEMO_MEMBER_PASSWORD must be 8–256 characters to create demo users")
        await register_user(users, username, email, password)
        created += 1
    return created


async def seed_reviews(
    session: AsyncSession,
    rows: list[SeedReview],
    default_email: str,
    default_username: str,
    member_password: str | None,
) -> tuple[int, int]:
    # Serialize explicit seed runs until their transaction commits.
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext("backend.seed_demo"))))
    users = SqlAlchemyUserRepository(session)
    owner = await users.find_by_email(default_email)
    if owner is None or owner.username != default_username or owner.role != UserRole.USER:
        raise ValueError("The configured default user is missing. Check the migration settings.")
    member_count = await ensure_members(users, member_password)
    existing = set(
        await session.scalars(
            select(Review.seed_source_id).where(Review.seed_source_id.is_not(None))
        )
    )
    new_rows: list[dict[str, object]] = [
        dict(row, user_id=owner.id) for row in rows if row["seed_source_id"] not in existing
    ]
    await SqlAlchemyReviewRepository(session).insert_bulk(new_rows)
    return member_count, len(new_rows)


async def analyze_seed_reviews(
    factory: async_sessionmaker[AsyncSession], source_ids: list[str], ai_client: AiClient
) -> int:
    async with factory() as session:
        stmt = (
            select(Review.id, Review.content)
            .outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .where(Review.seed_source_id.in_(source_ids), ~Review.is_deleted, pending_analysis)
            .order_by(Review.id)
        )
        pending = (await session.execute(stmt)).tuples().all()
    if not pending:
        return 0

    model_name = default_ai_model() or DEFAULT_SEED_MODEL
    variant = default_ai_variant()
    await ai_client.prewarm(model_name)
    analyzed = 0
    for chunk in batched(pending, AI_BATCH_SIZE, strict=False):
        predictions = await ai_client.predict_batch(
            model_name, [content for _, content in chunk], variant=variant
        )
        if any(
            prediction.model_name != model_name
            or prediction.variant != variant
            or prediction.topic_score is None
            for prediction in predictions
        ):
            raise ValueError(
                "AI batch returned the wrong model or variant, or omitted a topic score"
            )
        prepared = {
            review_id: prepare_prediction(prediction)
            for (review_id, _), prediction in zip(chunk, predictions, strict=True)
        }
        # Each commit is a checkpoint. The repository rechecks eligibility after taking locks.
        async with factory.begin() as session:
            saved = await SqlAlchemyReviewRepository(session).save_analyses(
                prepared, only_unanalyzed=True
            )
            analyzed += len(saved)
    return analyzed


async def run_seed(directory: Path, *, ai_client: AiClient | None = None) -> tuple[int, int, int]:
    rows = load_reviews(directory)
    try:
        email = TypeAdapter(EmailStr).validate_python(
            os.environ.get("DEFAULT_USER_EMAIL", "user@example.com")
        )
    except ValidationError:
        raise ValueError("DEFAULT_USER_EMAIL is invalid") from None
    username = os.environ.get("DEFAULT_USER_USERNAME", "user").strip()
    engine = create_engine_from_url()
    try:
        if engine.dialect.name != "postgresql":
            raise ValueError("The demo seed requires PostgreSQL")
        factory = create_session_factory(engine)
        async with factory.begin() as session:
            accounts, inserted = await seed_reviews(
                session, rows, email, username, os.environ.get("DEMO_MEMBER_PASSWORD")
            )
        if ai_client is None:
            ai_port = os.environ.get("AI_PORT") or "8001"
            ai_client = AiClient(os.environ.get("AI_SERVICE_URL") or f"http://127.0.0.1:{ai_port}")
        analyzed = await analyze_seed_reviews(
            factory, [row["seed_source_id"] for row in rows], ai_client
        )
        return accounts, inserted, analyzed
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing the held-out test.csv")
    args = parser.parse_args()
    try:
        accounts, reviews, analyzed = asyncio.run(run_seed(args.directory))
    except (AppError, OSError, csv.Error, RuntimeError, UserConflict, ValueError) as exc:
        parser.exit(1, f"Demo seed failed: {exc}\n")
    print(
        f"Created {accounts} demo accounts and {reviews} historical reviews. "
        f"Analyzed {analyzed} reviews."
    )


if __name__ == "__main__":
    main()
