import unittest

from login_helper import app_fixture, review, sign_in


class FeedbackDetailTest(unittest.TestCase):
    def setUp(self):
        reviews = [
            review(1, "The mentor gave useful WİFİ advice.", sentiment="negative", topic="lecturer"),
            review(2, "Another feedback", sentiment="positive"),
            *(review(i, f"Feedback {i}") for i in range(3, 7)),
        ]
        self.app, store, _, _ = self.enterContext(app_fixture(reviews))
        sign_in(self.app, store, "admin")

    def test_table_filters_and_pagination(self):
        app = self.app
        app.button(key="nav_Feedback chi tiết").click().run()
        self.assertEqual(sum('class="fb-grid fb-tr' in item.body for item in app.get("html")), 5)
        app.checkbox(key="urgent_only").set_value(True).run()
        self.assertEqual(sum('class="fb-grid fb-tr' in item.body for item in app.get("html")), 1)
        self.assertFalse(app.exception)

    def test_dashboard_urgent_row_opens_read_only_drawer(self):
        app = self.app
        app.button(key="inspect_#1").click().run()
        self.assertEqual(app.session_state["page"], "Feedback chi tiết")
        self.assertEqual(app.session_state["selected"], "#1")
        html = "\n".join(item.body for item in app.get("html"))
        self.assertIn("trợ giảng", html)
        self.assertIn("WİFİ", html)
        self.assertIn("mạng wifi", html)
        self.assertFalse(any(button.label == "Chỉnh sửa" for button in app.button))
        self.assertFalse(app.exception)
