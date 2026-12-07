from datetime import UTC, datetime, timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from app.feedback_time import age_label, elapsed_since, remaining_hours


APP = Path(__file__).parents[1] / "src/app/streamlit_app.py"
CREATED = datetime(2026, 1, 1, tzinfo=UTC)
CUTOFF = CREATED + timedelta(hours=24)


class FeedbackExpiryTest(unittest.TestCase):
    def history(self):
        app = AppTest.from_file(str(APP))
        app.session_state["account"] = {"role": "user", "username": "student"}
        app.session_state["page"] = "Feedback của tôi"
        app.run()
        self.assertFalse(app.exception)
        return app

    def test_window_and_age_change_at_cutoff(self):
        item = {"created_at": CREATED}
        before = elapsed_since(item, CUTOFF - timedelta(microseconds=1))
        self.assertEqual(remaining_hours(before), 1)
        self.assertEqual(age_label(before), "23 giờ trước")
        at_cutoff = elapsed_since(item, CUTOFF)
        self.assertEqual(remaining_hours(at_cutoff), 0)
        self.assertEqual(age_label(at_cutoff), "1 ngày trước")

    def test_save_and_delete_recheck_at_click(self):
        for start, confirm in [("edit_btn", "save_fb"), ("del_btn", "confirm_del")]:
            with self.subTest(action=confirm):
                app = self.history()
                item = app.session_state["recent"][0]
                item["created_at"] = CREATED
                original = item.copy()
                with patch("app.my_feedback.utc_now", return_value=CUTOFF - timedelta(seconds=1)):
                    app.run()
                    app.button(key=f"{start}_fb-1").click().run()
                    if start == "edit_btn":
                        app.text_area(key="edit_msg_fb-1").set_value("Nội dung chỉnh sửa sau hạn").run()
                with patch("app.my_feedback.utc_now", return_value=CUTOFF):
                    app.button(key=f"{confirm}_fb-1").click().run()
                self.assertFalse(app.exception)
                self.assertTrue(app.warning)
                self.assertIn(original, app.session_state["recent"])
                self.assertFalse(any(b.key == "edit_btn_fb-1" for b in app.button))
                self.assertFalse(any(b.key == f"{confirm}_fb-1" for b in app.button))

    def test_legacy_session_keeps_sample_timestamp_and_locks_undated_submission(self):
        app = self.history()
        sample = app.session_state["recent"][0].copy()
        del sample["created_at"]
        sample["hours_ago"] = 2
        legacy = dict(sample, id="fb-4", hours_ago=0)
        app.session_state["recent"] = [sample, legacy]
        app.run()
        self.assertFalse(app.exception)
        created = sample["created_at"]
        self.assertIs(created.tzinfo, UTC)
        self.assertIsNone(legacy["created_at"])
        self.assertFalse(any(b.key == "edit_btn_fb-4" for b in app.button))
        app.run()
        self.assertEqual(sample["created_at"], created)
