from pathlib import Path
import unittest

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
        self.assertTrue(self.app.checkbox(key="remember_login").value)

    def test_remember_only_email_on_sign_out(self):
        sign_in(self.app, "user")
        sign_out(self.app)
        self.assertEqual(self.app.text_input(key="username").value, "user@example.com")
        self.assertEqual(self.app.text_input(key="login_password").value, "")
        self.app.checkbox(key="remember_login").uncheck()
        sign_in(self.app, "admin")
        sign_out(self.app)
        self.assertEqual(self.app.text_input(key="username").value, "")
        self.assertEqual(self.app.text_input(key="login_password").value, "")
