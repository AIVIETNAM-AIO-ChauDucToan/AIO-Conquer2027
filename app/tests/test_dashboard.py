import unittest

from login_helper import app_fixture, review, sign_in
from test_auth_client import response


NEGATIVE_REVIEW_COUNTS = "/admin/keywords/negative-review-counts"


def keyword_rows(app):
    return [item.body for item in app.get("html") if '<div class="keyword">' in item.body]


class DashboardTest(unittest.TestCase):
    def test_urgent_ranked_by_negative_score(self):
        rows = [
            review(1, "Slide hoi cham", sentiment="negative", topic="lecturer", sentiment_score=-0.25),
            review(
                2,
                "Deadline qua gap",
                sentiment="negative",
                topic="curriculum",
                sentiment_score=-0.95,
            ),
            review(3, "Phong lab nong", sentiment="negative", topic="facility", sentiment_score=None),
            review(4, "Rat hay", sentiment="positive", topic="lecturer", sentiment_score=0.9),
        ]
        app, store, _, send = self.enterContext(app_fixture(rows))

        sign_in(app, store, "admin")

        urgent_calls = [
            call for call in send.call_args_list if call.args[1].endswith("/admin/reviews/urgent")
        ]
        self.assertEqual(len(urgent_calls), 1)
        self.assertEqual(urgent_calls[0].kwargs["params"], {"limit": 5})

        html = "\n".join(item.body for item in app.get("html"))
        # Urgent items must appear in order: #2 (-0.95) -> #1 (-0.25) -> #3 (None)
        pos_2 = html.index("<b>#2</b>")
        pos_1 = html.index("<b>#1</b>")
        pos_3 = html.index("<b>#3</b>")
        self.assertLess(pos_2, pos_1)
        self.assertLess(pos_1, pos_3)
        self.assertIn("−0.95", html)
        self.assertIn("−0.25", html)
        self.assertNotIn("<b>#4</b>", html)
        self.assertFalse(app.exception)

    def test_keyword_counts_cover_whole_dataset_when_dashboard_is_filtered(self):
        rows = [
            review(1, "Không không theo kịp", sentiment="negative", scope="M01"),
            review(2, "Không nghe rõ", sentiment="negative", scope="M02"),
        ]
        app, store, api, send = self.enterContext(app_fixture(rows))

        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith(NEGATIVE_REVIEW_COUNTS):
                return response(
                    data=[
                        {"term": "không", "review_count": 2},
                        {"term": "theo", "review_count": 1},
                    ]
                )
            return api(method, url, **kwargs)

        send.side_effect = reply
        sign_in(app, store, "admin")

        unfiltered_keywords = keyword_rows(app)
        self.assertEqual(len(unfiltered_keywords), 2)
        self.assertIn("<span>không</span>", unfiltered_keywords[0])
        self.assertIn("<b>2</b>", unfiltered_keywords[0])
        self.assertIn("<span>theo</span>", unfiltered_keywords[1])
        self.assertIn("<b>1</b>", unfiltered_keywords[1])

        app.selectbox(key="scope").set_value("M03")
        app.selectbox(key="topic").set_value("Facility")
        app.selectbox(key="sentiment").set_value("Positive")
        app.selectbox(key="period").set_value("7 ngày gần nhất")
        app.text_input(key="query").set_value("wifi")
        app.run()

        captions = [caption.value for caption in app.caption]
        self.assertTrue(any("· 0 feedback" in caption for caption in captions))
        self.assertIn("Số phản hồi tiêu cực chứa từng từ trên toàn bộ dữ liệu.", captions)
        self.assertEqual(keyword_rows(app), unfiltered_keywords)

        count_calls = [call for call in send.call_args_list if call.args[1].endswith(NEGATIVE_REVIEW_COUNTS)]
        self.assertGreaterEqual(len(count_calls), 2)
        for call in count_calls:
            self.assertEqual(call.args[0], "GET")
            self.assertEqual(call.kwargs["params"], {"limit": 5})
            self.assertIn("Authorization", call.kwargs["headers"])
        self.assertFalse(app.error)
        self.assertFalse(app.exception)

    def test_empty_keyword_response_shows_empty_caption(self):
        rows = [review(1, "Deadline qua gap", sentiment="negative")]
        app, store, _, _ = self.enterContext(app_fixture(rows))

        sign_in(app, store, "admin")

        self.assertIn(
            "Chưa có từ khoá từ phản hồi tiêu cực.",
            [caption.value for caption in app.caption],
        )
        self.assertFalse(app.error)
        self.assertEqual(keyword_rows(app), [])
        self.assertFalse(app.exception)

    def test_keyword_api_error_shows_notice_without_lexicon_terms(self):
        rows = [review(1, "Deadline qua gap", sentiment="negative")]
        app, store, api, send = self.enterContext(app_fixture(rows))

        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith(NEGATIVE_REVIEW_COUNTS):
                return response(503)
            return api(method, url, **kwargs)

        send.side_effect = reply
        sign_in(app, store, "admin")

        self.assertEqual(keyword_rows(app), [])
        self.assertEqual(
            [error.value for error in app.error],
            ["Không thể tải từ khoá. Vui lòng thử lại."],
        )
        self.assertNotIn(
            "Chưa có từ khoá từ phản hồi tiêu cực.",
            [caption.value for caption in app.caption],
        )
        self.assertTrue(any(button.label == "Xem feedback #1" for button in app.button))
        self.assertFalse(app.exception)

    def test_expired_keyword_session_returns_to_sign_in(self):
        app, store, api, send = self.enterContext(app_fixture())

        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith(NEGATIVE_REVIEW_COUNTS):
                return response(401)
            if method == "POST" and url.endswith("/auth/refresh"):
                return response(401)
            return api(method, url, **kwargs)

        send.side_effect = reply
        cookie, _ = sign_in(app, store, "admin")

        self.assertIsNone(store.get(cookie))
        self.assertTrue(app.session_state["clear_browser_session"])
        self.assertFalse(app.error)
        self.assertFalse(app.exception)

        # AppTest has no browser to perform the session handoff.
        del app.session_state["clear_browser_session"]
        app.run()

        self.assertEqual(app.title[0].value, "Đăng nhập")
        self.assertFalse(app.exception)
