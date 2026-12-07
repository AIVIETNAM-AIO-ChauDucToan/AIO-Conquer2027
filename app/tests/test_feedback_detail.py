from pathlib import Path
import unittest

from login_helper import sign_in
from streamlit.testing.v1 import AppTest


class FeedbackDetailTest(unittest.TestCase):
    def _open_feedback_page(self):
        path = Path(__file__).parents[1] / "src/app/streamlit_app.py"
        app = AppTest.from_file(str(path)).run()
        sign_in(app, "admin")
        app.button(key="nav_Feedback chi tiết").click().run()
        return app

    def test_table_filters_sorting_and_pagination(self):
        app = self._open_feedback_page()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["page"], "Feedback chi tiết")
        self.assertIsNone(app.session_state["selected"])
        self.assertEqual(sum('class="fb-grid fb-tr' in item.body for item in app.get("html")), 5)

        app.checkbox(key="urgent_only").set_value(True).run()
        self.assertEqual(sum('class="fb-grid fb-tr' in item.body for item in app.get("html")), 3)

        app.selectbox(key="fb_sort").set_value("Điểm thấp nhất").run()
        rows_html = [item.body for item in app.get("html") if 'class="fb-grid fb-tr' in item.body]
        self.assertIn("#C21B", rows_html[0])
        self.assertFalse(app.exception)

    def test_drawer_inspect_and_edit_labels(self):
        app = self._open_feedback_page()
        app.button(key="fb_select_#A7F3").click().run()
        self.assertEqual(app.session_state["selected"], "#A7F3")
        self.assertFalse(app.exception)
        html = "\n".join(item.body for item in app.get("html"))
        self.assertIn("TỪ TIẾNG ANH", html)
        self.assertIn("trợ giảng", html)
        self.assertIn("Nhấn mạnh ×1.5", html)

        app.button(key="drawer_edit_btn").click().run()
        app.selectbox(key="label_#A7F3").set_value("Positive").run()
        app.selectbox(key="topic_#A7F3").set_value("Facility").run()
        app.button(key="save_label_#A7F3").click().run()
        self.assertFalse(app.exception)
        updated = next(r for r in app.session_state["records"] if r[0] == "#A7F3")
        self.assertEqual(updated[4], "Positive")
        self.assertEqual(updated[6], "Facility")

    def test_dashboard_urgent_row_opens_detail_drawer(self):
        path = Path(__file__).parents[1] / "src/app/streamlit_app.py"
        app = AppTest.from_file(str(path)).run()
        sign_in(app, "admin")
        app.button(key="inspect_#C21B").click().run()
        self.assertEqual(app.session_state["page"], "Feedback chi tiết")
        self.assertEqual(app.session_state["selected"], "#C21B")
        self.assertFalse(app.exception)
