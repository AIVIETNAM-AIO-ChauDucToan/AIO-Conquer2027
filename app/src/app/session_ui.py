import json

import streamlit as st

from app.auth_client import ApiError, SessionExpired, SignInError, authenticate
from app.browser_session import BRIDGE_PATH, COOKIE_NAME, get_browser_sessions


def _cookie():
    return st.context.cookies.get(COOKIE_NAME)


def sign_in():
    s = st.session_state
    email = s.login_email.strip()
    password = s.pop("login_password", "")
    if not email or not password:
        s.login_error = "Vui lòng nhập email và mật khẩu."
        return
    try:
        session = authenticate(email, password)
    except SignInError as exc:
        s.login_error = str(exc)
        return
    remember = s.remember_login
    s.clear()
    s.session_handoff = get_browser_sessions().begin(session, _cookie(), remember)


def sign_out():
    session = get_browser_sessions().remove(_cookie())
    st.session_state.clear()
    if session:
        try:
            session.logout()
        except ApiError:
            st.session_state.logout_error = "Đã đăng xuất khỏi trình duyệt. Dịch vụ chưa xác nhận thu hồi phiên."
    st.session_state.clear_browser_session = True


def api_request(method, path, **kwargs):
    session = get_browser_sessions().get(_cookie())
    try:
        if not session:
            raise SessionExpired()
        return session.request(method, path, **kwargs)
    except SessionExpired:
        get_browser_sessions().remove(_cookie())
        st.session_state.clear()
        st.session_state.clear_browser_session = True
        raise


def restore_account():
    s = st.session_state
    if s.get("session_handoff") or s.get("clear_browser_session"):
        _render_handoff(s.get("session_handoff"), s.get("logout_error"))
        st.stop()

    session = get_browser_sessions().get(_cookie())
    if not session:
        if _cookie():
            s.clear_browser_session = True
            st.rerun()
        return {}
    if "restored_account" not in s:
        s.restored_account = api_request("GET", "/auth/me")
    return s.restored_account


def _render_handoff(handoff, logout_error):
    base_path = st.get_option("server.baseUrlPath").strip("/")
    path = f"/{base_path}{BRIDGE_PATH}" if base_path else BRIDGE_PATH
    if logout_error:
        st.warning(logout_error)
    st.html("""
        <p id="aio-session-status" role="status">Đang cập nhật phiên đăng nhập…</p>
        <button id="aio-session-retry" type="button" hidden>Tải lại trang</button>
        <script>
        (() => {
            const status = document.getElementById("aio-session-status");
            const retry = document.getElementById("aio-session-retry");
            retry.addEventListener("click", () => window.location.reload());
            const handoff = HANDOFF;
            const headers = {"X-AIO-Session": "1"};
            if (handoff) headers["X-AIO-Handoff"] = handoff;
            fetch(SESSION_PATH, {
                method: handoff ? "POST" : "DELETE",
                credentials: "same-origin",
                headers,
            }).then(response => {
                if (!response.ok) throw new Error();
                if (KEEP_MESSAGE) {
                    status.textContent = "Tải lại trang để tiếp tục.";
                    retry.hidden = false;
                } else {
                    window.location.reload();
                }
            }).catch(() => {
                status.textContent = "Không thể cập nhật phiên đăng nhập.";
                retry.hidden = false;
            });
        })();
        </script>
    """.replace("HANDOFF", json.dumps(handoff))
       .replace("SESSION_PATH", json.dumps(path).replace("<", r"\u003c"))
       .replace("KEEP_MESSAGE", json.dumps(bool(logout_error))),
        unsafe_allow_javascript=True,
    )
