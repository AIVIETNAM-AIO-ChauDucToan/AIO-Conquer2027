from datetime import UTC, datetime

from pydantic import field_validator

from backend.core.enums import SentimentLabel, TopicLabel
from backend.core.schemas import BaseRequest, BaseResponse
from backend.reviews.models import Review
from backend.reviews.modules import ReviewModule

MAX_ID = 2**63 - 1


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def valid_review_text(value: str) -> bool:
    return bool(value.strip()) and "\x00" not in value


class ReviewCreate(BaseRequest):
    review_text: str
    module_type: ReviewModule

    @field_validator("review_text")
    @classmethod
    def validate_review_text(cls, value: str) -> str:
        if not valid_review_text(value):
            raise ValueError("Enter nonblank review text without null characters")
        return value


class ReviewPublic(BaseResponse):
    id: int
    user_id: int
    username: str
    review_text: str
    module_type: ReviewModule
    timestamp: datetime
    sentiment: SentimentLabel | None
    topic: TopicLabel | None

    @classmethod
    def from_entity(cls, review: Review, username: str) -> ReviewPublic:
        return cls(
            id=review.id,
            user_id=review.user_id,
            username=username,
            review_text=review.content,
            module_type=ReviewModule(review.module_type),
            timestamp=as_utc(review.created_at),
            sentiment=review.sentiment,
            topic=review.topic,
        )


class ImportRow(BaseResponse):
    user_id: int
    review_text: str
    module_type: ReviewModule
    timestamp: datetime | None


class ImportPreview(BaseResponse):
    count: int
    rows: list[ImportRow]
    default_timestamp: datetime


class ImportResult(BaseResponse):
    count: int
    module_counts: dict[ReviewModule, int]
    unanalyzed_count: int
