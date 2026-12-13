from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import ID_TYPE, Base, stored_enum
from backend.core.enums import SentimentLabel, TopicLabel


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    user_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("users.id", ondelete="CASCADE"))
    content: Mapped[str] = mapped_column(Text)
    module_type: Mapped[str] = mapped_column(String(7), server_default="General")
    seed_source_id: Mapped[str | None] = mapped_column(String(64))
    is_deleted: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("reviews_user_id_idx", user_id),
        Index("reviews_created_at_idx", created_at.desc()),
        Index("reviews_seed_source_id_idx", seed_source_id, unique=True),
    )


class ModelRun(Base):
    __tablename__ = "model_runs"
    __table_args__ = (UniqueConstraint("model_name", "parameters", name="model_runs_config_key"),)

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    model_name: Mapped[str] = mapped_column(String(100))
    parameters: Mapped[dict[str, str] | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")
    )
    accuracy: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def model_version(self) -> str | None:
        return (self.parameters or {}).get("model_version")


class AnalysisSource(StrEnum):
    AI = "ai"
    MANUAL = "manual"
    LEGACY = "legacy"


class ReviewAnalysis(Base):
    __tablename__ = "review_analysis"

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    review_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("reviews.id", ondelete="CASCADE"))
    run_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("model_runs.id", ondelete="SET NULL")
    )
    # Retains imported manual keywords for schema rollback.
    rollback_keyword_run_id: Mapped[int | None] = mapped_column(
        ID_TYPE, ForeignKey("model_runs.id", ondelete="SET NULL")
    )
    source: Mapped[str] = mapped_column(String(6))
    sentiment: Mapped[str | None] = mapped_column(stored_enum("sentiment_label", SentimentLabel))
    sentiment_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    topic: Mapped[str | None] = mapped_column(stored_enum("topic_label", TopicLabel))
    topic_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "source IN ('ai', 'manual', 'legacy')", name="review_analysis_source_check"
        ),
        CheckConstraint(
            "source <> 'manual' OR "
            "(run_id IS NULL AND sentiment_score IS NULL AND topic_score IS NULL)",
            name="review_analysis_manual_fields_check",
        ),
        CheckConstraint(
            "rollback_keyword_run_id IS NULL OR source = 'manual'",
            name="review_analysis_rollback_keyword_run_check",
        ),
        CheckConstraint(
            "sentiment_score BETWEEN -1 AND 1", name="review_analysis_sentiment_score_check"
        ),
        CheckConstraint("topic_score BETWEEN 0 AND 1", name="review_analysis_topic_score_check"),
        Index("review_analysis_latest_idx", review_id, created_at.desc(), id.desc()),
    )


class ReviewKeyword(Base):
    __tablename__ = "review_keywords"
    __table_args__ = (
        UniqueConstraint("review_id", "run_id", "term", name="review_keywords_run_term_key"),
        Index("review_keywords_term_idx", "term"),
    )

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    review_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("reviews.id", ondelete="CASCADE"))
    run_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("model_runs.id", ondelete="CASCADE"))
    term: Mapped[str] = mapped_column(String(100))
    tfidf_weight: Mapped[Decimal] = mapped_column(Numeric(8, 6))


class ImportReceipt(Base):
    __tablename__ = "review_import_receipts"

    admin_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    idempotency_key: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    content_digest: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, object] | None] = mapped_column(JSON)
