from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


class StudentFeedbackTest(unittest.TestCase):
    def test_switch_submit_and_view_history(self):
        path = Path(__file__).parents[1] / "src/app/streamlit_app.py"
        app = AppTest.from_file(str(path)).run()
        app.button(key="switch_account").click().run()
        submit = lambda: next(button for button in app.button if button.label == "Gửi feedback" and button.key is None)
        self.assertTrue(submit().disabled)
        app.text_area(key="message").set_value("Bài tập tuần này rất hay").run()
        self.assertFalse(submit().disabled)
        submit().click().run()
        self.assertEqual(len(app.success), 1)
        self.assertEqual(len(app.text), 3)
        next(button for button in app.button if button.label == "Xem tất cả →").click().run()
        self.assertEqual(len(app.text), 4)
        app.button(key="switch_account").click().run()
        self.assertEqual(app.session_state["page"], "Dashboard")
        self.assertFalse(app.exception)
