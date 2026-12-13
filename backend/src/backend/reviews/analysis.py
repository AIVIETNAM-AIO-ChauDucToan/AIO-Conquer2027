import logging
import os
from decimal import Decimal

from backend.core.exceptions import AppError
from backend.core.status_codes import AiStatus, SystemStatus
from backend.reviews.ai_client import AiClient
from backend.reviews.models import Review, ReviewAnalysis
from backend.reviews.repository import PredictionAnalysis, ReviewRepository
from backend.reviews.schemas import (
    MAX_ID,
    AiDatasetVariant,
    AiKeyword,
    AiPredictionResult,
    AnalyzeBatchRequest,
    AnalyzeBatchResult,
    AnalyzeReviewRequest,
    AnalyzeReviewResult,
)

logger = logging.getLogger(__name__)


def default_ai_model() -> str | None:
    value = os.environ.get("AI_DEFAULT_MODEL", "").strip()
    return value or None


def default_ai_variant() -> AiDatasetVariant:
    value = os.environ.get("AI_DEFAULT_VARIANT", "").strip()
    if value in ("augmented", "uit_vsfc"):
        return value  # type: ignore[return-value]
    return "augmented"


def resolve_model_name(
    requested: str | None, active_model: str | None, fallback_model: str | None = None
) -> str | None:
    for candidate in (requested, active_model, fallback_model):
        if candidate and candidate.strip():
            return candidate.strip()
    return default_ai_model()


def format_sentiment_score(score: float) -> Decimal:
    clamped = max(-1.0, min(1.0, score))
    return Decimal(f"{clamped:.4f}")


def prepare_keywords(keywords: list[AiKeyword]) -> list[tuple[str, Decimal]]:
    seen: set[str] = set()
    prepared: list[tuple[str, Decimal]] = []
    for item in keywords:
        term = item.term.strip()[:100]
        if not term or term in seen:
            continue
        seen.add(term)
        clamped = max(-99.999999, min(99.999999, item.weight))
        prepared.append((term, Decimal(f"{clamped:.6f}")))
    return prepared


def prepare_prediction(prediction: AiPredictionResult) -> PredictionAnalysis:
    return PredictionAnalysis(
        model_name=prediction.model_name,
        model_version=prediction.model_version,
        variant=prediction.variant,
        topic=prediction.topic.value,
        sentiment=prediction.sentiment.value,
        sentiment_score=format_sentiment_score(prediction.sentiment_score),
        topic_score=(
            Decimal(f"{prediction.topic_score:.4f}") if prediction.topic_score is not None else None
        ),
        keywords=prepare_keywords(prediction.keywords),
    )


async def analyze_single_review(
    review: Review,
    reviews: ReviewRepository,
    ai_client: AiClient,
    *,
    active_model: str | None,
    variant: AiDatasetVariant | None = None,
) -> ReviewAnalysis | None:
    """Analyze a newly created review inline, failing open if the AI service is unavailable."""
    model_name = resolve_model_name(None, active_model)
    if not ai_client.is_configured or model_name is None:
        return None

    try:
        prediction = await ai_client.predict(
            model_name,
            review.content,
            variant=variant or default_ai_variant(),
        )
    except AppError as exc:
        logger.warning(
            "Skipping inline AI analysis for review %s (%s): %s",
            review.id,
            exc.status.code,
            exc.message,
        )
        return None

    return (await reviews.save_analyses({review.id: prepare_prediction(prediction)})).get(review.id)


async def analyze_review_by_id(
    review_id: int,
    body: AnalyzeReviewRequest,
    reviews: ReviewRepository,
    ai_client: AiClient,
    *,
    active_model: str | None,
) -> AnalyzeReviewResult:
    """Analyze or re-analyze one active review by ID with the chosen or active AI model."""
    if not 0 < review_id <= MAX_ID:
        raise AppError(SystemStatus.NOT_FOUND)
    review = await reviews.get_by_id(review_id)
    if review is None:
        raise AppError(SystemStatus.NOT_FOUND)

    model_name = resolve_model_name(body.model_name, active_model)
    if model_name is None:
        raise AppError(
            AiStatus.MODEL_SLEEPING,
            "No active AI model is pre-warmed; pre-warm a model or pass model_name",
        )

    prediction = await ai_client.predict(
        model_name,
        review.content,
        variant=body.variant,
        top_k_keywords=body.top_k_keywords,
    )
    prepared = prepare_prediction(prediction)
    saved = (await reviews.save_analyses({review.id: prepared})).get(review.id)
    if saved is None:
        raise AppError(SystemStatus.NOT_FOUND)
    return AnalyzeReviewResult(
        review_id=review.id,
        model_name=prepared.model_name,
        variant=prediction.variant,
        model_version=prepared.model_version,
        topic=prediction.topic,
        sentiment=prediction.sentiment,
        sentiment_score=float(saved.sentiment_score),
        topic_score=float(saved.topic_score) if saved.topic_score is not None else None,
        sentiment_probabilities=prediction.sentiment_probabilities,
        topic_probabilities=prediction.topic_probabilities,
        keywords=[AiKeyword(term=term, weight=float(weight)) for term, weight in prepared.keywords],
    )


async def analyze_unanalyzed_reviews(
    body: AnalyzeBatchRequest,
    reviews: ReviewRepository,
    ai_client: AiClient,
    *,
    active_model: str | None,
) -> AnalyzeBatchResult:
    """Analyze selected `review_ids` or up to `body.limit` unanalyzed reviews in one batch."""
    if body.review_ids is not None:
        pending = await reviews.list_by_ids(list(dict.fromkeys(body.review_ids)))
    else:
        pending = await reviews.list_unanalyzed(limit=body.limit)
    model_name = resolve_model_name(body.model_name, active_model)
    if not pending:
        remaining = await reviews.count_unanalyzed() if body.review_ids is not None else 0
        return AnalyzeBatchResult(
            model_name=model_name,
            variant=body.variant,
            model_version=None,
            analyzed_count=0,
            remaining_unanalyzed=remaining,
        )

    if model_name is None:
        raise AppError(
            AiStatus.MODEL_SLEEPING,
            "No active AI model is pre-warmed; pre-warm a model or pass model_name",
        )

    predictions = await ai_client.predict_batch(
        model_name,
        [review.content for review in pending],
        variant=body.variant,
        top_k_keywords=body.top_k_keywords,
    )

    saved = await reviews.save_analyses(
        {
            review.id: prepare_prediction(prediction)
            for review, prediction in zip(pending, predictions, strict=True)
        },
        only_unanalyzed=body.review_ids is None,
    )

    remaining = await reviews.count_unanalyzed()
    return AnalyzeBatchResult(
        model_name=model_name,
        variant=body.variant,
        model_version=predictions[0].model_version if saved else None,
        analyzed_count=len(saved),
        remaining_unanalyzed=remaining,
    )
