import unittest

from login_helper import app_fixture, review, sign_in


class StudentFeedbackTest(unittest.TestCase):
    def test_submit_is_saved_and_history_can_remove_an_old_review(self):
        rows = [review(1, "Old submitted feedback"), review(2, "Other account's feedback", user_id=3)]
        app, store, api, send = self.enterContext(app_fixture(rows))
        sign_in(app, store, "user")
        submitted = "This is a newly submitted review."
        app.selectbox(key="course").set_value("General")
        app.text_area(key="message").set_value(submitted).run()
        app.button(key="submit_feedback").click().run()
        self.assertTrue(app.success)
        self.assertEqual(app.text_area(key="message").value, "")
        posted = [call for call in send.call_args_list if call.args[0] == "POST" and call.args[1].endswith("/reviews")]
        self.assertEqual(posted[0].kwargs["json"], {"review_text": submitted, "module_type": "General"})

        app.button(key="history_toggle").click().run()
        html = "\n".join(item.body for item in app.get("html"))
        self.assertIn(submitted, html)
        self.assertIn("Old submitted feedback", html)
        self.assertNotIn("Other account's feedback", html)
        self.assertFalse(any(button.label == "Sửa" for button in app.button))
        app.button(key="del_btn_1").click().run()
        app.button(key="cancel_del_1").click().run()
        self.assertIn(1, [row["id"] for row in api.rows])
        app.button(key="del_btn_1").click().run()
        app.button(key="confirm_del_1").click().run()
        self.assertNotIn(1, [row["id"] for row in api.rows])
        self.assertTrue(app.success)
        self.assertFalse(app.exception)
