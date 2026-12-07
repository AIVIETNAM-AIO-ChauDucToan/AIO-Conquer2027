from datetime import date, datetime

PERIODS = {
    "30 ngày gần nhất": 30,
    "7 ngày gần nhất": 7,
    "90 ngày gần nhất": 90,
    "Mọi thời điểm": None,
}


def record_date(stamp):
    text = str(stamp).strip()
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    # Older sessions retain the November 2026 fixture's yearless timestamps.
    for value, pattern in ((text, "%d/%m/%Y %H:%M"), (text, "%d/%m/%Y"),
                           ("2026 " + text, "%Y %d/%m · %H:%M")):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return None


def filter_records(records, period, scope, topic, sentiment, query, urgent=False, today=None):
    today = today or date.today()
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


def sample_records(records, today=None):
    # Keep the demo's original spacing, anchored once when the session starts.
    offset = (today or date.today()) - date(2026, 11, 28)
    rows = []
    for record in records:
        row = record.copy()
        stamp = datetime.strptime("2026 " + row[1], "%Y %d/%m · %H:%M") + offset
        row[1] = stamp.strftime("%d/%m/%Y %H:%M")
        rows.append(row)
    return rows
