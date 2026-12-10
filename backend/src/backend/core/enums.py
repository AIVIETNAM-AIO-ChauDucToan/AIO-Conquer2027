from enum import StrEnum


class UserRole(StrEnum):
    USER = "user"
    ADMIN = "admin"


class TopicLabel(StrEnum):
    LECTURER = "lecturer"
    CURRICULUM = "curriculum"
    FACILITY = "facility"
    OTHERS = "others"


class SentimentLabel(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
