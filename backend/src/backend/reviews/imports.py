import csv
from datetime import UTC, datetime
from io import StringIO

from backend.core.exceptions import AppError
from backend.core.schemas import ErrorDetail
from backend.core.status_codes import SystemStatus
from backend.reviews.modules import ReviewModule
from backend.reviews.repository import SqlAlchemyReviewRepository
from backend.reviews.schemas import MAX_ID, ImportRow, as_utc, valid_review_text

REQUIRED_HEADERS = ("user_id", "review_text", "module_type", "timestamp")


def _invalid_csv(errors: list[ErrorDetail]) -> AppError:
    return AppError(
        SystemStatus.VALIDATION_ERROR,
        message="Correct the CSV errors and upload the file again",
        errors=errors,
    )


def _row_error(line: int, field: str, message: str) -> ErrorDetail:
    return ErrorDetail(field=f"row.{line}.{field}", type="invalid_value", message=message)


def _parse_row(
    raw: dict[str, str], line: int, import_time: datetime, errors: list[ErrorDetail]
) -> ImportRow | None:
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

    timestamp = import_time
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


def _parse_csv(
    content: bytes, import_time: datetime
) -> tuple[list[tuple[int, ImportRow]], list[ErrorDetail]]:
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
        parsed = _parse_row(dict(zip(headers, fields, strict=True)), line, import_time, errors)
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
    rows, errors = _parse_csv(content, datetime.now(UTC))
    known_users = await reviews.existing_author_ids(
        {row.user_id for _, row in rows}, lock=confirm and not errors
    )
    for line, row in rows:
        if row.user_id not in known_users:
            errors.append(_row_error(line, "user_id", "Choose an existing user ID"))
    if errors:
        raise _invalid_csv(errors)
    return [row for _, row in rows]


async def confirm_import(content: bytes, reviews: SqlAlchemyReviewRepository) -> int:
    rows = await validate_import(content, reviews, confirm=True)
    await reviews.insert_bulk(
        [
            {
                "user_id": row.user_id,
                "content": row.review_text,
                "module_type": row.module_type,
                "created_at": row.timestamp,
            }
            for row in rows
        ]
    )
    return len(rows)
