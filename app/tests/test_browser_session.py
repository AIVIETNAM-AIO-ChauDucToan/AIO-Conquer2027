import unittest
from unittest.mock import patch

import httpx
from starlette.applications import Starlette
from starlette.routing import Route

from app.auth_client import ApiSession
from app.browser_session import (
    BRIDGE_PATH,
    COOKIE_NAME,
    SESSION_MAX_AGE,
    BrowserSessions,
    exchange_browser_session,
)
from test_auth_client import ACCOUNT


class BrowserSessionTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = BrowserSessions()
        self.enterContext(patch("app.browser_session.get_browser_sessions", return_value=self.store))
        self.session = ApiSession(ACCOUNT, "fixture-access", "fixture-refresh")
        app = Starlette(routes=[Route(BRIDGE_PATH, exchange_browser_session, methods=["POST", "DELETE"])])
        transport = httpx.ASGITransport(app=app)
        self.browser = await self.enterAsyncContext(httpx.AsyncClient(transport=transport, base_url="https://demo.example"))
        self.other = await self.enterAsyncContext(httpx.AsyncClient(transport=transport, base_url="https://demo.example"))
        self.headers = {"Origin": "https://demo.example", "X-AIO-Session": "1"}

    async def test_cookie_is_opaque_and_restores_only_the_issuing_browser(self):
        handoff = self.store.begin(self.session, None, True)
        headers = {**self.headers, "X-AIO-Handoff": handoff}
        reply = await self.browser.post(BRIDGE_PATH, headers=headers)
        self.assertEqual(reply.status_code, 204)
        cookie = reply.headers["set-cookie"]
        for attribute in ("HttpOnly", "SameSite=lax", "Secure", f"Max-Age={SESSION_MAX_AGE}"):
            self.assertIn(attribute, cookie)
        for value in (handoff, self.session.access_token, self.session.refresh_token):
            self.assertNotIn(value, cookie)
        key = self.browser.cookies.get(COOKIE_NAME)
        self.assertIs(self.store.get(key), self.session)
        self.assertIsNone(self.store.get(self.other.cookies.get(COOKIE_NAME)))
        self.assertEqual((await self.other.post(BRIDGE_PATH, headers=headers)).status_code, 401)

        # Clearing from an old connection cannot remove a newly active cookie.
        self.assertEqual((await self.browser.delete(BRIDGE_PATH, headers=self.headers)).status_code, 409)
        self.store.remove(key)
        self.assertEqual((await self.browser.delete(BRIDGE_PATH, headers=self.headers)).status_code, 204)
        self.assertIsNone(self.browser.cookies.get(COOKIE_NAME))
        self.assertIsNone(self.store.get(key))

    async def test_bridge_rejects_cross_origin_and_rotates_the_existing_cookie(self):
        first = self.store.begin(self.session, None, True)
        await self.browser.post(BRIDGE_PATH, headers={**self.headers, "X-AIO-Handoff": first})
        previous = self.browser.cookies.get(COOKIE_NAME)
        handoff = self.store.begin(self.session, previous, False)
        headers = {**self.headers, "X-AIO-Handoff": handoff}
        self.assertEqual((await self.browser.post(BRIDGE_PATH, headers={**headers, "Origin": "https://else.example"})).status_code, 403)
        self.assertEqual((await self.other.post(BRIDGE_PATH, headers=headers)).status_code, 401)
        reply = await self.browser.post(BRIDGE_PATH, headers=headers)
        self.assertEqual(reply.status_code, 204)
        self.assertNotEqual(previous, self.browser.cookies.get(COOKIE_NAME))
        self.assertNotIn("Max-Age", reply.headers["set-cookie"])
        self.assertIsNone(self.store.get(previous))
