import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from backend.auth.dependencies import require_admin, require_user
from backend.auth.schemas import UserPublic
from backend.core.db import AsyncSession, get_session
from backend.core.exceptions import AppError
from backend.core.schemas import ApiResponse, ErrorDetail, ErrorResponse
from backend.core.status_codes import AuthStatus, SystemStatus
from backend.reviews.imports import confirm_import, validate_import
from backend.reviews.models import Review
from backend.reviews.modules import ReviewModule
from backend.reviews.repository import SqlAlchemyReviewRepository
from backend.reviews.schemas import MAX_ID, ImportPreview, ImportResult, ReviewCreate, ReviewPublic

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
    user: UserPublic = Depends(require_user),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[ReviewPublic]:
    review = await reviews.save(
        Review(user_id=user.id, content=body.review_text, module_type=body.module_type)
    )
    return ApiResponse.from_status(
        SystemStatus.CREATED, ReviewPublic.from_entity(review, user.username)
    )


@router.get("/me")
async def own_reviews(
    user: UserPublic = Depends(require_user),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[list[ReviewPublic]]:
    rows = await reviews.list_active(user_id=user.id)
    return ApiResponse.from_status(
        SystemStatus.OK, [ReviewPublic.from_entity(review, username) for review, username in rows]
    )


@router.delete("/{review_id}", status_code=204, responses={404: {"model": ErrorResponse}})
async def delete_review(
    review_id: int,
    user: UserPublic = Depends(require_user),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> None:
    if not 0 < review_id <= MAX_ID or not await reviews.soft_delete(review_id, user_id=user.id):
        raise AppError(SystemStatus.NOT_FOUND)


@admin_router.get("/reviews", responses=VALIDATION_ERRORS)
async def admin_reviews(
    module_type: ReviewModule | None = None,
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
) -> ApiResponse[list[ReviewPublic]]:
    rows = await reviews.list_active(module_type=module_type)
    return ApiResponse.from_status(
        SystemStatus.OK, [ReviewPublic.from_entity(review, username) for review, username in rows]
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
    content: bytes = Depends(csv_content),
    admin: UserPublic = Depends(require_admin),
    reviews: SqlAlchemyReviewRepository = Depends(get_review_repository),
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
    )
    return ApiResponse.from_status(SystemStatus.OK, result)
