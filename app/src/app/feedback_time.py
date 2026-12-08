from datetime import UTC, datetime, timedelta


def elapsed_since(timestamp, now=None):
    created = datetime.fromisoformat(timestamp)
    now = now or datetime.now(UTC)
    return max(now - created, timedelta())


def age_label(elapsed):
    if elapsed.days:
        return f"{elapsed.days} ngày trước"
    minutes = elapsed // timedelta(minutes=1)
    if minutes >= 60:
        return f"{minutes // 60} giờ trước"
    return f"{minutes} phút trước" if minutes else "Vừa xong"
