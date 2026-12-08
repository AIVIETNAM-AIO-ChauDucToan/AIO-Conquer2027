from datetime import UTC, datetime, timedelta


def age_label(timestamp, now=None):
    created = datetime.fromisoformat(timestamp)
    elapsed = (now or datetime.now(UTC)) - created
    if elapsed < timedelta():
        return created.strftime("%d/%m/%Y · %H:%M")
    if elapsed.days:
        return f"{elapsed.days} ngày trước"
    minutes = elapsed // timedelta(minutes=1)
    if minutes >= 60:
        return f"{minutes // 60} giờ trước"
    return f"{minutes} phút trước" if minutes else "Vừa xong"
