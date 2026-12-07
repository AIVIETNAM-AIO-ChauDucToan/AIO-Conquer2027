import os

import httpx


class SignInError(Exception):
    """An error message that can be shown on the sign-in form."""


def authenticate(email: str, password: str) -> dict[str, str]:
    base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    try:
        response = httpx.get(f"{base_url}/auth/me", auth=(email, password), timeout=5)
    except httpx.RequestError as exc:
        raise SignInError("Không thể kết nối với dịch vụ đăng nhập. Vui lòng thử lại sau.") from exc

    if response.status_code == 401:
        raise SignInError("Email hoặc mật khẩu không đúng.")
    if response.status_code == 403:
        raise SignInError("Tài khoản của bạn không có quyền truy cập.")
    if not response.is_success:
        raise SignInError("Dịch vụ đăng nhập đang gặp sự cố. Vui lòng thử lại sau.")

    try:
        account = response.json()["data"]
        username, role = account["username"], account["role"]
        if not isinstance(username, str) or role not in ("user", "admin"):
            raise ValueError("Invalid account fields")
    except (KeyError, TypeError, ValueError) as exc:
        raise SignInError("Dữ liệu tài khoản không hợp lệ. Vui lòng liên hệ ban điều phối AIO.") from exc
    return {"username": username, "role": role}
