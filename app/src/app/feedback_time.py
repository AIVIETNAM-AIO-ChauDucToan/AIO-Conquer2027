from datetime import UTC, datetime, timedelta
from math import ceil

from app.sample_data import RECENT


EDIT_WINDOW = timedelta(hours=24)


def utc_now():
    return datetime.now(UTC)


def initialize_recent(state):
    if "recent" not in state:
        state.recent = [item.copy() for item in RECENT]
    sample_hours = {sample["id"]: sample["hours_ago"] for sample in RECENT}
    now = utc_now()
    for item in state.recent:
        if "created_at" not in item:
            hours = sample_hours.get(item["id"])
            # Old user submissions have no reliable submission time.
            item["created_at"] = now - timedelta(hours=hours) if hours is not None else None
            item.pop("hours_ago", None)
            item.pop("age", None)


def elapsed_since(item, now):
    created = item.get("created_at")
    if isinstance(created, datetime) and created.utcoffset() is not None and created <= now:
        return now - created
    return None


def remaining_hours(elapsed):
    if elapsed is None or elapsed >= EDIT_WINDOW:
        return 0
    return ceil((EDIT_WINDOW - elapsed) / timedelta(hours=1))


def age_label(elapsed):
    if elapsed is None:
        return "Không rõ thời gian gửi"
    if elapsed.days:
        return f"{elapsed.days} ngày trước"
    minutes = elapsed // timedelta(minutes=1)
    if minutes >= 60:
        return f"{minutes // 60} giờ trước"
    return f"{minutes} phút trước" if minutes else "Vừa xong"
