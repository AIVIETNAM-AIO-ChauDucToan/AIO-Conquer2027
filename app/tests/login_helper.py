from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from app.browser_session import BrowserSessions
from test_auth_client import response, tokens


def review(
    review_id,
    text,
    *,
    user_id=1,
    timestamp="2026-01-01T10:00:00Z",
    scope="M01",
    sentiment=None,
    topic=None,
    sentiment_score=None,
):
    return {
        "id": review_id,
        "user_id": user_id,
        "username": "Test Student",
        "review_text": text,
        "module_type": scope,
        "timestamp": timestamp,
        "sentiment": sentiment,
        "topic": topic,
        "sentiment_score": sentiment_score,
    }


class FixtureApi:
    def __init__(self, rows):
        self.rows = list(rows)
        self.account = None

    def __call__(self, method, url, **kwargs):
        if url.endswith("/auth/login"):
            email = kwargs["json"]["email"]
            role = email.split("@")[0]
            self.account = {
                "id": 1 if role == "user" else 2,
                "username": "Test Student" if role == "user" else "Test Admin",
                "email": email,
                "role": role,
            }
            return tokens(account=self.account)
        if url.endswith("/auth/logout"):
            return response(204)
        if url.endswith("/auth/me"):
            return response(data=self.account)
        if url.endswith("/admin/reviews"):
            module = kwargs["params"].get("module_type")
            return response(data=[row for row in self.rows if module in (None, row["module_type"])])
        if method == "GET" and url.endswith("/admin/reviews/urgent"):
            params = kwargs.get("params") or {}
            module = params.get("module_type")
            topic = params.get("topic")
            query = (params.get("query") or "").casefold()
            limit = int(params.get("limit", 5))
            urgent = [
                row
                for row in self.rows
                if row["sentiment"] == "negative"
                and module in (None, row["module_type"])
                and topic in (None, row["topic"])
                and query in row["review_text"].casefold()
            ]
            urgent.sort(
                key=lambda r: (
                    r.get("sentiment_score") is None,
                    r.get("sentiment_score") if r.get("sentiment_score") is not None else 0.0,
                    -r["id"],
                )
            )
            return response(data=urgent[:limit])
        if method == "GET" and url.endswith("/admin/keywords/negative-review-counts"):
            return response(data=[])
        if method == "GET" and url.endswith("/admin/ai/models"):
            return response(data=[])
        if method == "GET" and "/admin/reviews/" in url and url.endswith("/analysis"):
            review_id = int(url.rsplit("/", 2)[-2])
            row = next((r for r in self.rows if r["id"] == review_id), None)
            return response(
                data={
                    "review_id": review_id,
                    "topic": row["topic"] if row else None,
                    "sentiment": row["sentiment"] if row else None,
                    "sentiment_score": None,
                    "model_version": None,
                    "keywords": [],
                }
            )
        if url.endswith("/reviews/me"):
            return response(data=[row for row in self.rows if row["user_id"] == self.account["id"]])
        if method == "POST" and url.endswith("/reviews"):
            body = kwargs["json"]
            row = review(max((r["id"] for r in self.rows), default=0) + 1, body["review_text"], scope=body["module_type"])
            self.rows.append(row)
            return response(201, row)
        if method == "DELETE" and "/reviews/" in url:
            review_id = int(url.rsplit("/", 1)[-1])
            self.rows[:] = [row for row in self.rows if row["id"] != review_id]
            return response(204)
        raise AssertionError(f"Unexpected fixture request {method} {url}")


@contextmanager
def app_fixture(rows=()):
    store = BrowserSessions()
    api = FixtureApi(rows)
    with (
        patch("app.session_ui._cookie", side_effect=lambda: st.session_state.get("test_cookie")),
        patch("app.session_ui.get_browser_sessions", return_value=store),
        patch("app.auth_client.httpx.request", side_effect=api) as send,
    ):
        path = Path(__file__).parents[1] / "src/app/streamlit_app.py"
        yield AppTest.from_file(str(path)).run(), store, api, send


def login_submit(app, role):
    app.text_input(key="login_email").set_value(f"{role}@example.com")
    app.text_input(key="login_password").set_value("fixture-password")
    next(button for button in app.button if button.label == "Đăng nhập").click().run()


def sign_in(app, store, role):
    login_submit(app, role)
    # AppTest runs the Python widgets only. Emulate its browser exchanging the
    # one-time handoff, then reconnect with the resulting cookie.
    cookie, remember = store.complete(app.session_state["session_handoff"], None)
    del app.session_state["session_handoff"]
    app.session_state["test_cookie"] = cookie
    app.run()
    return cookie, remember


def sign_out(app):
    next(button for button in app.button if button.label == "Đăng xuất").click().run()
    assert app.session_state["clear_browser_session"]
    del app.session_state["clear_browser_session"]
    app.run()
