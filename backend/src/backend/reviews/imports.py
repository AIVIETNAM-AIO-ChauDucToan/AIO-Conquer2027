import csv
import logging
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from io import StringIO
from itertools import batched
from uuid import UUID

from backend.core.exceptions import AppError
from backend.core.schemas import ErrorDetail
from backend.core.status_codes import SystemStatus
from backend.reviews.ai_client import AiClient
from backend.reviews.analysis import (
    default_ai_variant,
    format_sentiment_score,
    prepare_keywords,
    resolve_model_name,
)
from backend.reviews.modules import ReviewModule
from backend.reviews.repository import SqlAlchemyReviewRepository
from backend.reviews.schemas import (
    MAX_ID,
    AiPredictionResult,
    ImportResult,
    ImportRow,
    as_utc,
    valid_review_text,
)

REQUIRED_HEADERS = ("user_id", "review_text", "module_type", "timestamp")
IMPORT_AI_BATCH_SIZE = 200
logger = logging.getLogger(__name__)


def _invalid_csv(errors: list[ErrorDetail]) -> AppError:
    return AppError(
        SystemStatus.VALIDATION_ERROR,
        message="Correct the CSV errors and upload the file again",
        errors=errors,
    )


def _row_error(line: int, field: str, message: str) -> ErrorDetail:
    return ErrorDetail(field=f"row.{line}.{field}", type="invalid_value", message=message)


def _parse_row(raw: dict[str, str], line: int, errors: list[ErrorDetail]) -> ImportRow | None:
    initial_errors = len(errors)
    user_id = 0
    value = raw["user_id"].strip()
    if value.isascii() and value.isdecimal() and len(value) <= 19:
        user_id = int(value)
    if not 0 < user_id <= MAX_ID:
        errors.append(_row_error(line, "user_id", "Enter a positive integer user ID"))

    text = raw["review_text"]
    if not valid_review_text(text):
        errors.append(
            _row_error(line, "review_text", "Enter nonblank review text without null characters")
        )

    module = raw["module_type"].strip() or ReviewModule.GENERAL
    if module not in ReviewModule:
        errors.append(_row_error(line, "module_type", "Choose General or a module from M01 to M10"))

    timestamp = None
    value = raw["timestamp"].strip()
    if value:
        try:
            timestamp = as_utc(datetime.fromisoformat(value))
        except ValueError, OverflowError:
            errors.append(_row_error(line, "timestamp", "Enter an ISO 8601 timestamp"))

    if len(errors) != initial_errors:
        return None
    return ImportRow(
        user_id=user_id, review_text=text, module_type=ReviewModule(module), timestamp=timestamp
    )


def _parse_csv(content: bytes) -> tuple[list[tuple[int, ImportRow]], list[ErrorDetail]]:
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise _invalid_csv(
            [ErrorDetail(field="file", type="invalid_encoding", message="Save the CSV as UTF-8")]
        ) from None
    reader = csv.reader(StringIO(decoded, newline=""), strict=True)
    try:
        headers = next(reader, [])
    except csv.Error:
        raise _invalid_csv(
            [ErrorDetail(field="header", type="malformed_csv", message="Invalid CSV header row")]
        ) from None
    headers = [header.strip() for header in headers]
    errors = [
        ErrorDetail(field=f"header.{name}", type="missing_header", message=f"Add the {name} column")
        for name in REQUIRED_HEADERS
        if name not in headers
    ]
    if len(set(headers)) != len(headers):
        errors.append(
            ErrorDetail(field="header", type="duplicate_header", message="Use unique column names")
        )
    if errors:
        raise _invalid_csv(errors)

    rows = []
    while True:
        line = reader.line_num + 1
        try:
            fields = next(reader, None)
        except csv.Error:
            errors.append(_row_error(line, "columns", "Correct the CSV quoting or field length"))
            break
        if fields is None:
            break
        if not fields:
            continue
        if len(fields) != len(headers):
            errors.append(_row_error(line, "columns", "Match the number of columns in the header"))
            continue
        parsed = _parse_row(dict(zip(headers, fields, strict=True)), line, errors)
        if parsed is not None:
            rows.append((line, parsed))

    if not rows and not errors:
        errors.append(
            ErrorDetail(field="file", type="empty_import", message="Include at least one review")
        )
    return rows, errors


async def validate_import(
    content: bytes, reviews: SqlAlchemyReviewRepository, *, confirm: bool
) -> list[ImportRow]:
    rows, errors = _parse_csv(content)
    known_users = await reviews.existing_author_ids(
        {row.user_id for _, row in rows}, lock=confirm and not errors
    )
    for line, row in rows:
        if row.user_id not in known_users:
            errors.append(_row_error(line, "user_id", "Choose an existing user ID"))
    if errors:
        raise _invalid_csv(errors)
    return [row for _, row in rows]


async def _save_import(
    content: bytes,
    reviews: SqlAlchemyReviewRepository,
    default_timestamp: datetime | None,
    *,
    ai_client: AiClient | None = None,
    active_model: str | None = None,
) -> ImportResult:
    rows = await validate_import(content, reviews, confirm=True)
    fallback_timestamp = default_timestamp or datetime.now(UTC)
    model_name = (
        resolve_model_name(None, active_model)
        if ai_client is not None and ai_client.is_configured
        else None
    )
    predictions_by_index: dict[int, AiPredictionResult] = {}
    if model_name is not None:
        variant = default_ai_variant()
        offset = 0
        for chunk in batched(rows, IMPORT_AI_BATCH_SIZE, strict=False):
            chunk_rows = list(chunk)
            try:
                predictions = await ai_client.predict_batch(
                    model_name,
                    [row.review_text for row in chunk_rows],
                    variant=variant,
                )
            except AppError as exc:
                logger.warning(
                    "Skipping AI analysis during CSV import (%s): %s",
                    exc.status.code,
                    exc.message,
                )
                break
            for idx, pred in enumerate(predictions, start=offset):
                predictions_by_index[idx] = pred
            offset += len(chunk_rows)

    row_dicts: list[dict[str, object]] = []
    has_predictions = bool(predictions_by_index)
    for idx, row in enumerate(rows):
        item: dict[str, object] = {
            "user_id": row.user_id,
            "content": row.review_text,
            "module_type": row.module_type,
            "created_at": row.timestamp or fallback_timestamp,
        }
        if has_predictions:
            pred = predictions_by_index.get(idx)
            if pred is not None:
                item.update(
                    {
                        "topic": pred.topic.value,
                        "sentiment": pred.sentiment.value,
                        "sentiment_score": format_sentiment_score(pred.sentiment_score),
                        "model_version": pred.model_version[:50],
                    }
                )
            else:
                item.update(
                    {
                        "topic": None,
                        "sentiment": None,
                        "sentiment_score": None,
                        "model_version": None,
                    }
                )
        row_dicts.append(item)

    inserted_ids = await reviews.insert_bulk(row_dicts) or []
    if has_predictions and len(inserted_ids) == len(rows):
        keyword_rows = [
            {"review_id": review_id, "term": term, "weight": weight}
            for idx, review_id in enumerate(inserted_ids)
            if (pred := predictions_by_index.get(idx)) is not None
            for term, weight in prepare_keywords(pred.keywords)
        ]
        await reviews.insert_keywords_bulk(keyword_rows)

    return ImportResult(
        count=len(rows),
        module_counts=dict(Counter(row.module_type for row in rows)),
        unanalyzed_count=len(rows) - len(predictions_by_index),
    )


async def confirm_import(
    content: bytes,
    reviews: SqlAlchemyReviewRepository,
    *,
    admin_id: int,
    idempotency_key: UUID | None,
    default_timestamp: datetime | None,
    ai_client: AiClient | None = None,
    active_model: str | None = None,
) -> ImportResult:
    if idempotency_key is None:
        return await _save_import(
            content,
            reviews,
            default_timestamp,
            ai_client=ai_client,
            active_model=active_model,
        )

    request_hash = sha256()
    if default_timestamp is not None:
        # Start with invalid UTF-8 to keep this input distinct from every legacy CSV.
        request_hash.update(b"\xff")
        request_hash.update(default_timestamp.isoformat().encode("ascii"))
        request_hash.update(b"\0")
    request_hash.update(content)
    digest = request_hash.hexdigest()
    receipt = await reviews.claim_import(admin_id, idempotency_key, digest)
    if receipt is None:
        previous = await reviews.get_import_receipt(admin_id, idempotency_key)
        if previous is None or previous.result is None:
            raise RuntimeError("Import confirmation receipt was not available after a conflict")
        if previous.content_digest != digest:
            raise AppError(
                SystemStatus.CONFLICT,
                "Idempotency-Key already used with different CSV bytes or timestamp",
            )
        return ImportResult.model_validate(previous.result)

    result = await _save_import(
        content,
        reviews,
        default_timestamp,
        ai_client=ai_client,
        active_model=active_model,
    )
    receipt.result = result.model_dump(mode="json")
    return result
