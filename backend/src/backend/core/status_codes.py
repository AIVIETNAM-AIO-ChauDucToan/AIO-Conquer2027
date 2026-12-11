from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class StatusCode:
    code: str
    http_status: int
    message: str


class SystemStatus:
    OK: Final[StatusCode] = StatusCode("SYS_200_OK", 200, "Success")
    CREATED: Final[StatusCode] = StatusCode("SYS_201_CREATED", 201, "Resource created")
    BAD_REQUEST: Final[StatusCode] = StatusCode("SYS_400_BAD_REQUEST", 400, "Bad request")
    NOT_FOUND: Final[StatusCode] = StatusCode("SYS_404_NOT_FOUND", 404, "Resource not found")
    METHOD_NOT_ALLOWED: Final[StatusCode] = StatusCode(
        "SYS_405_METHOD_NOT_ALLOWED", 405, "Method not allowed"
    )
    CONFLICT: Final[StatusCode] = StatusCode("SYS_409_CONFLICT", 409, "Resource conflict")
    UNSUPPORTED_MEDIA_TYPE: Final[StatusCode] = StatusCode(
        "SYS_415_UNSUPPORTED_MEDIA_TYPE", 415, "Unsupported media type"
    )
    VALIDATION_ERROR: Final[StatusCode] = StatusCode(
        "SYS_422_VALIDATION_ERROR", 422, "Request validation failed"
    )
    INTERNAL_ERROR: Final[StatusCode] = StatusCode(
        "SYS_500_INTERNAL_ERROR", 500, "Internal server error"
    )
    DATABASE_UNAVAILABLE: Final[StatusCode] = StatusCode(
        "SYS_503_DATABASE_UNAVAILABLE", 503, "Database unavailable"
    )


class HealthStatus:
    OK: Final[StatusCode] = StatusCode("HEALTH_200_OK", 200, "Service is healthy")


class AuthStatus:
    AUTHENTICATED: Final[StatusCode] = StatusCode("AUTH_200_AUTHENTICATED", 200, "Authenticated")
    REGISTERED: Final[StatusCode] = StatusCode(
        "AUTH_201_REGISTERED", 201, "Account registered successfully"
    )
    INVALID_CREDENTIALS: Final[StatusCode] = StatusCode(
        "AUTH_401_INVALID_CREDENTIALS", 401, "Invalid email or password"
    )
    RATE_LIMITED: Final[StatusCode] = StatusCode(
        "AUTH_429_TOO_MANY_ATTEMPTS", 429, "Too many login attempts"
    )
    INVALID_TOKEN: Final[StatusCode] = StatusCode(
        "AUTH_401_INVALID_TOKEN", 401, "Invalid or expired token"
    )
    INSUFFICIENT_PERMISSIONS: Final[StatusCode] = StatusCode(
        "AUTH_403_INSUFFICIENT_PERMISSIONS", 403, "Insufficient permissions"
    )
    ACCOUNT_CONFLICT: Final[StatusCode] = StatusCode(
        "AUTH_409_ACCOUNT_CONFLICT", 409, "Email or username already in use"
    )


class AiStatus:
    MODEL_NOT_FOUND: Final[StatusCode] = StatusCode(
        "AI_404_MODEL_NOT_FOUND", 404, "AI model not found"
    )
    MODEL_SLEEPING: Final[StatusCode] = StatusCode(
        "AI_409_MODEL_SLEEPING", 409, "AI model is not pre-warmed"
    )
    SERVICE_UNAVAILABLE: Final[StatusCode] = StatusCode(
        "AI_503_SERVICE_UNAVAILABLE", 503, "AI service unavailable"
    )


ALL_STATUS_CODES: Final = tuple(
    status
    for group in (SystemStatus, HealthStatus, AuthStatus, AiStatus)
    for status in vars(group).values()
    if isinstance(status, StatusCode)
)
