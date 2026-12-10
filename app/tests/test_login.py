import unittest
from unittest.mock import patch

import httpx

from login_helper import app_fixture, login_submit, sign_in, sign_out


class LoginTest(unittest.TestCase):
    def setUp(self):
        self.app, self.store, _, self.send = self.enterContext(app_fixture())

    def test_signed_out_layout(self):
        html = "\n".join(item.body for item in self.app.get("html"))
        self.assertIn('class="quote-card"', html)
        self.assertIn("Quên mật khẩu?", html)
        self.assertFalse(self.app.sidebar.button)
        self.assertEqual(self.app.title[0].value, "Đăng nhập")
        self.assertEqual(self.app.text_input(key="login_email").label, "Email")
        self.assertTrue(self.app.checkbox(key="remember_login").value)

    def test_remember_option_and_sign_out(self):
        self.app.checkbox(key="remember_login").uncheck()
        cookie, remember = sign_in(self.app, self.store, "user")
        self.assertFalse(remember)
        self.assertEqual(self.app.title[0].value, "Gửi feedback")
        sign_out(self.app)
        self.assertIsNone(self.store.get(cookie))
        self.assertEqual(self.app.title[0].value, "Đăng nhập")
        self.assertEqual(self.app.text_input(key="login_password").value, "")

    def test_role_sidebar_and_stale_page_redirect(self):
        for role, home, stale in (
            ("user", "Gửi feedback", "Dashboard"),
            ("admin", "Dashboard", "Feedback của tôi"),
        ):
            with self.subTest(role=role):
                _, remember = sign_in(self.app, self.store, role)
                self.assertTrue(remember)
                self.app.session_state["page"] = stale
                self.app.run()
                self.assertFalse(self.app.exception)
                self.assertEqual(self.app.title[0].value, home)
                self.assertNotIn(stale, [button.label for button in self.app.sidebar.button])
                sign_out(self.app)

    def test_failed_login_explains_rejection_and_unavailable_api(self):
        for reply, expected in (
            (
                {"return_value": httpx.Response(401)},
                "Email hoặc mật khẩu không đúng. "
                "Lưu ý: tài khoản sẽ bị tạm khóa 15 phút sau 5 lần đăng nhập sai.",
            ),
            (
                {"return_value": httpx.Response(429, headers={"Retry-After": "61"})},
                "Tài khoản tạm thời bị khóa do đăng nhập sai 5 lần. Vui lòng thử lại sau 2 phút.",
            ),
            ({"return_value": httpx.Response(403)}, "Tài khoản của bạn không có quyền truy cập."),
            ({"return_value": httpx.Response(503)}, "Dịch vụ đăng nhập đang gặp sự cố. Vui lòng thử lại sau."),
            ({"side_effect": httpx.ConnectError("offline")}, "Không thể kết nối với dịch vụ đăng nhập. Vui lòng thử lại sau."),
        ):
            with self.subTest(expected=expected), patch("app.auth_client.httpx.request", **reply):
                login_submit(self.app, "user")
                self.assertEqual(self.app.error[0].value, expected)
                self.assertEqual(self.app.title[0].value, "Đăng nhập")
                self.assertFalse(self.app.sidebar.button)

    def test_missing_credentials_do_not_contact_api(self):
        next(b for b in self.app.button if b.label == "Đăng nhập").click().run()
        self.send.assert_not_called()
        self.assertEqual(self.app.error[0].value, "Vui lòng nhập email và mật khẩu.")
