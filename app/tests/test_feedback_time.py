from datetime import UTC, datetime
import unittest

from app.feedback_time import age_label, elapsed_since


class FeedbackTimeTest(unittest.TestCase):
    def test_age_uses_api_timestamp(self):
        now = datetime(2026, 12, 1, 12, tzinfo=UTC)
        self.assertEqual(age_label(elapsed_since("2026-11-29T11:00:00Z", now)), "2 ngày trước")
        self.assertEqual(age_label(elapsed_since("2026-12-01T11:30:00Z", now)), "30 phút trước")
        self.assertEqual(age_label(elapsed_since("2026-12-01T13:00:00Z", now)), "Vừa xong")
