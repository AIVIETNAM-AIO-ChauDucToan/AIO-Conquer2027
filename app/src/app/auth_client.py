import os
from dataclasses import dataclass, field
from math import ceil
from threading import RLock

import httpx


class ApiError(Exception):
    def __init__(self, message, status=None, details=(), code=None):
        super().__init__(message)
        self.status = status
        self.details = details
        self.code = code


class SignInError(ApiError):
    """An error message that can be shown on the sign-in form."""


# Keep in step with the API defaults LOGIN_RATE_LIMIT_MAX_FAILURES and
# LOGIN_RATE_LIMIT_WINDOW_SECONDS.
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 15
INVALID_CREDENTIALS_MESSAGE = (
    "Email hoặc mật khẩu không đúng. "
    f"Lưu ý: tài khoản sẽ bị tạm khóa {LOGIN_LOCK_MINUTES} phút "
    f"sau {LOGIN_MAX_FAILURES} lần đăng nhập sai."
)


def _locked_message(retry_after):
    try:
        minutes = max(1, ceil(int(retry_after) / 60))
    except (TypeError, ValueError):
        minutes = LOGIN_LOCK_MINUTES
    return (
        f"Tài khoản tạm thời bị khóa do đăng nhập sai {LOGIN_MAX_FAILURES} lần. "
        f"Vui lòng thử lại sau {minutes} phút."
    )


class SessionExpired(ApiError):
    def __init__(self):
        super().__init__("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", 401)


def _request(method, path, **kwargs):
    base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    timeout = kwargs.pop("timeout", 10)
    try:
        return httpx.request(method, f"{base_url}{path}", timeout=timeout, **kwargs)
    except httpx.RequestError as exc:
        raise ApiError("Không thể kết nối với dịch vụ. Vui lòng thử lại sau.") from exc


def _response_data(response):
    if response.status_code == 204:
        return None
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.is_success and isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    code = payload.get("code") if isinstance(payload, dict) else None
    if response.status_code < 500 and isinstance(payload, dict):
        details = payload.get("errors", [])
        if isinstance(details, list) and details:
            raise ApiError(
                "Dữ liệu không hợp lệ. Vui lòng kiểm tra và thử lại.",
                response.status_code,
                details,
                code=code,
            )
    raise ApiError("Không thể hoàn tất yêu cầu. Vui lòng thử lại.", response.status_code, code=code)


@dataclass
class ApiSession:
    account: dict
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    _lock: RLock = field(default_factory=RLock, init=False, repr=False)
    _closed: bool = field(default=False, init=False)

    @classmethod
    def from_data(cls, data):
        account = data["user"]
        if not isinstance(account["username"], str) or account["role"] not in ("admin", "user"):
            raise ValueError("Invalid account fields")
        access, refresh = data["access_token"], data["refresh_token"]
        if not all(isinstance(token, str) and token for token in (access, refresh)):
            raise ValueError("Invalid token fields")
        return cls(account, access, refresh)

    def request(self, method, path, *, headers=None, **kwargs):
        with self._lock:
            if self._closed:
                raise SessionExpired()

            def send():
                return _request(method, path, headers={
                    **(headers or {}), "Authorization": f"Bearer {self.access_token}"
                }, **kwargs)

            response = send()
            if response.status_code == 401:
                self._refresh()
                response = send()
            if response.status_code == 401:
                self._closed = True
                raise SessionExpired()
            return _response_data(response)

    def _refresh(self):
        response = _request("POST", "/auth/refresh", json={"refresh_token": self.refresh_token})
        if response.status_code == 401:
            self._closed = True
            raise SessionExpired()
        try:
            updated = self.from_data(_response_data(response))
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError("Dữ liệu phiên đăng nhập không hợp lệ. Vui lòng thử lại.") from exc
        self.access_token = updated.access_token
        self.refresh_token = updated.refresh_token

    def logout(self):
        with self._lock:
            self._closed = True
            response = _request("POST", "/auth/logout", json={"refresh_token": self.refresh_token})
            if response.status_code != 401:
                _response_data(response)


def authenticate(email, password):
    try:
        response = _request("POST", "/auth/login", json={"email": email, "password": password})
    except ApiError as exc:
        raise SignInError("Không thể kết nối với dịch vụ đăng nhập. Vui lòng thử lại sau.") from exc
    if response.status_code == 401:
        raise SignInError(INVALID_CREDENTIALS_MESSAGE)
    if response.status_code == 429:
        raise SignInError(_locked_message(response.headers.get("Retry-After")))
    if response.status_code == 403:
        raise SignInError("Tài khoản của bạn không có quyền truy cập.")
    if not response.is_success:
        raise SignInError("Dịch vụ đăng nhập đang gặp sự cố. Vui lòng thử lại sau.")
    try:
        return ApiSession.from_data(_response_data(response))
    except (ApiError, KeyError, TypeError, ValueError) as exc:
        raise SignInError("Dữ liệu tài khoản không hợp lệ. Vui lòng liên hệ ban điều phối AIO.") from exc
