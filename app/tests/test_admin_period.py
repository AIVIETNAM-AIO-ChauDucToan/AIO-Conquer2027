from datetime import UTC, date, datetime, timedelta
import unittest
from unittest.mock import patch

from app.admin_filters import filter_records, record_date
from app.review_data import admin_rows, spreadsheet_csv_bytes
from login_helper import app_fixture, review, sign_in


class AdminPeriodTest(unittest.TestCase):
    def test_calendar_boundaries_and_undated_import(self):
        today = date(2027, 1, 6)
        for days in (7, 30, 90):
            rows = [[str(age), (today - timedelta(days=age)).isoformat(), "M01", "Feedback", "Negative", None, "Others", 0]
                    for age in (-1, 0, days - 1, days)]
            rows.append(["unknown", "—", *rows[0][2:]])
            args = ("Tất cả", "Tất cả", "Tất cả", "")
            self.assertEqual(filter_records(rows, f"{days} ngày gần nhất", *args, today=today), rows[1:3])
            self.assertEqual(filter_records(rows, "Mọi thời điểm", *args, today=today), rows)
        self.assertEqual(record_date("28/11/2026 09:15"), date(2026, 11, 28))

    def test_dashboard_and_detail_export_use_the_visible_records(self):
        today = datetime.now(UTC).date()
        recent = review(6, "Deadline is hard", timestamp=f"{today}T00:00:00Z", sentiment="negative")
        older = review(7, "Another lesson", timestamp=f"{today - timedelta(days=8)}T00:00:00Z")
        app, store, _, send = self.enterContext(app_fixture([recent, older]))
        sign_in(app, store, "admin")
        with patch("app.review_data.spreadsheet_csv_bytes", wraps=spreadsheet_csv_bytes) as export:
            app.selectbox(key="period").set_value("7 ngày gần nhất").run()
            self.assertEqual(export.call_args.args[1], admin_rows([recent]))
            app.button(key="nav_Feedback chi tiết").click().run()
            self.assertEqual(export.call_args.args[1], admin_rows([recent]))
            app.button(key="fb_reset_filters").click().run()
            self.assertEqual(export.call_args.args[1], admin_rows([recent, older]))
            app.selectbox(key="scope").set_value("M10").run()
            self.assertEqual(send.call_args.kwargs["params"], {"module_type": "M10"})
            self.assertEqual(export.call_args.args[1], [])
            self.assertFalse(app.exception)
