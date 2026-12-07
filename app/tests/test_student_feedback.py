from pathlib import Path
import unittest

from login_helper import sign_in, sign_out
from streamlit.testing.v1 import AppTest


class StudentFeedbackTest(unittest.TestCase):
    def test_login_submit_and_view_history(self):
        path = Path(__file__).parents[1] / "src/app/streamlit_app.py"
        app = AppTest.from_file(str(path)).run()
        sign_in(app, "user")
        submit = lambda: next(button for button in app.button if button.label == "Gửi feedback" and button.key is None)
        self.assertTrue(submit().disabled)
        app.text_area(key="message").set_value("Bài tập tuần này rất hay").run()
        self.assertFalse(submit().disabled)
        submit().click().run()
        self.assertEqual(len(app.success), 1)
        self.assertEqual(sum('class="recent-message"' in item.body for item in app.get("html")), 3)
        next(button for button in app.button if button.label == "Xem tất cả →").click().run()
        self.assertEqual(app.session_state["page"], "Feedback của tôi")
        self.assertEqual(sum('class="my-fb-body"' in item.body for item in app.get("html")), 4)
        self.assertIsNotNone(app.button(key="edit_btn_fb-1"))
        self.assertFalse(any(button.key == "edit_btn_fb-2" for button in app.button))
        app.button(key="edit_btn_fb-1").click().run()
        app.text_area(key="edit_msg_fb-1").set_value("TA hỗ trợ nhiệt tình và giải đáp rất nhanh").run()
        app.button(key="save_fb_fb-1").click().run()
        self.assertTrue(any("TA hỗ trợ nhiệt tình" in item.body for item in app.get("html")))
        app.button(key="del_btn_fb-4").click().run()
        app.button(key="confirm_del_fb-4").click().run()
        self.assertEqual(sum('class="my-fb-body"' in item.body for item in app.get("html")), 3)
        sign_out(app)
        sign_in(app, "admin")
        self.assertEqual(app.session_state["page"], "Dashboard")
        self.assertFalse(app.exception)

    def test_topics_across_student_and_admin_views(self):
        path = Path(__file__).parents[1] / "src/app/streamlit_app.py"
        app = AppTest.from_file(str(path)).run()
        sign_in(app, "admin")
        topic_filter = app.selectbox(key="topic")
        self.assertEqual(topic_filter.options, ["Tất cả", "Lecturer", "Curriculum", "Facility", "Others"])
        for topic in ("Facility", "Others"):
            app.selectbox(key="topic").set_value(topic).run()
            self.assertFalse(app.exception)
        sign_out(app)
        sign_in(app, "user")
        html = "\n".join(item.body for item in app.get("html"))
        for hint in ("Giảng viên / Mentor", "Nội dung / Bài tập", "Cơ sở / Nền tảng", "Khác"):
            self.assertIn(hint, html)
        self.assertFalse(app.exception)
