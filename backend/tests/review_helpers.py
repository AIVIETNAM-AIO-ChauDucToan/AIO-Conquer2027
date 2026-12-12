from decimal import Decimal

from backend.reviews.repository import PredictionAnalysis


async def save_prediction(
    repo,
    review_id,
    topic,
    sentiment,
    sentiment_score,
    model_version,
    keywords=(),
    *,
    model_name="test",
    variant="augmented",
    topic_score=None,
):
    saved = await repo.save_analyses(
        {
            review_id: PredictionAnalysis(
                model_name=model_name,
                model_version=model_version,
                variant=variant,
                topic=topic,
                sentiment=sentiment,
                sentiment_score=Decimal(str(sentiment_score)),
                topic_score=Decimal(str(topic_score)) if topic_score is not None else None,
                keywords=[(term, Decimal(str(weight))) for term, weight in keywords],
            )
        }
    )
    return saved.get(review_id)
