import unittest

from login_helper import app_fixture, review, sign_in
from test_auth_client import response


class DashboardTest(unittest.TestCase):
    def test_top_keywords_and_urgent_ranked_by_negative_score(self):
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
        app, store, api, send = self.enterContext(app_fixture(rows))

        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith("/admin/keywords/top"):
                return response(
                    data=[
                        {"term": "deadline", "review_count": 4, "total_weight": 2.4},
                        {"term": "chậm", "review_count": 2, "total_weight": 1.1},
                    ]
                )
            return api(method, url, **kwargs)

        send.side_effect = reply
        sign_in(app, store, "admin")

        top_calls = [call for call in send.call_args_list if call.args[1].endswith("/admin/keywords/top")]
        self.assertEqual(len(top_calls), 1)
        self.assertEqual(top_calls[0].kwargs["params"], {"limit": 5, "sentiment": "negative"})

        urgent_calls = [
            call for call in send.call_args_list if call.args[1].endswith("/admin/reviews/urgent")
        ]
        self.assertEqual(len(urgent_calls), 1)
        self.assertEqual(urgent_calls[0].kwargs["params"], {"limit": 5})

        html = "\n".join(item.body for item in app.get("html"))
        self.assertIn("<span>deadline</span>", html)
        self.assertIn("<span>chậm</span>", html)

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
