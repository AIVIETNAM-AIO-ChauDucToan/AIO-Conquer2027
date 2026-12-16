import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, Query, Request
from starlette.concurrency import run_in_threadpool

from backend.auth.dependencies import require_admin, require_user
from backend.auth.schemas import UserPublic
from backend.core.db import AsyncSession, get_session
from backend.core.enums import SentimentLabel, TopicLabel
from backend.core.exceptions import AppError
from backend.core.schemas import ApiResponse, ErrorDetail, ErrorResponse
from backend.core.status_codes import AiStatus, AuthStatus, SystemStatus
from backend.reviews.ai_client import AiClient
from backend.reviews.analysis import (
    analyze_review_by_id,
    analyze_single_review,
    analyze_unanalyzed_reviews,
)
from backend.reviews.imports import confirm_import, validate_import
from backend.reviews.models import AnalysisSource, Review
from backend.reviews.modules import ReviewModule
from backend.reviews.repository import SqlAlchemyKeywordRepository, SqlAlchemyReviewRepository
from backend.reviews.schemas import (
    MAX_ID,
    AiKeyword,
    AiModelInfo,
    AiPrewarmRequest,
    AnalyzeBatchRequest,
    AnalyzeBatchResult,
    AnalyzeReviewRequest,
    AnalyzeReviewResult,
    ImportPreview,
    ImportResult,
    ReviewAnalysisDetail,
    ReviewCreate,
    ReviewLabelsUpdate,
    ReviewPublic,
    ReviewTokenCount,
    TopKeyword,
    UrgentReviewPublic,
)
from backend.reviews.token_counts import count_review_tokens

PROTECTED_ERRORS = {
    AuthStatus.INVALID_TOKEN.http_status: {"model": ErrorResponse},
    AuthStatus.INSUFFICIENT_PERMISSIONS.http_status: {"model": ErrorResponse},
    SystemStatus.DATABASE_UNAVAILABLE.http_status: {"model": ErrorResponse},
}
VALIDATION_ERRORS = {SystemStatus.VALIDATION_ERROR.http_status: {"model": ErrorResponse}}
CSV_ERRORS = {
    **VALIDATION_ERRORS,
    SystemStatus.UNSUPPORTED_MEDIA_TYPE.http_status: {"model": ErrorResponse},
}
AI_ERRORS = {
    AiStatus.MODEL_NOT_FOUND.http_status: {"model": ErrorResponse},
    AiStatus.MODEL_NOT_LOADED.http_status: {"model": ErrorResponse},
    AiStatus.SERVICE_UNAVAILABLE.http_status: {"model": ErrorResponse},
}
CSV_BODY = {
    "requestBody": {
        "required": True,
        "content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}},
    }
}
IMPORT_DEFAULT_TIMESTAMP_HEADER = "Import-Default-Timestamp"
IMPORT_DEFAULT_TIMESTAMP_FORMAT = (
    "Use YYYY-MM-DDTHH:MM:SS with an optional decimal fraction of one to six digits "
    "and Z or a signed HH:MM offset."
)
# fromisoformat normalizes invalid offset minutes and truncates excess fractional digits.
IMPORT_DEFAULT_TIMESTAMP_PATTERN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)

router = APIRouter(prefix="/reviews", tags=["reviews"], responses=PROTECTED_ERRORS)
admin_router = APIRouter(
    prefix="/admin",
    tags=["admin feedback"],
    dependencies=[Depends(require_admin)],
    responses=PROTECTED_ERRORS,
)


def get_review_repository(
    session: AsyncSession = Depends(get_session, scope="function"),
) -> SqlAlchemyReviewRepository:
    return SqlAlchemyReviewRepository(session)


def get_keyword_repository(
    session: AsyncSession = Depends(get_session, scope="function"),
) -> SqlAlchemyKeywordRepository:
    return SqlAlchemyKeywordRepository(session)


def get_ai_client(request: Request) -> AiClient:
    return getattr(request.app.state, "ai_client", None) or AiClient.from_env()


async def csv_content(request: Request) -> bytes:
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "text/csv":
        raise AppError(SystemStatus.UNSUPPORTED_MEDIA_TYPE, "Upload the original file as text/csv")
    return await request.body()


def parse_import_default_timestamp(value: str | None) -> datetime | None:
    if value is None:
        return None
    if IMPORT_DEFAULT_TIMESTAMP_PATTERN.fullmatch(value):
        try:
            return datetime.fromisoformat(value).astimezone(UTC)
        except ValueError, OverflowError:
            pass
    raise AppError(
        SystemStatus.VALIDATION_ERROR,
        errors=[
            ErrorDetail(
                field=f"header.{IMPORT_DEFAULT_TIMESTAMP_HEADER}",
                type="invalid_value",
                message=IMPORT_DEFAULT_TIMESTAMP_FORMAT,
            )
        ],
    )


@router.post("", status_code=201, responses=VALIDATION_ERRORS)
async def create_review(
    body: ReviewCreate,
    request: Request,
    user: UserPublic = Depends(require_user),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
    ai_client: AiClient = Depends(get_ai_client),
) -> ApiResponse[ReviewPublic]:
    review = await reviews.save(
        Review(user_id=user.id, content=body.review_text, module_type=body.module_type)
    )
    analysis = await analyze_single_review(
        review,
        reviews,
        ai_client,
        active_model=getattr(request.app.state, "active_ai_model", None),
    )
    return ApiResponse.from_status(
        SystemStatus.CREATED, ReviewPublic.from_entity(review, user.username, analysis)
    )


@router.get("/me")
async def own_reviews(
    user: UserPublic = Depends(require_user),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[list[ReviewPublic]]:
    rows = await reviews.list_active(user_id=user.id)
    return ApiResponse.from_status(
        SystemStatus.OK, [ReviewPublic.from_entity(*row) for row in rows]
    )


@router.delete("/{review_id}", status_code=204, responses={404: {"model": ErrorResponse}})
async def delete_review(
    review_id: int,
    user: UserPublic = Depends(require_user),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> None:
    if not 0 < review_id <= MAX_ID or not await reviews.soft_delete(review_id, user_id=user.id):
        raise AppError(SystemStatus.NOT_FOUND)


def _since_days(days: int | None) -> datetime | None:
    if days is None:
        return None
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=days - 1
    )


@admin_router.get("/reviews", responses=VALIDATION_ERRORS)
async def admin_reviews(
    module_type: ReviewModule | None = None,
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[list[ReviewPublic]]:
    rows = await reviews.list_active(module_type=module_type)
    return ApiResponse.from_status(
        SystemStatus.OK, [ReviewPublic.from_entity(*row) for row in rows]
    )


@admin_router.get("/reviews/urgent", responses=VALIDATION_ERRORS)
async def admin_urgent_reviews(
    limit: int = Query(default=5, ge=1, le=50),
    module_type: ReviewModule | None = None,
    topic: TopicLabel | None = None,
    days: int | None = Query(default=None, ge=1, le=3650),
    query: str | None = None,
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[list[UrgentReviewPublic]]:
    rows = await reviews.list_urgent(
        limit=limit,
        module_type=module_type,
        topic=topic.value if topic else None,
        since=_since_days(days),
        query=query.strip() if query else None,
    )
    return ApiResponse.from_status(
        SystemStatus.OK,
        [UrgentReviewPublic.from_entity(*row) for row in rows],
    )


@admin_router.get("/keywords/top", responses=VALIDATION_ERRORS)
async def admin_top_keywords(
    limit: int = Query(default=5, ge=1, le=50),
    sentiment: SentimentLabel | None = None,
    module_type: ReviewModule | None = None,
    topic: TopicLabel | None = None,
    days: int | None = Query(default=None, ge=1, le=3650),
    keyword_repo: SqlAlchemyKeywordRepository = Depends(get_keyword_repository),
) -> ApiResponse[list[TopKeyword]]:
    rows = await keyword_repo.top_keywords(
        limit=limit,
        sentiment=sentiment.value if sentiment else None,
        module_type=module_type,
        topic=topic.value if topic else None,
        since=_since_days(days),
    )
    return ApiResponse.from_status(
        SystemStatus.OK,
        [
            TopKeyword(
                term=row["term"],
                review_count=row["review_count"],
                total_weight=float(row["total_weight"]),
            )
            for row in rows
        ],
    )


@admin_router.get("/keywords/negative-review-counts", responses=VALIDATION_ERRORS)
async def admin_negative_review_token_counts(
    limit: int = Query(default=5, ge=1, le=50),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[list[ReviewTokenCount]]:
    texts = await reviews.list_negative_review_texts()
    rows = await run_in_threadpool(count_review_tokens, texts, limit)
    return ApiResponse.from_status(SystemStatus.OK, rows)


@admin_router.patch(
    "/reviews/{review_id}",
    responses={
        **VALIDATION_ERRORS,
        SystemStatus.NOT_FOUND.http_status: {"model": ErrorResponse},
    },
)
async def update_review_labels(
    review_id: int,
    body: ReviewLabelsUpdate,
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[ReviewPublic]:
    if not 0 < review_id <= MAX_ID:
        raise AppError(SystemStatus.NOT_FOUND)
    updated = await reviews.update_labels(
        review_id,
        topic=body.topic.value,
        sentiment=body.sentiment.value,
    )
    if not updated:
        raise AppError(SystemStatus.NOT_FOUND)
    pair = await reviews.get_active_with_username(review_id)
    if pair is None:
        raise AppError(SystemStatus.NOT_FOUND)
    return ApiResponse.from_status(SystemStatus.OK, ReviewPublic.from_entity(*pair))


@admin_router.get(
    "/reviews/{review_id}/analysis",
    responses={SystemStatus.NOT_FOUND.http_status: {"model": ErrorResponse}},
)
async def get_review_analysis(
    review_id: int,
    keyword_repo: SqlAlchemyKeywordRepository = Depends(get_keyword_repository),
) -> ApiResponse[ReviewAnalysisDetail]:
    if not 0 < review_id <= MAX_ID:
        raise AppError(SystemStatus.NOT_FOUND)
    detail = await keyword_repo.get_review_analysis(review_id)
    if detail is None:
        raise AppError(SystemStatus.NOT_FOUND)
    analysis, run, keywords = detail
    return ApiResponse.from_status(
        SystemStatus.OK,
        ReviewAnalysisDetail(
            review_id=review_id,
            source="legacy" if analysis and analysis.source == AnalysisSource.LEGACY else None,
            topic=analysis.topic if analysis else None,
            sentiment=analysis.sentiment if analysis else None,
            sentiment_score=(
                float(analysis.sentiment_score)
                if analysis is not None and analysis.sentiment_score is not None
                else None
            ),
            topic_score=(
                float(analysis.topic_score)
                if analysis is not None and analysis.topic_score is not None
                else None
            ),
            model_name=run.model_name if run else None,
            model_version=run.model_version if run else None,
            keywords=[AiKeyword(term=k.term, weight=float(k.tfidf_weight)) for k in keywords],
        ),
    )


@admin_router.post("/imports/preview", responses=CSV_ERRORS, openapi_extra=CSV_BODY)
async def preview(
    content: bytes = Depends(csv_content),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[ImportPreview]:
    rows = await validate_import(content, reviews, confirm=False)
    return ApiResponse.from_status(
        SystemStatus.OK,
        ImportPreview(count=len(rows), rows=rows[:50], default_timestamp=datetime.now(UTC)),
    )


@admin_router.post(
    "/imports/confirm",
    responses={**CSV_ERRORS, SystemStatus.CONFLICT.http_status: {"model": ErrorResponse}},
    openapi_extra=CSV_BODY,
)
async def confirm(
    request: Request,
    content: bytes = Depends(csv_content),
    admin: UserPublic = Depends(require_admin),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
    ai_client: AiClient = Depends(get_ai_client),
    idempotency_key: UUID | None = Header(default=None, alias="Idempotency-Key"),
    default_timestamp: str | None = Header(
        default=None,
        alias=IMPORT_DEFAULT_TIMESTAMP_HEADER,
        description=f"{IMPORT_DEFAULT_TIMESTAMP_FORMAT} Applies to blank CSV values.",
    ),
) -> ApiResponse[ImportResult]:
    result = await confirm_import(
        content,
        reviews,
        admin_id=admin.id,
        idempotency_key=idempotency_key,
        default_timestamp=parse_import_default_timestamp(default_timestamp),
        ai_client=ai_client,
        active_model=getattr(request.app.state, "active_ai_model", None),
    )
    return ApiResponse.from_status(SystemStatus.OK, result)


@admin_router.post(
    "/reviews/analyze",
    responses={**VALIDATION_ERRORS, **AI_ERRORS},
)
async def analyze_reviews_batch(
    request: Request,
    body: AnalyzeBatchRequest = Body(default_factory=AnalyzeBatchRequest),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
    ai_client: AiClient = Depends(get_ai_client),
) -> ApiResponse[AnalyzeBatchResult]:
    result = await analyze_unanalyzed_reviews(
        body,
        reviews,
        ai_client,
        active_model=getattr(request.app.state, "active_ai_model", None),
    )
    return ApiResponse.from_status(SystemStatus.OK, result)


@admin_router.post(
    "/reviews/{review_id}/analyze",
    responses={
        **VALIDATION_ERRORS,
        **AI_ERRORS,
        SystemStatus.NOT_FOUND.http_status: {"model": ErrorResponse},
    },
)
async def analyze_single_admin_review(
    review_id: int,
    request: Request,
    body: AnalyzeReviewRequest = Body(default_factory=AnalyzeReviewRequest),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
    ai_client: AiClient = Depends(get_ai_client),
) -> ApiResponse[AnalyzeReviewResult]:
    result = await analyze_review_by_id(
        review_id,
        body,
        reviews,
        ai_client,
        active_model=getattr(request.app.state, "active_ai_model", None),
    )
    return ApiResponse.from_status(SystemStatus.OK, result)


@admin_router.get("/ai/models", responses=AI_ERRORS)
async def list_ai_models(
    request: Request,
    ai_client: AiClient = Depends(get_ai_client),
) -> ApiResponse[list[AiModelInfo]]:
    active_model = getattr(request.app.state, "active_ai_model", None)
    models = await ai_client.list_models()
    annotated = [
        model.model_copy(update={"is_active": model.model_name == active_model}) for model in models
    ]
    return ApiResponse.from_status(SystemStatus.OK, annotated)


@admin_router.get("/ai/models/{model_name}", responses=AI_ERRORS)
async def get_ai_model(
    model_name: str,
    request: Request,
    ai_client: AiClient = Depends(get_ai_client),
) -> ApiResponse[AiModelInfo]:
    active_model = getattr(request.app.state, "active_ai_model", None)
    info = await ai_client.get_model(model_name)
    return ApiResponse.from_status(
        SystemStatus.OK,
        info.model_copy(update={"is_active": info.model_name == active_model}),
    )


@admin_router.post("/ai/prewarm", responses={**VALIDATION_ERRORS, **AI_ERRORS})
async def prewarm_ai_model(
    body: AiPrewarmRequest,
    request: Request,
    ai_client: AiClient = Depends(get_ai_client),
) -> ApiResponse[AiModelInfo]:
    info = await ai_client.prewarm(body.model_name)
    request.app.state.active_ai_model = info.model_name
    return ApiResponse.from_status(
        SystemStatus.OK,
        info.model_copy(update={"is_active": True}),
    )


@admin_router.delete("/ai/models/{model_name}", responses=AI_ERRORS)
async def unload_ai_model(
    model_name: str,
    request: Request,
    ai_client: AiClient = Depends(get_ai_client),
) -> ApiResponse[AiModelInfo]:
    info = await ai_client.unload(model_name)
    if getattr(request.app.state, "active_ai_model", None) == info.model_name:
        request.app.state.active_ai_model = None
    return ApiResponse.from_status(
        SystemStatus.OK,
        info.model_copy(update={"is_active": False}),
    )
