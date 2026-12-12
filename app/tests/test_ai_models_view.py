import unittest

import httpx

from login_helper import app_fixture, review, sign_in, sign_out
from test_auth_client import response


def _model_payload(name, *, status="unloaded", is_active=False, artifact_format="joblib"):
    return {
        "model_name": name,
        "status": status,
        "device": "cpu" if status == "loaded" else None,
        "artifact_format": artifact_format,
        "variants": ["augmented", "uit_vsfc"],
        "tasks": ["sentiment", "topic"],
        "model_version": f"{name}:v1",
        "description": f"Description for {name}",
        "metrics": {
            "augmented": {
                "sentiment": {"macro_f1": 0.85},
                "topic": {"macro_f1": 0.87},
            }
        },
        "pilot_metrics": None,
        "is_active": is_active,
    }


class AiModelsViewTest(unittest.TestCase):
    def test_sidebar_menu_visibility_by_role(self):
        app, store, _, _ = self.enterContext(app_fixture())
        sign_in(app, store, "user")
        self.assertNotIn("Quản lý AI", [button.label for button in app.sidebar.button])
        sign_out(app)

        sign_in(app, store, "admin")
        self.assertIn("Quản lý AI", [button.label for button in app.sidebar.button])

    def test_prewarm_and_unload_flow(self):
        app, store, api, send = self.enterContext(app_fixture())
        warmed = set()
        active_model = None

        def reply(method, url, **kwargs):
            nonlocal active_model
            if method == "GET" and url.endswith("/admin/ai/models"):
                return response(
                    data=[
                        _model_payload(
                            name,
                            status="loaded" if name in warmed else "unloaded",
                            is_active=(name == active_model),
                            artifact_format="torch" if name == "textcnn" else "joblib",
                        )
                        for name in ("tfidf_linear_svc", "textcnn")
                    ]
                )
            if method == "POST" and url.endswith("/admin/ai/prewarm"):
                name = kwargs["json"]["model_name"]
                warmed.add(name)
                active_model = name
                return response(data=_model_payload(name, status="loaded", is_active=True))
            if method == "DELETE" and "/admin/ai/models/" in url:
                name = url.rsplit("/", 1)[-1]
                warmed.discard(name)
                if active_model == name:
                    active_model = None
                return response(data=_model_payload(name, status="unloaded", is_active=False))
            return api(method, url, **kwargs)

        send.side_effect = reply
        sign_in(app, store, "admin")
        app.button(key="nav_Quản lý AI").click().run()

        self.assertEqual(app.title[0].value, "Quản lý AI")
        self.assertEqual(app.button(key="ai_prewarm_btn").label, "Nạp model")
        self.assertEqual(app.button(key="ai_unload_btn").label, "Gỡ khỏi bộ nhớ")
        self.assertTrue(app.button(key="ai_unload_btn").disabled)
        self.assertFalse(any(b.key == "ai_batch_btn" for b in app.button))
        html = "\n".join(item.body for item in app.get("html"))
        self.assertIn("tfidf_linear_svc", html)
        self.assertIn("textcnn", html)

        # Pre-warm selected model
        app.button(key="ai_prewarm_btn").click().run()
        self.assertIn("Đã nạp và chọn model `tfidf_linear_svc`", app.success[0].value)
        self.assertFalse(app.button(key="ai_unload_btn").disabled)

        # Unload model
        app.button(key="ai_unload_btn").click().run()
        self.assertIn("Đã gỡ model `tfidf_linear_svc` khỏi bộ nhớ", app.success[0].value)
        self.assertTrue(app.button(key="ai_unload_btn").disabled)
        self.assertFalse(app.exception)

    def test_ai_service_unavailable_shows_clear_error(self):
        app, store, api, send = self.enterContext(app_fixture())

        def reply(method, url, **kwargs):
            if url.endswith("/admin/ai/models"):
                return httpx.Response(503, json={"code": "AI_503_SERVICE_UNAVAILABLE"})
            return api(method, url, **kwargs)

        send.side_effect = reply
        sign_in(app, store, "admin")
        app.button(key="nav_Quản lý AI").click().run()

        self.assertIn("Dịch vụ AI hiện chưa sẵn sàng", app.error[0].value)
        self.assertFalse(app.exception)
