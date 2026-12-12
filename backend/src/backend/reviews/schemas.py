from datetime import UTC, datetime
from typing import Literal

from pydantic import Field, field_validator

from backend.core.enums import SentimentLabel, TopicLabel
from backend.core.schemas import BaseRequest, BaseResponse
from backend.reviews.models import ModelRun, Review, ReviewAnalysis
from backend.reviews.modules import ReviewModule

MAX_ID = 2**63 - 1
AiDatasetVariant = Literal["augmented", "uit_vsfc"]
AiModelStatus = Literal["unloaded", "loaded"]
AiTaskName = Literal["sentiment", "topic"]
AiArtifactFormat = Literal["joblib", "torch"]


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
    def from_entity(
        cls, review: Review, username: str, analysis: ReviewAnalysis | None = None
    ) -> ReviewPublic:
        return cls(
            id=review.id,
            user_id=review.user_id,
            username=username,
            review_text=review.content,
            module_type=ReviewModule(review.module_type),
            timestamp=as_utc(review.created_at),
            sentiment=analysis.sentiment if analysis else None,
            topic=analysis.topic if analysis else None,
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


class AiKeyword(BaseResponse):
    term: str
    weight: float


class AiModelInfo(BaseResponse):
    model_name: str
    status: AiModelStatus
    device: str | None = None
    artifact_format: AiArtifactFormat = "joblib"
    variants: list[AiDatasetVariant]
    tasks: list[AiTaskName]
    model_version: str | None = None
    description: str = ""
    metrics: dict[str, dict[str, dict[str, float]]] | None = None
    pilot_metrics: dict[str, dict[str, dict[str, float]]] | None = None
    is_active: bool = False


class AiPrewarmRequest(BaseRequest):
    model_name: str = Field(min_length=1, max_length=64)


class AiPredictionResult(BaseResponse):
    model_name: str = Field(min_length=1, max_length=100)
    variant: AiDatasetVariant
    model_version: str = Field(max_length=50)
    topic: TopicLabel
    sentiment: SentimentLabel
    sentiment_score: float = Field(ge=-1.0, le=1.0)
    topic_score: float | None = Field(default=None, ge=0.0, le=1.0)
    sentiment_probabilities: dict[SentimentLabel, float]
    topic_probabilities: dict[TopicLabel, float]
    keywords: list[AiKeyword]


class ReviewLabelsUpdate(BaseRequest):
    sentiment: SentimentLabel
    topic: TopicLabel


class ReviewAnalysisDetail(BaseResponse):
    review_id: int
    source: Literal["legacy"] | None = Field(default=None, exclude_if=lambda value: value is None)
    topic: TopicLabel | None
    sentiment: SentimentLabel | None
    sentiment_score: float | None
    topic_score: float | None
    model_name: str | None
    model_version: str | None
    keywords: list[AiKeyword]


class ReviewTokenCount(BaseResponse):
    term: str
    review_count: int


class TopKeyword(ReviewTokenCount):
    total_weight: float


class UrgentReviewPublic(ReviewPublic):
    sentiment_score: float | None = None
    model_version: str | None = None

    @classmethod
    def from_entity(
        cls,
        review: Review,
        username: str,
        analysis: ReviewAnalysis | None = None,
        run: ModelRun | None = None,
    ) -> UrgentReviewPublic:
        base = ReviewPublic.from_entity(review, username, analysis)
        return cls(
            **base.model_dump(),
            sentiment_score=(
                float(analysis.sentiment_score)
                if analysis is not None and analysis.sentiment_score is not None
                else None
            ),
            model_version=run.model_version if run else None,
        )


class AnalyzeReviewRequest(BaseRequest):
    model_name: str | None = None
    variant: AiDatasetVariant = "augmented"
    top_k_keywords: int = Field(default=5, ge=0, le=20)


class AnalyzeReviewResult(BaseResponse):
    review_id: int
    model_name: str
    variant: AiDatasetVariant
    model_version: str
    topic: TopicLabel
    sentiment: SentimentLabel
    sentiment_score: float
    topic_score: float | None
    sentiment_probabilities: dict[SentimentLabel, float]
    topic_probabilities: dict[TopicLabel, float]
    keywords: list[AiKeyword]


class AnalyzeBatchRequest(BaseRequest):
    model_name: str | None = None
    variant: AiDatasetVariant = "augmented"
    limit: int = Field(default=100, ge=1, le=500)
    review_ids: list[int] | None = Field(default=None, min_length=1, max_length=500)
    top_k_keywords: int = Field(default=5, ge=0, le=20)

    @field_validator("review_ids")
    @classmethod
    def validate_review_ids(cls, values: list[int] | None) -> list[int] | None:
        if values is not None and any(not 0 < review_id <= MAX_ID for review_id in values):
            raise ValueError("Each review_id must be a positive 64-bit integer")
        return values


class AnalyzeBatchResult(BaseResponse):
    model_name: str | None
    variant: AiDatasetVariant
    model_version: str | None
    analyzed_count: int
    remaining_unanalyzed: int
