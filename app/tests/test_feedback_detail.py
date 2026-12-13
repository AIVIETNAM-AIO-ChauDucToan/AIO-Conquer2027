import unittest

from login_helper import app_fixture, review, sign_in


from test_ai_models_view import _model_payload
from test_auth_client import response


def _analysis_payload(review_id=1, **fields):
    return {
        "review_id": review_id,
        "topic": None,
        "sentiment": None,
        "sentiment_score": None,
        "topic_score": None,
        "model_name": None,
        "model_version": None,
        "keywords": [],
        **fields,
    }


class FeedbackDetailTest(unittest.TestCase):
    def setUp(self):
        reviews = [
            review(1, "The mentor gave useful WİFİ advice.", sentiment="negative", topic="lecturer"),
            review(2, "Another feedback", sentiment="positive"),
            *(review(i, f"Feedback {i}") for i in range(3, 7)),
        ]
        self.app, store, self.api, self.send = self.enterContext(app_fixture(reviews))
        sign_in(self.app, store, "admin")

    def _score_captions(self):
        explanation = next(
            expander for expander in self.app.expander if expander.label == "GIẢI THÍCH ĐIỂM SỐ"
        )
        return "\n".join(caption.value for caption in explanation.caption)

    def _open_analysis(self, review_id=1, **fields):
        def reply(method, url, **kwargs):
            if method == "GET" and url.endswith(f"/admin/reviews/{review_id}/analysis"):
                return response(data=_analysis_payload(review_id, **fields))
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        if review_id == 1:
            self.app.button(key="inspect_#1").click().run()
        else:
            self.app.button(key="nav_Feedback chi tiết").click().run()
            self.app.button(key=f"fb_select_#{review_id}").click().run()
        self.assertFalse(self.app.exception)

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
                        "topic_score": 0.7,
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
        caption_text = self._score_captions()
        self.assertIn("Điểm chủ đề: `0.7000`", caption_text)
        self.assertIn("`wifi` (+0.45)", caption_text)
        self.assertIn("Positive 91%", caption_text)
        self.assertIn("Facility 80%", caption_text)
        self.assertFalse(app.exception)

    def test_drawer_manual_override_sentiment_and_topic(self):
        app = self.app
        analysis = _analysis_payload(
            sentiment="negative",
            topic="lecturer",
            sentiment_score=-0.92,
            topic_score=0.4,
            model_name="bow_linear_svc",
            model_version="bow_linear_svc-v1:augmented",
            keywords=[{"term": "quá", "weight": 0.75}],
        )

        def reply(method, url, **kwargs):
            nonlocal analysis
            if method == "GET" and url.endswith("/admin/reviews/1/analysis"):
                return response(data=analysis)
            if method == "PATCH" and url.endswith("/admin/reviews/1"):
                payload = kwargs["json"]
                self.api.rows[0]["sentiment"] = payload["sentiment"]
                self.api.rows[0]["topic"] = payload["topic"]
                analysis = _analysis_payload(**payload)
                return response(data=self.api.rows[0])
            return self.api(method, url, **kwargs)

        self.send.side_effect = reply
        app.button(key="inspect_#1").click().run()
        self.assertIn("`quá` (+0.75)", self._score_captions())
        app.selectbox(key="fb_edit_sentiment_1").set_value("Positive").run()
        app.selectbox(key="fb_edit_topic_1").set_value("Curriculum").run()
        app.button(key="fb_edit_save_1").click().run()

        self.assertIn("Đã cập nhật thủ công: Sentiment **Positive**, Chủ đề **Curriculum**", app.success[0].value)
        self.assertEqual(self.api.rows[0]["sentiment"], "positive")
        self.assertEqual(self.api.rows[0]["topic"], "curriculum")
        patch_calls = [call for call in self.send.call_args_list if call.args[0] == "PATCH"]
        self.assertEqual(len(patch_calls), 1)
        self.assertEqual(patch_calls[0].kwargs["json"], {"sentiment": "positive", "topic": "curriculum"})
        self.assertEqual(self._score_captions(), "Nhãn được admin chỉnh sửa thủ công.")
        self.assertFalse(app.exception)

    def test_drawer_loads_persisted_scores_model_name_and_keywords(self):
        self._open_analysis(
            topic="lecturer",
            sentiment="negative",
            sentiment_score=-0.9234,
            topic_score=0.3125,
            model_name="bow_linear_svc",
            model_version="bow_linear_svc-v1:augmented",
            keywords=[{"term": "quá", "weight": 0.75}],
        )
        captions = self._score_captions()
        self.assertIn("Model: `bow_linear_svc`", captions)
        self.assertNotIn("bow_linear_svc-v1:augmented", captions)
        self.assertIn("Điểm cảm xúc: `-0.9234`", captions)
        self.assertIn("Điểm chủ đề: `0.3125`", captions)
        self.assertIn("`quá` (+0.75)", captions)

    def test_drawer_displays_zero_scores_and_falls_back_to_model_version(self):
        self._open_analysis(
            topic="lecturer",
            sentiment="neutral",
            sentiment_score=0.0,
            topic_score=0.0,
            model_version="bow_linear_svc-v1:augmented",
        )
        captions = self._score_captions()
        self.assertIn("Model: `bow_linear_svc-v1:augmented`", captions)
        self.assertIn("Điểm cảm xúc: `+0.0000`", captions)
        self.assertIn("Điểm chủ đề: `0.0000`", captions)

    def test_drawer_shows_empty_analysis_caption(self):
        self._open_analysis(review_id=3)
        self.assertEqual(self._score_captions(), "Dữ liệu hiện có chưa bao gồm điểm cảm xúc.")

    def test_drawer_distinguishes_legacy_partial_labels_from_manual(self):
        self.api.rows[0]["topic"] = None
        self._open_analysis(source="legacy", sentiment="negative")
        self.assertEqual(self._score_captions(), "Dữ liệu phân tích từ phiên bản trước.")

    def test_drawer_retains_legacy_keywords_without_labels_or_model(self):
        self._open_analysis(
            review_id=3,
            source="legacy",
            keywords=[{"term": "service", "weight": 0.6}],
        )
        self.assertEqual(
            self._score_captions(),
            "Dữ liệu phân tích từ phiên bản trước.\nTừ khoá nổi bật: `service` (+0.60)",
        )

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
