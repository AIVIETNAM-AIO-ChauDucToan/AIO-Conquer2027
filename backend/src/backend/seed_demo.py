"""Load the approved feedback splits into a migrated PostgreSQL demo database."""

import argparse
import asyncio
import csv
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, insert, select

from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.service import UserConflict, register_user
from backend.core.db import AsyncSession, create_engine_from_url, create_session_factory
from backend.core.enums import SentimentLabel, TopicLabel, UserRole
from backend.reviews.models import AnalysisSource, Review, ReviewAnalysis
from backend.reviews.modules import ReviewModule
from backend.reviews.repository import SqlAlchemyReviewRepository

SPLITS = {"train": 11255, "validation": 1583, "test": 3166}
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


def read_split(path: Path, padded: bool) -> Iterator[tuple[str, str, str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = tuple(field.strip() for field in next(csv.reader(stream), []))
        if header != HEADERS:
            raise ValueError(f"{path.name} has unexpected headers")
        if padded:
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
        else:
            for row_number, row in enumerate(csv.reader(stream, strict=True), 2):
                if len(row) != len(HEADERS):
                    raise ValueError(f"{path.name} row {row_number} is malformed")
                yield row[0], row[3], row[6], row[7]


def load_reviews(directory: Path) -> list[dict[str, str | datetime]]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    seconds = int((datetime(2027, 1, 1, tzinfo=UTC) - start).total_seconds()) - 1
    total = sum(SPLITS.values())
    modules = tuple(ReviewModule)
    reviews = []
    seen = set()
    for split, expected_count in SPLITS.items():
        path = directory / f"{split}.csv"
        count = 0
        for row_number, (source_id, content, sentiment, topic) in enumerate(
            read_split(path, padded=split == "test"), 2
        ):
            if (
                not source_id.startswith(f"{split}_")
                or source_id in seen
                or len(source_id) > 64
                or not content.strip()
                or "\x00" in content
                or sentiment not in SentimentLabel
                or topic not in TopicLabel
            ):
                raise ValueError(f"{path.name} row {row_number} has invalid data")
            index = len(reviews)
            reviews.append(
                {
                    "seed_source_id": source_id,
                    "content": content,
                    "module_type": modules[index % len(modules)].value,
                    "created_at": start + timedelta(seconds=index * seconds // (total - 1)),
                    "sentiment": sentiment,
                    "topic": topic,
                }
            )
            seen.add(source_id)
            count += 1
        if count != expected_count:
            raise ValueError(f"{path.name} has {count} reviews, expected {expected_count}")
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
    rows: list[dict[str, str | datetime]],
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
    new_rows = [
        dict(row, user_id=owner.id) for row in rows if row["seed_source_id"] not in existing
    ]
    if new_rows:
        labels = [
            {"sentiment": row.pop("sentiment"), "topic": row.pop("topic")} for row in new_rows
        ]
        ids = await SqlAlchemyReviewRepository(session).insert_bulk(new_rows)
        await session.execute(
            insert(ReviewAnalysis),
            [
                dict(label, review_id=review_id, source=AnalysisSource.LEGACY)
                for review_id, label in zip(ids, labels, strict=True)
            ],
        )
    return member_count, len(new_rows)


async def run_seed(directory: Path) -> tuple[int, int]:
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
        async with create_session_factory(engine).begin() as session:
            return await seed_reviews(
                session, rows, email, username, os.environ.get("DEMO_MEMBER_PASSWORD")
            )
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing the approved CSV splits")
    args = parser.parse_args()
    try:
        accounts, reviews = asyncio.run(run_seed(args.directory))
    except (OSError, csv.Error, RuntimeError, UserConflict, ValueError) as exc:
        parser.exit(1, f"Demo seed failed: {exc}\n")
    print(f"Created {accounts} demo accounts and {reviews} historical reviews.")


if __name__ == "__main__":
    main()
