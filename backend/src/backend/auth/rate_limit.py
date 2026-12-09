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
    """Limit failed logins by client address and normalized email."""

    def __init__(self, config: LoginRateLimitConfig):
        self.config = config
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    @staticmethod
    def keys(client_ip: str, email: str) -> tuple[str, str]:
        return f"ip:{client_ip}", f"email:{email.strip().casefold()}"

    def retry_after(self, client_ip: str, email: str, now: float | None = None) -> int | None:
        current = monotonic() if now is None else now
        with self._lock:
            retry_after = self._retry_after_locked(self.keys(client_ip, email), current)
            return retry_after

    def record_failure(self, client_ip: str, email: str, now: float | None = None) -> int | None:
        current = monotonic() if now is None else now
        with self._lock:
            keys = self.keys(client_ip, email)
            for key in keys:
                failures = self._failures[key]
                self._discard_expired(failures, current)
                failures.append(current)
            if any(len(self._failures[key]) > self.config.max_failures for key in keys):
                return self._retry_after_locked(keys, current)
            return None

    def reset(self, client_ip: str, email: str) -> None:
        with self._lock:
            for key in self.keys(client_ip, email):
                self._failures.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()

    def _retry_after_locked(self, keys: tuple[str, str], now: float) -> int | None:
        retry_after = 0
        for key in keys:
            failures = self._failures.get(key)
            if not failures:
                continue
            self._discard_expired(failures, now)
            if len(failures) >= self.config.max_failures:
                retry_after = max(
                    retry_after,
                    ceil(self.config.window_seconds - (now - failures[0])),
                )
        return retry_after or None

    def _discard_expired(self, failures: deque[float], now: float) -> None:
        cutoff = now - self.config.window_seconds
        while failures and failures[0] <= cutoff:
            failures.popleft()


login_rate_limiter = LoginRateLimiter(get_login_rate_limit_config())
