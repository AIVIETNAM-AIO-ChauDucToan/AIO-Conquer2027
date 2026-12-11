from abc import abstractmethod
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from itertools import batched
from typing import TypedDict
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update

from backend.auth.models import User
from backend.core.enums import SentimentLabel
from backend.core.repository import (
    BaseRepository,
    DuplicateRecordError,
    SqlAlchemyRepository,
    savepoint,
)
from backend.reviews.models import ImportReceipt, Review, ReviewKeyword

Keywords = Iterable[tuple[str, Decimal | float]]


class KeywordTotal(TypedDict):
    term: str
    review_count: int
    total_weight: Decimal


class ReviewRepository(BaseRepository[Review, int]):
    @abstractmethod
    async def get_by_id(
        self, entity_id: int, *, include_deleted: bool = False
    ) -> Review | None: ...

    @abstractmethod
    async def list_filtered(
        self,
        user_id: int | None = None,
        topic: str | None = None,
        sentiment: str | None = None,
        include_deleted: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Review]: ...

    @abstractmethod
    async def list_unanalyzed(self, limit: int = 100) -> list[Review]: ...

    @abstractmethod
    async def list_by_ids(self, review_ids: list[int]) -> list[Review]: ...

    @abstractmethod
    async def count_unanalyzed(self) -> int: ...

    @abstractmethod
    async def soft_delete(self, review_id: int, *, user_id: int | None = None) -> bool: ...

    @abstractmethod
    async def restore(self, review_id: int) -> bool: ...

    @abstractmethod
    async def save_analysis(
        self,
        review_id: int,
        topic: str,
        sentiment: str,
        sentiment_score: float | Decimal,
        model_version: str,
        keywords: Keywords = (),
    ) -> Review | None: ...

    @abstractmethod
    async def update_labels(
        self, review_id: int, *, topic: str, sentiment: str
    ) -> Review | None: ...

    @abstractmethod
    async def sentiment_counts(self, topic: str | None = None) -> dict[str, int]: ...


class SqlAlchemyReviewRepository(SqlAlchemyRepository[Review, int], ReviewRepository):
    model = Review

    async def get_by_id(self, entity_id: int, *, include_deleted: bool = False) -> Review | None:
        stmt = select(Review).where(Review.id == entity_id)
        if not include_deleted:
            stmt = stmt.where(~Review.is_deleted)
        return await self.session.scalar(stmt)

    async def list_filtered(
        self, user_id=None, topic=None, sentiment=None, include_deleted=False, limit=100, offset=0
    ) -> list[Review]:
        stmt = select(Review)
        if not include_deleted:
            stmt = stmt.where(~Review.is_deleted)
        for column, value in (
            (Review.user_id, user_id),
            (Review.topic, topic),
            (Review.sentiment, sentiment),
        ):
            if value is not None:
                stmt = stmt.where(column == value)
        stmt = stmt.order_by(Review.created_at.desc(), Review.id.desc()).limit(limit).offset(offset)
        return list(await self.session.scalars(stmt))

    async def list_unanalyzed(self, limit=100) -> list[Review]:
        stmt = (
            select(Review)
            .where(~Review.is_deleted, Review.model_version.is_(None))
            .order_by(Review.created_at, Review.id)
            .limit(limit)
        )
        return list(await self.session.scalars(stmt))

    async def list_by_ids(self, review_ids: list[int]) -> list[Review]:
        if not review_ids:
            return []
        stmt = (
            select(Review)
            .where(~Review.is_deleted, Review.id.in_(review_ids))
            .order_by(Review.created_at, Review.id)
        )
        return list(await self.session.scalars(stmt))

    async def count_unanalyzed(self) -> int:
        stmt = select(func.count(Review.id)).where(
            ~Review.is_deleted, Review.model_version.is_(None)
        )
        return int(await self.session.scalar(stmt) or 0)

    async def list_active(
        self, *, user_id: int | None = None, module_type: str | None = None
    ) -> list[tuple[Review, str]]:
        stmt = select(Review, User.username).join(User).where(~Review.is_deleted)
        if user_id is not None:
            stmt = stmt.where(Review.user_id == user_id)
        if module_type is not None:
            stmt = stmt.where(Review.module_type == module_type)
        stmt = stmt.order_by(Review.created_at.desc(), Review.id.desc())
        return [(review, username) for review, username in await self.session.execute(stmt)]

    async def list_urgent(
        self,
        *,
        limit: int = 5,
        module_type: str | None = None,
        topic: str | None = None,
        since: datetime | None = None,
        query: str | None = None,
    ) -> list[tuple[Review, str]]:
        stmt = (
            select(Review, User.username)
            .join(User)
            .where(~Review.is_deleted, Review.sentiment == SentimentLabel.NEGATIVE.value)
        )
        if module_type is not None:
            stmt = stmt.where(Review.module_type == module_type)
        if topic is not None:
            stmt = stmt.where(Review.topic == topic)
        if since is not None:
            stmt = stmt.where(Review.created_at >= since)
        if query:
            stmt = stmt.where(Review.content.ilike(f"%{query}%"))
        stmt = stmt.order_by(
            Review.sentiment_score.asc().nulls_last(),
            Review.created_at.desc(),
            Review.id.desc(),
        ).limit(limit)
        return [(review, username) for review, username in await self.session.execute(stmt)]

    async def existing_author_ids(self, user_ids: set[int], *, lock: bool) -> set[int]:
        found = set()
        for batch in batched(sorted(user_ids), 10_000, strict=False):
            stmt = select(User.id).where(User.id.in_(batch)).order_by(User.id)
            if lock:
                # Keep the referenced users present until the enclosing import commits.
                stmt = stmt.with_for_update(read=True, key_share=True)
            found.update(await self.session.scalars(stmt))
        return found

    async def insert_bulk(self, rows: list[dict[str, object]]) -> list[int]:
        if not rows:
            return []
        inserted_ids: list[int] = []
        for batch in batched(rows, 1_000, strict=False):
            stmt = insert(Review).returning(Review.id)
            inserted_ids.extend(await self.session.scalars(stmt, list(batch)))
        return inserted_ids

    async def insert_keywords_bulk(self, rows: list[dict[str, object]]) -> None:
        if not rows:
            return
        for batch in batched(rows, 5_000, strict=False):
            await self.session.execute(insert(ReviewKeyword), list(batch))

    async def claim_import(
        self, admin_id: int, key: UUID, content_digest: str
    ) -> ImportReceipt | None:
        receipt = ImportReceipt(
            admin_id=admin_id, idempotency_key=key, content_digest=content_digest
        )
        try:
            # A matching uncommitted insert waits on the composite primary key.
            async with savepoint(self.session):
                self.session.add(receipt)
                await self.session.flush()
        except DuplicateRecordError:
            return None
        return receipt

    async def get_import_receipt(self, admin_id: int, key: UUID) -> ImportReceipt | None:
        return await self.session.get(ImportReceipt, (admin_id, key))

    async def _set_deleted(self, review_id: int, flag: bool, user_id: int | None = None) -> bool:
        stmt = (
            update(Review)
            .where(Review.id == review_id, Review.is_deleted != flag)
            .values(is_deleted=flag)
        )
        if user_id is not None:
            stmt = stmt.where(Review.user_id == user_id)
        return (await self.session.execute(stmt)).rowcount == 1

    async def soft_delete(self, review_id: int, *, user_id: int | None = None) -> bool:
        return await self._set_deleted(review_id, True, user_id)

    async def restore(self, review_id: int) -> bool:
        return await self._set_deleted(review_id, False)

    async def save_analysis(
        self, review_id, topic, sentiment, sentiment_score, model_version, keywords: Keywords = ()
    ) -> Review | None:
        async with savepoint(self.session):
            stmt = (
                update(Review)
                .where(Review.id == review_id)
                .values(
                    topic=topic,
                    sentiment=sentiment,
                    sentiment_score=Decimal(str(sentiment_score)),
                    model_version=model_version,
                )
            )
            if (await self.session.execute(stmt)).rowcount == 0:
                return None
            await self.session.execute(
                delete(ReviewKeyword).where(ReviewKeyword.review_id == review_id)
            )
            self.session.add_all(
                ReviewKeyword(review_id=review_id, term=term, weight=Decimal(str(weight)))
                for term, weight in keywords
            )
            await self.session.flush()
            review = await self.session.get(Review, review_id, populate_existing=True)
        return review

    async def get_active_with_username(self, review_id: int) -> tuple[Review, str] | None:
        stmt = (
            select(Review, User.username)
            .join(User)
            .where(Review.id == review_id, ~Review.is_deleted)
        )
        row = (await self.session.execute(stmt)).first()
        return (row[0], row[1]) if row is not None else None

    async def update_labels(self, review_id: int, *, topic: str, sentiment: str) -> Review | None:
        stmt = (
            update(Review)
            .where(Review.id == review_id, ~Review.is_deleted)
            .values(
                topic=topic,
                sentiment=sentiment,
                sentiment_score=None,
                model_version="manual",
            )
        )
        if (await self.session.execute(stmt)).rowcount == 0:
            return None
        await self.session.execute(
            delete(ReviewKeyword).where(ReviewKeyword.review_id == review_id)
        )
        await self.session.flush()
        return await self.session.get(Review, review_id, populate_existing=True)

    async def sentiment_counts(self, topic=None) -> dict[str, int]:
        stmt = (
            select(Review.sentiment, func.count(Review.id))
            .where(~Review.is_deleted, Review.sentiment.is_not(None))
            .group_by(Review.sentiment)
        )
        if topic is not None:
            stmt = stmt.where(Review.topic == topic)
        counts = {label.value: 0 for label in reversed(SentimentLabel)}
        counts.update((await self.session.execute(stmt)).all())
        return counts


class KeywordRepository(BaseRepository[ReviewKeyword, int]):
    @abstractmethod
    async def upsert_keywords(self, review_id: int, keywords: Keywords) -> None: ...

    @abstractmethod
    async def list_for_review(self, review_id: int) -> list[ReviewKeyword]: ...

    @abstractmethod
    async def top_keywords(
        self,
        limit: int = 20,
        sentiment: str | None = None,
        *,
        module_type: str | None = None,
        topic: str | None = None,
        since: datetime | None = None,
    ) -> list[KeywordTotal]: ...


class SqlAlchemyKeywordRepository(SqlAlchemyRepository[ReviewKeyword, int], KeywordRepository):
    model = ReviewKeyword

    async def upsert_keywords(self, review_id: int, keywords: Keywords) -> None:
        weights = dict(keywords)
        if not weights:
            return
        async with savepoint(self.session):
            # Serialize writers on the same parent before reading or inserting its terms.
            await self.session.execute(
                update(Review).where(Review.id == review_id).values(content=Review.content)
            )
            stmt = (
                select(ReviewKeyword)
                .where(ReviewKeyword.review_id == review_id, ReviewKeyword.term.in_(weights))
                .with_for_update()
            )
            existing = {row.term: row for row in await self.session.scalars(stmt)}
            for term, weight in weights.items():
                row = existing.get(term)
                if row is None:
                    row = ReviewKeyword(review_id=review_id, term=term)
                    self.session.add(row)
                row.weight = Decimal(str(weight))

    async def list_for_review(self, review_id: int) -> list[ReviewKeyword]:
        stmt = (
            select(ReviewKeyword)
            .where(ReviewKeyword.review_id == review_id)
            .order_by(ReviewKeyword.weight.desc(), ReviewKeyword.term)
        )
        return list(await self.session.scalars(stmt))

    async def top_keywords(
        self,
        limit=20,
        sentiment=None,
        *,
        module_type: str | None = None,
        topic: str | None = None,
        since: datetime | None = None,
    ) -> list[KeywordTotal]:
        count = func.count(ReviewKeyword.id)
        weight = func.sum(ReviewKeyword.weight)
        stmt = (
            select(ReviewKeyword.term, count, weight)
            .join(Review)
            .where(~Review.is_deleted)
            .group_by(ReviewKeyword.term)
            .order_by(count.desc(), weight.desc(), ReviewKeyword.term)
            .limit(limit)
        )
        if sentiment is not None:
            stmt = stmt.where(Review.sentiment == sentiment)
        if module_type is not None:
            stmt = stmt.where(Review.module_type == module_type)
        if topic is not None:
            stmt = stmt.where(Review.topic == topic)
        if since is not None:
            stmt = stmt.where(Review.created_at >= since)
        return [
            KeywordTotal(term=term, review_count=n, total_weight=w)
            for term, n, w in await self.session.execute(stmt)
        ]
