from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
)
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
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    is_deleted: Mapped[bool] = mapped_column(server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    topic: Mapped[str | None] = mapped_column(stored_enum("topic_label", TopicLabel))
    sentiment: Mapped[str | None] = mapped_column(stored_enum("sentiment_label", SentimentLabel))
    sentiment_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    model_version: Mapped[str | None] = mapped_column(String(50))

    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5"),
        CheckConstraint("sentiment_score BETWEEN -1 AND 1"),
        Index("reviews_user_id_idx", user_id),
        Index("reviews_created_at_idx", created_at.desc()),
        Index("reviews_seed_source_id_idx", seed_source_id, unique=True),
    )


class ReviewKeyword(Base):
    __tablename__ = "review_keywords"
    __table_args__ = (
        UniqueConstraint("review_id", "term"),
        Index("review_keywords_term_idx", "term"),
    )

    id: Mapped[int] = mapped_column(ID_TYPE, primary_key=True)
    review_id: Mapped[int] = mapped_column(ID_TYPE, ForeignKey("reviews.id", ondelete="CASCADE"))
    term: Mapped[str] = mapped_column(String(100))
    weight: Mapped[Decimal] = mapped_column(Numeric(8, 6))


class ImportReceipt(Base):
    __tablename__ = "review_import_receipts"

    admin_id: Mapped[int] = mapped_column(
        ID_TYPE, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    idempotency_key: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    content_digest: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict[str, object] | None] = mapped_column(JSON)
