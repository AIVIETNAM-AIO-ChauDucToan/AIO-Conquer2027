import os
from collections import defaultdict, deque
from dataclasses import dataclass
from math import ceil
from threading import Lock
from time import monotonic


def _positive_int(variable: str, default: int) -> int:
    value = int(os.environ.get(variable, default))
    if value <= 0:
        raise ValueError(f"{variable} must be a positive integer")
    return value


@dataclass(frozen=True, slots=True)
class LoginRateLimitConfig:
    max_failures: int
    window_seconds: int


def get_login_rate_limit_config() -> LoginRateLimitConfig:
    return LoginRateLimitConfig(
        max_failures=_positive_int("LOGIN_RATE_LIMIT_MAX_FAILURES", 5),
        window_seconds=_positive_int("LOGIN_RATE_LIMIT_WINDOW_SECONDS", 900),
    )


class LoginRateLimiter:
    """Limit failed logins per account, keyed by normalized email.

    Logins reach the API through the Streamlit server, so the client address is
    the same for every user and is not used: one person's typos must not lock
    out everyone else.
    """

    def __init__(self, config: LoginRateLimitConfig):
        self.config = config
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    @staticmethod
    def key(email: str) -> str:
        return email.strip().casefold()

    def retry_after(self, email: str, now: float | None = None) -> int | None:
        current = monotonic() if now is None else now
        with self._lock:
            return self._retry_after_locked(self.key(email), current)

    def record_failure(self, email: str, now: float | None = None) -> int | None:
        current = monotonic() if now is None else now
        with self._lock:
            key = self.key(email)
            failures = self._failures[key]
            self._discard_expired(failures, current)
            failures.append(current)
            if len(failures) > self.config.max_failures:
                return self._retry_after_locked(key, current)
            return None

    def reset(self, email: str) -> None:
        """Clear an account's failures after its owner signs in."""
        with self._lock:
            self._failures.pop(self.key(email), None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()

    def _retry_after_locked(self, key: str, now: float) -> int | None:
        failures = self._failures.get(key)
        if not failures:
            return None
        self._discard_expired(failures, now)
        if not failures:
            # Drop idle accounts so the table does not grow without bound.
            del self._failures[key]
            return None
        if len(failures) < self.config.max_failures:
            return None
        return ceil(self.config.window_seconds - (now - failures[0]))

    def _discard_expired(self, failures: deque[float], now: float) -> None:
        cutoff = now - self.config.window_seconds
        while failures and failures[0] <= cutoff:
            failures.popleft()


login_rate_limiter = LoginRateLimiter(get_login_rate_limit_config())
