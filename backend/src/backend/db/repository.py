"Functions to read and write users, reviews and keywords."

from collections.abc import Iterable
from decimal import Decimal
from typing import Any, Literal

import asyncpg

Executor = asyncpg.Connection | asyncpg.Pool

UserRole = Literal["customer", "admin"]
TopicLabel = Literal["lecturer", "program", "other"]
SentimentLabel = Literal["positive", "neutral", "negative"]

# No password_hash here, so it never reaches the API.
_USER_COLUMNS = "id, username, email, role, created_at"

_REVIEW_COLUMNS = (
    "id, user_id, content, rating, is_deleted, created_at, "
    "topic, sentiment, sentiment_score, model_version"
)


def _row(record: asyncpg.Record | None) -> dict[str, Any] | None:
    return dict(record) if record is not None else None


def _rows(records: Iterable[asyncpg.Record]) -> list[dict[str, Any]]:
    return [dict(r) for r in records]


# users
async def create_user(
    db: Executor,
    username: str,
    email: str,
    password_hash: str,
    role: UserRole = "customer",
) -> dict[str, Any]:
    "Adds a user. Pass the hashed password, not the real one."
    return _row(
        await db.fetchrow(
            f"""
            INSERT INTO users (username, email, password_hash, role)
            VALUES ($1, $2, $3, $4)
            RETURNING {_USER_COLUMNS}
            """,
            username,
            email,
            password_hash,
            role,
        )
    )


async def get_user_credentials(db: Executor, email: str) -> dict[str, Any] | None:
    "Gets a user with their password hash, for login only."
    return _row(
        await db.fetchrow(
            f"SELECT {_USER_COLUMNS}, password_hash FROM users WHERE email = $1",
            email,
        )
    )


async def update_password_hash(db: Executor, user_id: int, password_hash: str) -> bool:
    "Changes a user's password hash."
    result = await db.execute(
        "UPDATE users SET password_hash = $2 WHERE id = $1", user_id, password_hash
    )
    return result == "UPDATE 1"


async def get_user(db: Executor, user_id: int) -> dict[str, Any] | None:
    return _row(
        await db.fetchrow(
            f"SELECT {_USER_COLUMNS} FROM users WHERE id = $1",
            user_id,
        )
    )


async def get_user_by_username(db: Executor, username: str) -> dict[str, Any] | None:
    return _row(
        await db.fetchrow(
            f"SELECT {_USER_COLUMNS} FROM users WHERE username = $1",
            username,
        )
    )


async def list_users(db: Executor, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    return _rows(
        await db.fetch(
            f"""
            SELECT {_USER_COLUMNS}
            FROM users ORDER BY id LIMIT $1 OFFSET $2
            """,
            limit,
            offset,
        )
    )


async def delete_user(db: Executor, user_id: int) -> bool:
    "Deletes a user along with their reviews and keywords."
    result = await db.execute("DELETE FROM users WHERE id = $1", user_id)
    return result == "DELETE 1"


# reviews
async def create_review(
    db: Executor, user_id: int, content: str, rating: int | None = None
) -> dict[str, Any]:
    "Adds a review. The model results are filled in later."
    return _row(
        await db.fetchrow(
            f"""
            INSERT INTO reviews (user_id, content, rating)
            VALUES ($1, $2, $3)
            RETURNING {_REVIEW_COLUMNS}
            """,
            user_id,
            content,
            rating,
        )
    )


async def get_review(
    db: Executor, review_id: int, include_deleted: bool = False
) -> dict[str, Any] | None:
    return _row(
        await db.fetchrow(
            f"""
            SELECT {_REVIEW_COLUMNS} FROM reviews
            WHERE id = $1 AND ($2 OR NOT is_deleted)
            """,
            review_id,
            include_deleted,
        )
    )


async def list_reviews(
    db: Executor,
    user_id: int | None = None,
    topic: TopicLabel | None = None,
    sentiment: SentimentLabel | None = None,
    include_deleted: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    "Lists reviews, newest first. All filters are optional."
    return _rows(
        await db.fetch(
            f"""
            SELECT {_REVIEW_COLUMNS} FROM reviews
            WHERE ($1::bigint IS NULL OR user_id = $1)
              AND ($2::topic_label IS NULL OR topic = $2)
              AND ($3::sentiment_label IS NULL OR sentiment = $3)
              AND ($4 OR NOT is_deleted)
            ORDER BY created_at DESC, id DESC
            LIMIT $5 OFFSET $6
            """,
            user_id,
            topic,
            sentiment,
            include_deleted,
            limit,
            offset,
        )
    )


async def list_unanalyzed_reviews(db: Executor, limit: int = 100) -> list[dict[str, Any]]:
    "Reviews the model hasn't looked at yet, oldest first."
    return _rows(
        await db.fetch(
            f"""
            SELECT {_REVIEW_COLUMNS} FROM reviews
            WHERE model_version IS NULL AND NOT is_deleted
            ORDER BY created_at, id
            LIMIT $1
            """,
            limit,
        )
    )


async def soft_delete_review(db: Executor, review_id: int) -> bool:
    "Hides a review without deleting it."
    result = await db.execute(
        "UPDATE reviews SET is_deleted = true WHERE id = $1 AND NOT is_deleted", review_id
    )
    return result == "UPDATE 1"


async def restore_review(db: Executor, review_id: int) -> bool:
    result = await db.execute(
        "UPDATE reviews SET is_deleted = false WHERE id = $1 AND is_deleted", review_id
    )
    return result == "UPDATE 1"


# model results
async def save_review_analysis(
    db: Executor,
    review_id: int,
    topic: TopicLabel,
    sentiment: SentimentLabel,
    sentiment_score: float | Decimal,
    model_version: str,
    keywords: Iterable[tuple[str, float | Decimal]] = (),
) -> dict[str, Any] | None:
    "Saves the model's results and keywords for a review, all or nothing."
    keywords = list(keywords)

    async def _run(conn: asyncpg.Connection) -> dict[str, Any] | None:
        async with conn.transaction():
            review = await conn.fetchrow(
                f"""
                UPDATE reviews
                SET topic = $2, sentiment = $3, sentiment_score = $4, model_version = $5
                WHERE id = $1
                RETURNING {_REVIEW_COLUMNS}
                """,
                review_id,
                topic,
                sentiment,
                Decimal(str(sentiment_score)),
                model_version,
            )
            if review is None:
                return None
            await conn.execute("DELETE FROM review_keywords WHERE review_id = $1", review_id)
            if keywords:
                await conn.executemany(
                    "INSERT INTO review_keywords (review_id, term, weight) VALUES ($1, $2, $3)",
                    [(review_id, term, Decimal(str(weight))) for term, weight in keywords],
                )
            return dict(review)

    if isinstance(db, asyncpg.Pool):
        async with db.acquire() as conn:
            return await _run(conn)
    return await _run(db)


async def add_keywords(
    db: Executor, review_id: int, keywords: Iterable[tuple[str, float | Decimal]]
) -> None:
    "Adds keywords, or updates the weight if the keyword is already there."
    await db.executemany(
        """
        INSERT INTO review_keywords (review_id, term, weight) VALUES ($1, $2, $3)
        ON CONFLICT (review_id, term) DO UPDATE SET weight = EXCLUDED.weight
        """,
        [(review_id, term, Decimal(str(weight))) for term, weight in keywords],
    )


async def get_keywords(db: Executor, review_id: int) -> list[dict[str, Any]]:
    "Gets a review's keywords, highest weight first."
    return _rows(
        await db.fetch(
            """
            SELECT id, review_id, term, weight FROM review_keywords
            WHERE review_id = $1 ORDER BY weight DESC, term
            """,
            review_id,
        )
    )


# statistics (hidden reviews are skipped)
async def sentiment_counts(
    db: Executor, topic: TopicLabel | None = None
) -> dict[str, int]:
    "Counts reviews per sentiment."
    rows = await db.fetch(
        """
        SELECT s.label::text AS label, count(r.id) AS n
        FROM unnest(enum_range(NULL::sentiment_label)) AS s(label)
        LEFT JOIN reviews r
               ON r.sentiment = s.label AND NOT r.is_deleted
              AND ($1::topic_label IS NULL OR r.topic = $1)
        GROUP BY s.label ORDER BY s.label
        """,
        topic,
    )
    return {r["label"]: r["n"] for r in rows}


async def top_keywords(
    db: Executor, limit: int = 20, sentiment: SentimentLabel | None = None
) -> list[dict[str, Any]]:
    "Most common keywords across reviews."
    return _rows(
        await db.fetch(
            """
            SELECT k.term, count(*) AS review_count, sum(k.weight) AS total_weight
            FROM review_keywords k
            JOIN reviews r ON r.id = k.review_id
            WHERE NOT r.is_deleted
              AND ($2::sentiment_label IS NULL OR r.sentiment = $2)
            GROUP BY k.term
            ORDER BY review_count DESC, total_weight DESC, k.term
            LIMIT $1
            """,
            limit,
            sentiment,
        )
    )
