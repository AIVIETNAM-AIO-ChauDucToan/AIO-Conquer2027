from pathlib import Path
import unittest
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

from login_helper import sign_in, sign_out


class LoginTest(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(str(Path(__file__).parents[1] / "src/app/streamlit_app.py")).run()

    def test_signed_out_layout(self):
        html = "\n".join(item.body for item in self.app.get("html") if "<style" not in item.body)
        self.assertIn('class="quote-card"', html)
        self.assertIn("Quên mật khẩu?", html)
        self.assertIn("Feedback của bạn được gửi ẩn danh", html)
        self.assertFalse(self.app.sidebar.button)
        self.assertEqual(self.app.title[0].value, "Đăng nhập")
        self.assertEqual(self.app.text_input(key="login_email").label, "Email")
        self.assertTrue(self.app.checkbox(key="remember_login").value)

    def test_remember_only_email_on_sign_out(self):
        sign_in(self.app, "user")
        sign_out(self.app)
        self.assertEqual(self.app.text_input(key="login_email").value, "user@example.com")
        self.assertEqual(self.app.text_input(key="login_password").value, "")
        self.app.checkbox(key="remember_login").uncheck()
        sign_in(self.app, "admin")
        sign_out(self.app)
        self.assertEqual(self.app.text_input(key="login_email").value, "")
        self.assertEqual(self.app.text_input(key="login_password").value, "")

    def test_stale_page_redirects_to_role_home(self):
        for role, home, stale in (
            ("user", "Gửi feedback", "Dashboard"),
            ("admin", "Dashboard", "Feedback của tôi"),
        ):
            with self.subTest(role=role):
                sign_in(self.app, role)
                self.app.session_state["page"] = stale
                self.app.run()
                self.assertFalse(self.app.exception)
                self.assertEqual(self.app.title[0].value, home)
                self.assertNotIn(stale, [button.label for button in self.app.sidebar.button])
                sign_out(self.app)

    def test_failed_login_explains_rejection_and_unavailable_api(self):
        for reply, expected in (
            ({"return_value": httpx.Response(401)}, "Email hoặc mật khẩu không đúng."),
            ({"return_value": httpx.Response(403)}, "Tài khoản của bạn không có quyền truy cập."),
            ({"return_value": httpx.Response(503)}, "Dịch vụ đăng nhập đang gặp sự cố. Vui lòng thử lại sau."),
            ({"side_effect": httpx.ConnectError("offline")}, "Không thể kết nối với dịch vụ đăng nhập. Vui lòng thử lại sau."),
        ):
            with self.subTest(expected=expected):
                self.app.text_input(key="login_email").set_value("user@example.com")
                self.app.text_input(key="login_password").set_value("test-password")
                with patch("httpx.get", **reply):
                    next(b for b in self.app.button if b.label == "Đăng nhập").click().run()
                self.assertEqual(self.app.error[0].value, expected)
                self.assertEqual(self.app.title[0].value, "Đăng nhập")
                self.assertFalse(self.app.sidebar.button)

    def test_missing_credentials_do_not_contact_api(self):
        with patch("app.auth_client.httpx.get") as request:
            next(b for b in self.app.button if b.label == "Đăng nhập").click().run()
        request.assert_not_called()
        self.assertEqual(self.app.error[0].value, "Vui lòng nhập email và mật khẩu.")
