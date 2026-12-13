from abc import abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from itertools import batched
from typing import TypedDict
from uuid import UUID

from sqlalchemy import and_, delete, func, insert, or_, select, tuple_, type_coerce, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import aliased

from backend.auth.models import User
from backend.core.enums import SentimentLabel
from backend.core.repository import (
    BaseRepository,
    DuplicateRecordError,
    SqlAlchemyRepository,
    savepoint,
)
from backend.reviews.models import (
    AnalysisSource,
    ImportReceipt,
    ModelRun,
    Review,
    ReviewAnalysis,
    ReviewKeyword,
)


@dataclass(frozen=True)
class PredictionAnalysis:
    model_name: str
    model_version: str
    variant: str
    topic: str
    sentiment: str
    sentiment_score: Decimal
    topic_score: Decimal | None = None
    keywords: Iterable[tuple[str, Decimal]] = ()


candidate = aliased(ReviewAnalysis)
latest_analysis_id = (
    select(candidate.id)
    .where(candidate.review_id == Review.id)
    .order_by(candidate.created_at.desc(), candidate.id.desc())
    .limit(1)
    .correlate(Review)
    .scalar_subquery()
)
pending_analysis = or_(ReviewAnalysis.id.is_(None), ReviewAnalysis.source == AnalysisSource.LEGACY)
latest_model_match = and_(
    ModelRun.id == ReviewAnalysis.run_id, ReviewAnalysis.source == AnalysisSource.AI
)
latest_keyword_match = and_(
    ReviewKeyword.review_id == Review.id, ReviewKeyword.run_id == ReviewAnalysis.run_id
)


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
    async def save_analyses(
        self, predictions: dict[int, PredictionAnalysis], *, only_unanalyzed: bool = False
    ) -> dict[int, ReviewAnalysis]: ...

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
        stmt = select(Review).outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
        if not include_deleted:
            stmt = stmt.where(~Review.is_deleted)
        for column, value in (
            (Review.user_id, user_id),
            (ReviewAnalysis.topic, topic),
            (ReviewAnalysis.sentiment, sentiment),
        ):
            if value is not None:
                stmt = stmt.where(column == value)
        stmt = stmt.order_by(Review.created_at.desc(), Review.id.desc()).limit(limit).offset(offset)
        return list(await self.session.scalars(stmt))

    async def list_unanalyzed(self, limit=100) -> list[Review]:
        stmt = (
            select(Review)
            .outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .where(~Review.is_deleted, pending_analysis)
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
        stmt = (
            select(func.count(Review.id))
            .select_from(Review)
            .outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .where(~Review.is_deleted, pending_analysis)
        )
        return int(await self.session.scalar(stmt) or 0)

    async def list_active(
        self, *, user_id: int | None = None, module_type: str | None = None
    ) -> list[tuple[Review, str, ReviewAnalysis | None]]:
        stmt = (
            select(Review, User.username, ReviewAnalysis)
            .join(User)
            .outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .where(~Review.is_deleted)
        )
        if user_id is not None:
            stmt = stmt.where(Review.user_id == user_id)
        if module_type is not None:
            stmt = stmt.where(Review.module_type == module_type)
        stmt = stmt.order_by(Review.created_at.desc(), Review.id.desc())
        return list((await self.session.execute(stmt)).tuples())

    async def list_urgent(
        self,
        *,
        limit: int = 5,
        module_type: str | None = None,
        topic: str | None = None,
        since: datetime | None = None,
        query: str | None = None,
    ) -> list[tuple[Review, str, ReviewAnalysis, ModelRun | None]]:
        stmt = (
            select(Review, User.username, ReviewAnalysis, ModelRun)
            .join(User)
            .join(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .outerjoin(ModelRun, latest_model_match)
            .where(~Review.is_deleted, ReviewAnalysis.sentiment == SentimentLabel.NEGATIVE.value)
        )
        if module_type is not None:
            stmt = stmt.where(Review.module_type == module_type)
        if topic is not None:
            stmt = stmt.where(ReviewAnalysis.topic == topic)
        if since is not None:
            stmt = stmt.where(Review.created_at >= since)
        if query:
            stmt = stmt.where(Review.content.ilike(f"%{query}%"))
        stmt = stmt.order_by(
            ReviewAnalysis.sentiment_score.asc().nulls_last(),
            Review.created_at.desc(),
            Review.id.desc(),
        ).limit(limit)
        return list((await self.session.execute(stmt)).tuples())

    async def list_negative_review_texts(self) -> list[str]:
        stmt = (
            select(Review.content)
            .join(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .where(~Review.is_deleted, ReviewAnalysis.sentiment == SentimentLabel.NEGATIVE.value)
        )
        return list(await self.session.scalars(stmt))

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
            stmt = insert(Review).returning(Review.id, sort_by_parameter_order=True)
            inserted_ids.extend(await self.session.scalars(stmt, list(batch)))
        return inserted_ids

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

    async def _lock_active_reviews(
        self, review_ids: Iterable[int], *, only_unanalyzed: bool = False
    ) -> list[int]:
        result = []
        for batch in batched(sorted(review_ids), 1_000, strict=False):
            stmt = (
                select(Review.id)
                .where(Review.id.in_(batch), ~Review.is_deleted)
                .order_by(Review.id)
                .with_for_update()
            )
            locked = list(await self.session.scalars(stmt))
            if only_unanalyzed and locked:
                # At READ COMMITTED, see analyses committed while waiting for a review lock.
                pending = (
                    select(Review.id)
                    .outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
                    .where(Review.id.in_(locked), pending_analysis)
                )
                locked = list(await self.session.scalars(pending))
            result.extend(locked)
        return result

    async def _resolve_model_run(self, name: str, version: str, variant: str) -> int:
        parameters = {"model_version": version, "variant": variant}
        value = type_coerce(parameters, ModelRun.parameters.type)
        if self.session.get_bind().dialect.name == "postgresql":
            dialect_insert = postgres_insert
        else:
            dialect_insert = sqlite_insert
            # Match SQLite's compact JSON representation used by the legacy migration.
            value = func.json(value)
        stmt = (
            dialect_insert(ModelRun)
            .values(model_name=name, parameters=value)
            .on_conflict_do_nothing(index_elements=[ModelRun.model_name, ModelRun.parameters])
            .returning(ModelRun.id)
        )
        run_id = await self.session.scalar(stmt)
        if run_id is not None:
            return run_id
        existing = select(ModelRun.id).where(
            ModelRun.model_name == name, ModelRun.parameters == value
        )
        return (await self.session.scalars(existing)).one()

    async def save_analyses(
        self, predictions: dict[int, PredictionAnalysis], *, only_unanalyzed: bool = False
    ) -> dict[int, ReviewAnalysis]:
        if not predictions:
            return {}
        async with savepoint(self.session):
            # Serialize changes to each review, including keyword replacement and soft deletion.
            review_ids = await self._lock_active_reviews(
                predictions, only_unanalyzed=only_unanalyzed
            )
            if not review_ids:
                return {}

            configs = {}
            for review_id in review_ids:
                pred = predictions[review_id]
                configs[review_id] = (pred.model_name, pred.model_version, pred.variant)
            runs = {
                config: await self._resolve_model_run(*config)
                for config in sorted(set(configs.values()))
            }
            created_at = datetime.now(UTC)
            analysis_rows = []
            keyword_rows = []
            review_runs = []
            for review_id in review_ids:
                pred = predictions[review_id]
                run_id = runs[configs[review_id]]
                review_runs.append((review_id, run_id))
                analysis_rows.append(
                    {
                        "review_id": review_id,
                        "run_id": run_id,
                        "source": AnalysisSource.AI,
                        "topic": pred.topic,
                        "sentiment": pred.sentiment,
                        "sentiment_score": pred.sentiment_score,
                        "topic_score": pred.topic_score,
                        "created_at": created_at,
                    }
                )
                keyword_rows.extend(
                    {"review_id": review_id, "run_id": run_id, "term": term, "tfidf_weight": weight}
                    for term, weight in pred.keywords
                )
            saved = await self.session.scalars(
                insert(ReviewAnalysis).returning(ReviewAnalysis), analysis_rows
            )
            for batch in batched(review_runs, 500, strict=False):
                await self.session.execute(
                    delete(ReviewKeyword).where(
                        tuple_(ReviewKeyword.review_id, ReviewKeyword.run_id).in_(batch)
                    )
                )
            for batch in batched(keyword_rows, 5_000, strict=False):
                await self.session.execute(insert(ReviewKeyword), list(batch))
            return {analysis.review_id: analysis for analysis in saved}

    async def get_active_with_username(
        self, review_id: int
    ) -> tuple[Review, str, ReviewAnalysis | None] | None:
        stmt = (
            select(Review, User.username, ReviewAnalysis)
            .join(User)
            .outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .where(Review.id == review_id, ~Review.is_deleted)
        )
        return (await self.session.execute(stmt)).tuples().one_or_none()

    async def update_labels(self, review_id: int, *, topic: str, sentiment: str) -> bool:
        if not await self._lock_active_reviews([review_id]):
            return False
        self.session.add(
            ReviewAnalysis(
                review_id=review_id,
                source=AnalysisSource.MANUAL,
                topic=topic,
                sentiment=sentiment,
                created_at=datetime.now(UTC),
            )
        )
        await self.session.flush()
        return True

    async def sentiment_counts(self, topic=None) -> dict[str, int]:
        stmt = (
            select(ReviewAnalysis.sentiment, func.count(Review.id))
            .select_from(Review)
            .join(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .where(~Review.is_deleted, ReviewAnalysis.sentiment.is_not(None))
            .group_by(ReviewAnalysis.sentiment)
        )
        if topic is not None:
            stmt = stmt.where(ReviewAnalysis.topic == topic)
        counts = {label.value: 0 for label in reversed(SentimentLabel)}
        counts.update((await self.session.execute(stmt)).all())
        return counts


class KeywordRepository(BaseRepository[ReviewKeyword, int]):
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

    async def get_review_analysis(
        self, review_id: int
    ) -> tuple[ReviewAnalysis | None, ModelRun | None, list[ReviewKeyword]] | None:
        stmt = (
            select(ReviewAnalysis, ModelRun, ReviewKeyword)
            .select_from(Review)
            .outerjoin(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .outerjoin(ModelRun, latest_model_match)
            .outerjoin(ReviewKeyword, latest_keyword_match)
            .where(Review.id == review_id, ~Review.is_deleted)
            .order_by(ReviewKeyword.tfidf_weight.desc(), ReviewKeyword.term)
        )
        rows = (await self.session.execute(stmt)).all()
        if not rows:
            return None
        analysis, run, _ = rows[0]
        return analysis, run, [keyword for _, _, keyword in rows if keyword is not None]

    async def list_for_review(self, review_id: int) -> list[ReviewKeyword]:
        detail = await self.get_review_analysis(review_id)
        return detail[2] if detail else []

    async def top_keywords(
        self,
        limit=20,
        sentiment=None,
        *,
        module_type: str | None = None,
        topic: str | None = None,
        since: datetime | None = None,
    ) -> list[KeywordTotal]:
        count = func.count(func.distinct(ReviewKeyword.review_id))
        weight = func.sum(ReviewKeyword.tfidf_weight)
        stmt = (
            select(ReviewKeyword.term, count, weight)
            .select_from(Review)
            .join(ReviewAnalysis, ReviewAnalysis.id == latest_analysis_id)
            .join(ReviewKeyword, latest_keyword_match)
            .where(~Review.is_deleted, ReviewAnalysis.source == AnalysisSource.AI)
            .group_by(ReviewKeyword.term)
            .order_by(count.desc(), weight.desc(), ReviewKeyword.term)
            .limit(limit)
        )
        if sentiment is not None:
            stmt = stmt.where(ReviewAnalysis.sentiment == sentiment)
        if module_type is not None:
            stmt = stmt.where(Review.module_type == module_type)
        if topic is not None:
            stmt = stmt.where(ReviewAnalysis.topic == topic)
        if since is not None:
            stmt = stmt.where(Review.created_at >= since)
        return [
            KeywordTotal(term=term, review_count=n, total_weight=w)
            for term, n, w in await self.session.execute(stmt)
        ]
