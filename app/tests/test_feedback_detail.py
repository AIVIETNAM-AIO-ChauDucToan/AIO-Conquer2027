import unittest

from login_helper import app_fixture, review, sign_in


from test_ai_models_view import _model_payload
from test_auth_client import response


class FeedbackDetailTest(unittest.TestCase):
    def setUp(self):
        reviews = [
            review(1, "The mentor gave useful WİFİ advice.", sentiment="negative", topic="lecturer"),
            review(2, "Another feedback", sentiment="positive"),
            *(review(i, f"Feedback {i}") for i in range(3, 7)),
        ]
        self.app, store, self.api, self.send = self.enterContext(app_fixture(reviews))
        sign_in(self.app, store, "admin")

    def test_table_filters_and_pagination(self):
        app = self.app
        app.button(key="nav_Feedback chi tiết").click().run()
        self.assertEqual(sum('class="fb-grid fb-tr' in item.body for item in app.get("html")), 5)
        app.checkbox(key="urgent_only").set_value(True).run()
        self.assertEqual(sum('class="fb-grid fb-tr' in item.body for item in app.get("html")), 1)
        self.assertFalse(app.exception)

    def test_dashboard_urgent_row_opens_read_only_drawer(self):
        app = self.app
        app.button(key="inspect_#1").click().run()
        self.assertEqual(app.session_state["page"], "Feedback chi tiết")
        self.assertEqual(app.session_state["selected"], "#1")
        html = "\n".join(item.body for item in app.get("html"))
        self.assertIn("trợ giảng", html)
        self.assertIn("WİFİ", html)
        self.assertIn("mạng wifi", html)
        self.assertFalse(any(button.label == "Chỉnh sửa" for button in app.button))
        self.assertFalse(app.exception)

    def test_drawer_repredict_with_selected_model(self):
        app = self.app

        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith("/admin/ai/models"):
                return response(
                    data=[
                        _model_payload("tfidf_linear_svc", status="pre-warm", is_active=True),
                        _model_payload("textcnn", status="pre-warm", artifact_format="torch"),
                    ]
                )
            if method == "POST" and url.endswith("/admin/reviews/1/analyze"):
                payload = kwargs["json"]
                self.api.rows[0]["sentiment"] = "positive"
                self.api.rows[0]["topic"] = "facility"
                return response(
                    data={
                        "review_id": 1,
                        "model_name": payload["model_name"],
                        "variant": payload["variant"],
                        "model_version": f"{payload['model_name']}:v1",
                        "topic": "facility",
                        "sentiment": "positive",
                        "sentiment_score": 0.91,
                        "sentiment_probabilities": {
                            "negative": 0.03,
                            "neutral": 0.06,
                            "positive": 0.91,
                        },
                        "topic_probabilities": {
                            "lecturer": 0.1,
                            "curriculum": 0.05,
                            "facility": 0.8,
                            "others": 0.05,
                        },
                        "keywords": [{"term": "wifi", "weight": 0.45}],
                    }
                )
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        app.button(key="inspect_#1").click().run()
        self.assertFalse(any(box.key == "fb_drawer_variant_1" for box in app.selectbox))
        app.selectbox(key="fb_drawer_model_1").set_value("textcnn").run()
        app.button(key="fb_drawer_predict_1").click().run()

        self.assertIn("Đã dự đoán bằng `textcnn`", app.success[0].value)
        self.assertIn("Sentiment **Positive**", app.success[0].value)
        self.assertIn("Chủ đề **Facility**", app.success[0].value)
        self.assertEqual(self.api.rows[0]["sentiment"], "positive")
        self.assertEqual(self.api.rows[0]["topic"], "facility")
        predict_calls = [
            call for call in self.send.call_args_list if call.args[1].endswith("/admin/reviews/1/analyze")
        ]
        self.assertEqual(
            predict_calls[0].kwargs["json"],
            {"model_name": "textcnn", "variant": "augmented"},
        )
        caption_text = "\n".join(item.value for item in app.caption)
        self.assertIn("wifi", caption_text)
        self.assertIn("Positive 91%", caption_text)
        self.assertIn("Facility 80%", caption_text)
        self.assertFalse(app.exception)

    def test_drawer_manual_override_sentiment_and_topic(self):
        app = self.app

        def reply(method, url, **kwargs):
            if method == "PATCH" and url.endswith("/admin/reviews/1"):
                payload = kwargs["json"]
                self.api.rows[0]["sentiment"] = payload["sentiment"]
                self.api.rows[0]["topic"] = payload["topic"]
                return response(data=self.api.rows[0])
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        app.button(key="inspect_#1").click().run()
        app.selectbox(key="fb_edit_sentiment_1").set_value("Positive").run()
        app.selectbox(key="fb_edit_topic_1").set_value("Curriculum").run()
        app.button(key="fb_edit_save_1").click().run()

        self.assertIn("Đã cập nhật thủ công: Sentiment **Positive**, Chủ đề **Curriculum**", app.success[0].value)
        self.assertEqual(self.api.rows[0]["sentiment"], "positive")
        self.assertEqual(self.api.rows[0]["topic"], "curriculum")
        patch_calls = [call for call in self.send.call_args_list if call.args[0] == "PATCH"]
        self.assertEqual(len(patch_calls), 1)
        self.assertEqual(patch_calls[0].kwargs["json"], {"sentiment": "positive", "topic": "curriculum"})
        self.assertFalse(app.exception)

    def test_drawer_loads_persisted_score_and_keywords_from_db(self):
        app = self.app

        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith("/admin/reviews/1/analysis"):
                return response(
                    data={
                        "review_id": 1,
                        "topic": "lecturer",
                        "sentiment": "negative",
                        "sentiment_score": -0.92,
                        "model_version": "bow_linear_svc-v1:augmented",
                        "keywords": [{"term": "quá", "weight": 0.75}],
                    }
                )
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        app.button(key="inspect_#1").click().run()
        caption_text = "\n".join(item.value for item in app.caption)
        self.assertIn("bow_linear_svc-v1:augmented", caption_text)
        self.assertIn("-0.920", caption_text)
        self.assertIn("quá", caption_text)
        self.assertFalse(app.exception)

    def test_toolbar_repredict_filtered_reviews(self):
        app = self.app

        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith("/admin/ai/models"):
                return response(
                    data=[
                        _model_payload("tfidf_linear_svc", status="pre-warm", is_active=True),
                        _model_payload("textcnn", status="pre-warm", artifact_format="torch"),
                    ]
                )
            if method == "POST" and url.endswith("/admin/reviews/analyze"):
                payload = kwargs["json"]
                return response(
                    data={
                        "model_name": payload["model_name"],
                        "variant": payload["variant"],
                        "model_version": f"{payload['model_name']}:v1",
                        "analyzed_count": len(payload["review_ids"]),
                        "remaining_unanalyzed": 0,
                    }
                )
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        app.button(key="nav_Feedback chi tiết").click().run()
        self.assertFalse(any(box.key == "fb_batch_variant" for box in app.selectbox))
        app.selectbox(key="fb_batch_model").set_value("textcnn").run()
        app.radio(key="fb_batch_mode").set_value("Dự đoán lại tất cả feedback đang lọc").run()
        app.button(key="fb_batch_predict_btn").click().run()

        self.assertIn("Đã dự đoán 6 feedback bằng `textcnn`", app.success[0].value)
        batch_calls = [
            call for call in self.send.call_args_list if call.args[1].endswith("/admin/reviews/analyze")
        ]
        self.assertEqual(len(batch_calls), 1)
        self.assertEqual(batch_calls[0].kwargs["json"]["model_name"], "textcnn")
        self.assertEqual(batch_calls[0].kwargs["json"]["variant"], "augmented")
        self.assertEqual(batch_calls[0].kwargs["json"]["review_ids"], [6, 5, 4, 3, 2, 1])
        self.assertFalse(app.exception)
