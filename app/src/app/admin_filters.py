from datetime import UTC, datetime

PERIODS = {
    "Mọi thời điểm": None,
    "30 ngày gần nhất": 30,
    "7 ngày gần nhất": 7,
    "90 ngày gần nhất": 90,
}


def record_date(stamp):
    text = str(stamp).strip()
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    for pattern in ("%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def filter_records(records, period, scope, topic, sentiment, query, urgent=False, today=None):
    today = today or datetime.now(UTC).date()
    days = PERIODS[period]
    query = query.strip().casefold()
    rows = []
    for row in records:
        if days is not None:
            stamp = record_date(row[1])
            if stamp is None or not 0 <= (today - stamp).days < days:
                continue
        if scope not in ("Tất cả", row[2]) or sentiment not in ("Tất cả", row[4]):
            continue
        if topic != "Tất cả" and topic not in row[6].split(", "):
            continue
        if urgent and row[4] != "Negative":
            continue
        if query in " ".join(map(str, row)).casefold():
            rows.append(row)
    return rows
