from typing import Literal

from pydantic import BaseModel, Field, field_validator

ModelStatus = Literal["unloaded", "loaded"]
DatasetVariant = Literal["augmented", "uit_vsfc"]
TaskName = Literal["sentiment", "topic"]
SentimentLabel = Literal["negative", "neutral", "positive"]
TopicLabel = Literal["lecturer", "curriculum", "facility", "others"]


def _validate_non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("text must not be blank")
    return value


class KeywordWeight(BaseModel):
    term: str
    weight: float


class ModelInfo(BaseModel):
    model_name: str
    status: ModelStatus
    device: str | None = None
    artifact_format: Literal["joblib", "torch"] = "joblib"
    variants: list[DatasetVariant]
    tasks: list[TaskName]
    model_version: str | None = None
    description: str = ""
    metrics: dict[str, dict[str, dict[str, float]]] | None = None
    pilot_metrics: dict[str, dict[str, dict[str, float]]] | None = None


class PrewarmRequest(BaseModel):
    model_name: str


class PredictRequest(BaseModel):
    model_name: str
    text: str
    variant: DatasetVariant = "augmented"
    top_k_keywords: int = Field(default=5, ge=0, le=20)

    @field_validator("text")
    @classmethod
    def check_text_not_blank(cls, value: str) -> str:
        return _validate_non_blank(value)


class PredictBatchRequest(BaseModel):
    model_name: str
    texts: list[str] = Field(min_length=1)
    variant: DatasetVariant = "augmented"
    top_k_keywords: int = Field(default=5, ge=0, le=20)

    @field_validator("texts")
    @classmethod
    def check_texts_not_blank(cls, values: list[str]) -> list[str]:
        return [_validate_non_blank(value) for value in values]


class PredictionResult(BaseModel):
    model_name: str
    variant: DatasetVariant
    model_version: str = Field(max_length=50)
    topic: TopicLabel
    topic_score: float = Field(ge=0.0, le=1.0)
    sentiment: SentimentLabel
    sentiment_score: float = Field(ge=-1.0, le=1.0)
    sentiment_probabilities: dict[SentimentLabel, float]
    topic_probabilities: dict[TopicLabel, float]
    keywords: list[KeywordWeight]
