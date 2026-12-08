import unittest

import httpx

from login_helper import app_fixture, sign_in
from test_auth_client import response


CONTENT = b'\xef\xbb\xbfuser_id,review_text,module_type,timestamp\r\n1,"CSV text, with comma",,\r\n'
PREVIEW = {
    "count": 51,
    "rows": [{
        "user_id": 1, "review_text": "CSV text, with comma", "module_type": "General",
        "timestamp": "2026-12-01T00:00:00Z",
    }],
}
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

    def test_preview_requires_explicit_confirmation_to_save_original_bytes(self):
        def reply(method, url, **kwargs):
            if url.endswith("/admin/imports/preview"):
                return response(data=PREVIEW)
            if url.endswith("/admin/imports/confirm"):
                return response(data={"count": 51})
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        self.assertFalse(self.app.radio)
        self.upload()
        self.click("Kiểm tra dữ liệu")
        self.assertEqual(len(self._import_calls()), 1)
        self.assertTrue(self._import_calls()[0].args[1].endswith("/preview"))
        self.click("Xác nhận lưu")
        self.assertEqual(len(self._import_calls()), 2)
        for call in self._import_calls():
            self.assertEqual(call.kwargs["content"], CONTENT)
            self.assertEqual(call.kwargs["headers"]["Content-Type"], "text/csv")
        self.assertTrue(any("51 feedback" in item.body for item in self.app.get("html")))
        self.assertFalse(self.app.exception)

    def _import_calls(self):
        return [call for call in self.send.call_args_list if "/admin/imports/" in call.args[1]]
