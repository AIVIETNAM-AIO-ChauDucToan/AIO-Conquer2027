from datetime import date, timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from app.admin_filters import filter_records, record_date, sample_records
from app.sample_data import ROWS, csv_bytes
from login_helper import sign_in


class AdminPeriodTest(unittest.TestCase):
    def test_calendar_boundaries_and_undated_import(self):
        today = date(2027, 1, 6)
        for days in (7, 30, 90):
            rows = [[str(age), (today - timedelta(days=age)).isoformat(), *ROWS[0][2:]]
                    for age in (-1, 0, days - 1, days)]
            rows.append(["unknown", "—", *ROWS[0][2:]])
            args = ("Tất cả", "Tất cả", "Tất cả", "")
            matches = filter_records(rows, f"{days} ngày gần nhất", *args, today=today)
            self.assertEqual(matches, rows[1:3])
            self.assertEqual(filter_records(rows, "Mọi thời điểm", *args, today=today), rows)
        self.assertEqual(record_date("28/11 · 09:15"), date(2026, 11, 28))
        self.assertEqual(record_date(sample_records(ROWS, today)[-1][1]), today - timedelta(days=1))

    def test_both_pages_export_visible_records_and_reset_period(self):
        path = Path(__file__).parents[1] / "src/app/streamlit_app.py"
        app = AppTest.from_file(str(path)).run()
        sign_in(app, "admin")
        rows = sample_records(ROWS)
        rows[0][1] = (date.today() - timedelta(days=8)).isoformat()
        rows[1][1] = "—"
        app.session_state["records"] = rows
        with patch("app.sample_data.csv_bytes", wraps=csv_bytes) as export:
            app.selectbox(key="period").set_value("7 ngày gần nhất").run()
            self.assertEqual(export.call_args.args[1], rows[2:])
            self.assertTrue(any("4 feedback đã phân tích" in c.value for c in app.caption))
            next(b for b in app.button if b.label == "Xem tất cả").click().run()
            self.assertEqual(export.call_args.args[1], rows[2:4])
            self.assertTrue(any("2 kết quả" in c.value for c in app.caption))
            self.assertEqual(sum('class="fb-grid fb-tr' in v.body for v in app.get("html")), 2)
            app.button(key="fb_reset_filters").click().run()
            self.assertEqual(export.call_args.args[1], [rows[0], *rows[2:]])
            app.selectbox(key="period").set_value("Mọi thời điểm").run()
            self.assertEqual(export.call_args.args[1], rows)
            self.assertFalse(app.exception)
