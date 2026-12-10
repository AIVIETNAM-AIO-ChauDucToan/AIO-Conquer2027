import csv
import io
import re
from datetime import datetime

GENERAL = "General"
MODULE_ORDER = ["M01", GENERAL, *(f"M{number:02d}" for number in range(2, 11))]
MODULE_NAMES = {
    GENERAL: "Về AIO nói chung",
    "M01": "Python cơ bản",
    "M02": "Toán cho AI",
    "M03": "Machine Learning",
}
TOPIC_LABELS = {
    "lecturer": "Lecturer",
    "curriculum": "Curriculum",
    "facility": "Facility",
    "others": "Others",
}
SENTIMENT_LABELS = {"positive": "Positive", "neutral": "Neutral", "negative": "Negative"}
UNLABELED = "Chưa phân tích"
TOPIC_HINTS = (
    "Giảng viên / Mentor",
    "Nội dung / Bài tập",
    "Cơ sở / Nền tảng",
    "Khác",
)
COLUMNS = ["ID", "Thời gian", "Module", "Feedback", "Sentiment", "Điểm", "Topic", "EN"]
CSV_FIELDS = ["user_id", "review_text", "module_type", "timestamp"]
ENGLISH_GLOSSARY = {
    "office hour": "giờ hỗ trợ",
    "mentor": "trợ giảng",
    "support": "hỗ trợ",
    "deadline": "hạn nộp",
    "slide": "bài giảng",
    "project": "dự án",
    "zoom": "lớp trực tuyến",
    "wifi": "mạng wifi",
    "lag": "giật lag",
    "lab": "phòng thực hành",
    "ok": "ổn",
    "ta": "trợ giảng",
    "useful": "hữu ích",
    "helpful": "nhiệt tình",
    "good": "tốt",
    "bad": "tệ",
}
_ENGLISH_TERMS = tuple(ENGLISH_GLOSSARY)
_ENGLISH_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(f"({re.escape(term)})" for term in _ENGLISH_TERMS) + r")(?!\w)",
    re.IGNORECASE,
)
_FORMULA_PREFIX = re.compile(r"^[\s\ufeff]*[=+\-@＝＋－＠\t\r\n]")


def module_label(code):
    return "Chung" if code == GENERAL else code


def module_option(code):
    name = MODULE_NAMES.get(code)
    return f"{module_label(code)} – {name}" if name else code


def english_matches(text):
    for match in _ENGLISH_PATTERN.finditer(text):
        yield match, _ENGLISH_TERMS[match.lastindex - 1]


def ordered_reviews(rows):
    return sorted(rows, key=lambda row: (datetime.fromisoformat(row["timestamp"]), row["id"]), reverse=True)


def admin_rows(reviews):
    """Adapt API reviews to the existing dashboard and detail table columns."""
    return [
        [
            f'#{review["id"]}',
            datetime.fromisoformat(review["timestamp"]).strftime("%d/%m/%Y %H:%M"),
            review["module_type"],
            review["review_text"],
            SENTIMENT_LABELS.get(review["sentiment"], UNLABELED),
            None,
            TOPIC_LABELS.get(review["topic"], ""),
            len({term for _, term in english_matches(review["review_text"])}),
        ]
        for review in ordered_reviews(reviews)
    ]


def csv_bytes(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def _spreadsheet_literal(value):
    if isinstance(value, str) and _FORMULA_PREFIX.match(value):
        return "'" + value
    return value


def spreadsheet_csv_bytes(header, rows):
    return csv_bytes(
        map(_spreadsheet_literal, header),
        (map(_spreadsheet_literal, row) for row in rows),
    )


def imported_csv_export(content):
    # Confirmation always uses the original bytes. Only the download is escaped.
    with io.StringIO(content.decode("utf-8-sig"), newline="") as source:
        reader = csv.reader(source)
        return spreadsheet_csv_bytes(next(reader), reader)
