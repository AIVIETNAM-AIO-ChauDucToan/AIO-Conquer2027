import unittest
from unittest.mock import patch

import httpx

from app.auth_client import SessionExpired, SignInError, authenticate


ACCOUNT = {"id": 1, "username": "Test User", "email": "user@example.com", "role": "user"}


def response(status=200, data=None):
    return httpx.Response(status, json={"data": data})


def tokens(access="fixture-access", refresh="fixture-refresh", account=ACCOUNT):
    return response(data={
        "user": account, "access_token": access, "refresh_token": refresh,
        "token_type": "bearer", "expires_in": 15,
    })


class AuthClientTest(unittest.TestCase):
    @patch("app.auth_client.httpx.request")
    def test_login_renews_once_then_uses_rotated_tokens_for_logout(self, request):
        request.side_effect = [tokens(), response(401), tokens("new-access", "new-refresh"), response(data=ACCOUNT), response(204)]
        session = authenticate(ACCOUNT["email"], "fixture-password")
        self.assertEqual(session.account, ACCOUNT)
        self.assertEqual(session.request("GET", "/auth/me"), ACCOUNT)
        session.logout()

        login, original, refresh, retry, logout = request.call_args_list
        self.assertTrue(login.args[1].endswith("/auth/login"))
        self.assertEqual(login.kwargs["json"], {"email": ACCOUNT["email"], "password": "fixture-password"})
        self.assertEqual(original.kwargs["headers"]["Authorization"], "Bearer fixture-access")
        self.assertTrue(refresh.args[1].endswith("/auth/refresh"))
        self.assertEqual(refresh.kwargs["json"], {"refresh_token": "fixture-refresh"})
        self.assertEqual(retry.kwargs["headers"]["Authorization"], "Bearer new-access")
        self.assertEqual(logout.kwargs["json"], {"refresh_token": "new-refresh"})

    @patch("app.auth_client.httpx.request", side_effect=[tokens(), response(401), response(401)])
    def test_expired_refresh_blocks_future_requests(self, request):
        session = authenticate(ACCOUNT["email"], "fixture-password")
        for _ in range(2):
            with self.assertRaises(SessionExpired):
                session.request("GET", "/auth/me")
        self.assertEqual(request.call_count, 3)

    @patch("app.auth_client.httpx.request", side_effect=[tokens(), response(401), tokens(), response(401)])
    def test_failed_retry_does_not_refresh_again(self, request):
        session = authenticate(ACCOUNT["email"], "fixture-password")
        with self.assertRaises(SessionExpired):
            session.request("GET", "/auth/me")
        self.assertEqual(request.call_count, 4)

    @patch("app.auth_client.httpx.request", return_value=response(data={"role": "unexpected"}))
    def test_login_rejects_malformed_success(self, request):
        with self.assertRaisesRegex(SignInError, "Dữ liệu tài khoản không hợp lệ"):
            authenticate(ACCOUNT["email"], "fixture-password")
