import unittest
from unittest.mock import patch

import httpx

from app.auth_client import SignInError, authenticate


class AuthClientTest(unittest.TestCase):
    def test_invalid_success_responses_are_rejected(self):
        for response in (
            httpx.Response(200, text="invalid JSON"),
            httpx.Response(200, json={"data": None}),
            httpx.Response(200, json={"data": {"username": "Test", "role": "unknown"}}),
        ):
            with self.subTest(response=response), patch("app.auth_client.httpx.get", return_value=response):
                with self.assertRaisesRegex(SignInError, "Dữ liệu tài khoản không hợp lệ"):
                    authenticate("user@example.com", "test-password")
