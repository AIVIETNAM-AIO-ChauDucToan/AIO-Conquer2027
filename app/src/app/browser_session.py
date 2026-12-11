from dataclasses import dataclass
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

import streamlit as st
from starlette.requests import Request
from starlette.responses import Response

from app.auth_client import ApiSession

COOKIE_NAME = "aio_browser_session"
BRIDGE_PATH = "/aio-session"
# The browser cookie and in-process session last as long as the API session
# (the refresh token's default 7-day lifetime). Access tokens are still refreshed
# every fifteen minutes behind the scenes.
SESSION_MAX_AGE = 7 * 24 * 60 * 60
HANDOFF_MAX_AGE = 60


@dataclass
class PendingLogin:
    session: ApiSession
    previous_cookie: str | None
    remember: bool
    deadline: float


class BrowserSessions:
    """Keep credentials in one Streamlit process, shared by its browser connections."""

    def __init__(self):
        self._lock = Lock()
        self._active = {}
        self._pending = {}

    def begin(self, session, previous_cookie, remember):
        now = monotonic()
        handoff = token_urlsafe(32)
        with self._lock:
            self._pending = {key: value for key, value in self._pending.items() if value.deadline > now}
            self._active = {key: value for key, value in self._active.items() if value[1] > now}
            self._pending[handoff] = PendingLogin(session, previous_cookie, remember, now + HANDOFF_MAX_AGE)
        return handoff

    def complete(self, handoff, previous_cookie):
        now = monotonic()
        with self._lock:
            pending = self._pending.get(handoff)
            if pending is None or pending.deadline <= now or pending.previous_cookie != previous_cookie:
                return None
            del self._pending[handoff]
            self._active.pop(previous_cookie, None)
            cookie = token_urlsafe(32)
            self._active[cookie] = (pending.session, now + SESSION_MAX_AGE)
            return cookie, pending.remember

    def get(self, cookie):
        with self._lock:
            entry = self._active.get(cookie)
            if entry and entry[1] > monotonic():
                return entry[0]
            self._active.pop(cookie, None)
        return None

    def remove(self, cookie):
        with self._lock:
            entry = self._active.pop(cookie, None)
            return entry[0] if entry else None


@st.cache_resource(show_spinner=False)
def get_browser_sessions():
    # Keep the ASGI route and Streamlit script on the same store across code reloads.
    return BrowserSessions()


async def exchange_browser_session(request: Request):
    # Only same-origin JS can send this header. The one-time handoff also
    # binds a completed sign-in to the cookie seen by the Streamlit websocket.
    expected_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
    response_headers = {"Cache-Control": "no-store"}
    if request.headers.get("origin") != expected_origin or request.headers.get("x-aio-session") != "1":
        return Response(status_code=403, headers=response_headers)

    sessions = get_browser_sessions()
    current_cookie = request.cookies.get(COOKIE_NAME)
    secure = request.url.scheme == "https"
    response = Response(status_code=204, headers=response_headers)
    if request.method == "DELETE":
        if sessions.get(current_cookie):
            return Response(status_code=409, headers=response_headers)
        response.delete_cookie(COOKIE_NAME, secure=secure, httponly=True, samesite="lax")
        return response

    handoff = request.headers.get("x-aio-handoff")
    exchanged = sessions.complete(handoff, current_cookie)
    if not exchanged:
        return Response(status_code=401, headers=response_headers)
    cookie, remember = exchanged
    response.set_cookie(
        COOKIE_NAME, cookie, max_age=SESSION_MAX_AGE if remember else None,
        secure=secure, httponly=True, samesite="lax",
    )
    return response
