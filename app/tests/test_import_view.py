import unittest
from uuid import UUID

import httpx

from login_helper import app_fixture, sign_in
from test_auth_client import response


CONTENT = b'\xef\xbb\xbfuser_id,review_text,module_type,timestamp\r\n1,"CSV text, with comma",,\r\n'
DEFAULT_TIMESTAMP = "2026-12-09T02:15:26.123456Z"
PREVIEW = {
    "count": 54,
    "default_timestamp": DEFAULT_TIMESTAMP,
    "rows": [
        {"user_id": 1, "review_text": "CSV text, with comma", "module_type": "General", "timestamp": None},
        *[
            {"user_id": 1, "review_text": f"CSV row {row}", "module_type": "General",
             "timestamp": "2026-12-01T00:00:00Z"}
            for row in range(1, 50)
        ],
    ],
}
RESULT = {"count": 54, "module_counts": {"General": 50, "M10": 4}, "unanalyzed_count": 54}
INVALID = {
    "errors": [{"field": "row.3.user_id", "message": "User does not exist"}],
}


class ImportViewTest(unittest.TestCase):
    def setUp(self):
        self.app, store, self.api, self.send = self.enterContext(app_fixture())
        sign_in(self.app, store, "admin")
        self.app.button(key="nav_Import / Phân tích nhanh").click().run()

    def click(self, label):
        next(button for button in self.app.button if button.label == label).click().run()

    def upload(self):
        self.app.file_uploader[0].set_value(("reviews.csv", CONTENT, "text/csv")).run()

    def test_invalid_preview_shows_row_error_and_disables_confirmation(self):
        def reply(method, url, **kwargs):
            if url.endswith("/admin/imports/preview"):
                return httpx.Response(422, json=INVALID)
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        self.upload()
        self.click("Kiểm tra dữ liệu")
        self.assertIn("CSV chưa hợp lệ", self.app.error[0].value)
        self.assertIn("row.3.user_id", self.app.text[0].value)
        self.assertFalse(any(button.label == "Xác nhận lưu" for button in self.app.button))

    def test_preview_shows_default_timestamp_and_confirms_with_original_bytes(self):
        def reply(method, url, **kwargs):
            if url.endswith("/admin/imports/preview"):
                return response(data=PREVIEW)
            if url.endswith("/admin/imports/confirm"):
                return response(data=RESULT)
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        self.assertFalse(self.app.radio)
        self.upload()
        self.click("Kiểm tra dữ liệu")
        self.assertEqual(len(self._import_calls()), 1)
        preview = self._import_calls()[0]
        self.assertTrue(preview.args[1].endswith("/preview"))
        self.assertNotIn("Idempotency-Key", preview.kwargs["headers"])
        html = "\n".join(item.body for item in self.app.get("html"))
        self.assertIn(f"<td>{DEFAULT_TIMESTAMP}</td>", html)
        self.assertIn("<td>2026-12-01T00:00:00Z</td>", html)
        self.assertIn('class="review-stat-success"', html)
        self.click("Xác nhận lưu")
        self.assertEqual(len(self._import_calls()), 2)
        for call in self._import_calls():
            self.assertEqual(call.kwargs["content"], CONTENT)
            self.assertEqual(call.kwargs["headers"]["Content-Type"], "text/csv")
        confirmation = self._import_calls()[1]
        self.assertEqual(UUID(confirmation.kwargs["headers"]["Idempotency-Key"]).version, 4)
        self.assertEqual(confirmation.kwargs["headers"]["Import-Default-Timestamp"], DEFAULT_TIMESTAMP)
        html = "\n".join(item.body for item in self.app.get("html"))
        for text in ("54 feedback", "M10 · 4", "Chung · 50", "Chưa phân tích · 54", 'class="review-stat-success"'):
            self.assertIn(text, html)
        self.assertFalse(self.app.exception)

    def test_lost_response_keeps_key_and_timestamp_for_same_preview(self):
        saved = {}
        next_timestamp = "2026-12-09T02:16:00Z"

        def reply(method, url, **kwargs):
            if url.endswith("/admin/imports/preview"):
                return response(data=PREVIEW if not saved else {**PREVIEW, "default_timestamp": next_timestamp})
            if url.endswith("/admin/imports/confirm"):
                key = kwargs["headers"]["Idempotency-Key"]
                if key not in saved:
                    saved[key] = kwargs["content"]
                    if len(saved) == 1:
                        raise httpx.ReadError("Simulated lost confirmation response")
                return response(data=RESULT)
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        self.upload()
        self.click("Kiểm tra dữ liệu")
        self.click("Xác nhận lưu")
        self.assertTrue(self.app.error)
        self.click("Xác nhận lưu")
        self.assertEqual(len(saved), 1)
        self.assertTrue(any("Import hoàn tất!" in item.body for item in self.app.get("html")))
        self.click("Nhập dữ liệu khác")
        self.upload()
        self.click("Kiểm tra dữ liệu")
        self.click("Xác nhận lưu")
        confirms = [call for call in self._import_calls() if call.args[1].endswith("/confirm")]
        keys = [call.kwargs["headers"]["Idempotency-Key"] for call in confirms]
        self.assertEqual(keys[0], keys[1])
        self.assertNotEqual(keys[1], keys[2])
        timestamps = [call.kwargs["headers"]["Import-Default-Timestamp"] for call in confirms]
        self.assertEqual(timestamps, [DEFAULT_TIMESTAMP, DEFAULT_TIMESTAMP, next_timestamp])
        self.assertEqual(list(saved.values()), [CONTENT, CONTENT])

    def _import_calls(self):
        return [call for call in self.send.call_args_list if "/admin/imports/" in call.args[1]]
