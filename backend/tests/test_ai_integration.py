import json
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select, update

from backend.auth.repository import SqlAlchemyUserRepository
from backend.auth.service import create_account
from backend.core.enums import UserRole
from backend.main import app
from backend.reviews import token_counts
from backend.reviews.ai_client import AiClient
from backend.reviews.models import AnalysisSource, ModelRun, Review, ReviewAnalysis, ReviewKeyword
from backend.reviews.repository import SqlAlchemyKeywordRepository, SqlAlchemyReviewRepository

from .review_helpers import save_prediction
from .test_auth import bearer_headers, login

PASSWORD = "ai-integration-password"


def _model_info_payload(model_name: str, *, status: str = "unloaded") -> dict[str, object]:
    return {
        "model_name": model_name,
        "status": status,
        "device": "cpu" if status == "loaded" else None,
        "artifact_format": "joblib",
        "variants": ["augmented", "uit_vsfc"],
        "tasks": ["sentiment", "topic"],
        "model_version": f"{model_name}:v1",
        "description": "Mock model",
        "metrics": None,
        "pilot_metrics": None,
    }


def _prediction_payload(
    model_name: str,
    text: str,
    *,
    variant: str = "augmented",
    keywords: list[dict[str, object]] | None = None,
    topic_score: float | None = None,
) -> dict[str, object]:
    return {
        "model_name": model_name,
        "variant": variant,
        "model_version": f"{model_name}:v1",
        "topic": "lecturer",
        "sentiment": "positive",
        "sentiment_score": 0.875,
        **({"topic_score": topic_score} if topic_score is not None else {}),
        "sentiment_probabilities": {"negative": 0.05, "neutral": 0.075, "positive": 0.875},
        "topic_probabilities": {
            "lecturer": 0.82,
            "curriculum": 0.1,
            "facility": 0.05,
            "others": 0.03,
        },
        "keywords": (
            keywords
            if keywords is not None
            else [{"term": "lecturer", "weight": 0.42}, {"term": text.split()[0], "weight": 0.25}]
        ),
    }


@pytest.fixture
async def actors(api_database, client):
    accounts = (("admin", UserRole.ADMIN), ("student", UserRole.USER))
    async with api_database.begin() as session:
        for name, role in accounts:
            await create_account(
                SqlAlchemyUserRepository(session), name, f"{name}@example.com", PASSWORD, role
            )
    tokens = {}
    for name, _ in accounts:
        data = (await login(client, f"{name}@example.com", PASSWORD)).json()["data"]
        tokens[name] = bearer_headers(data)
    return tokens


@pytest.fixture
async def ai_state(monkeypatch):
    monkeypatch.delenv("AI_SERVICE_URL", raising=False)
    monkeypatch.delenv("AI_DEFAULT_MODEL", raising=False)
    monkeypatch.delenv("AI_DEFAULT_VARIANT", raising=False)
    monkeypatch.setattr(app.state, "active_ai_model", None, raising=False)
    created_clients: list[httpx.AsyncClient] = []

    def install(handler):
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://ai.test")
        created_clients.append(http)
        ai_client = AiClient("http://ai.test", http_client=http)
        app.state.ai_client = ai_client
        return ai_client

    monkeypatch.setattr(app.state, "ai_client", None, raising=False)

    try:
        yield install
    finally:
        for http in created_clients:
            await http.aclose()


async def test_admin_ai_lifecycle_and_rbac(client, actors, ai_state):
    warmed: set[str] = set()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/v1/models":
            items = [
                _model_info_payload(name, status="loaded" if name in warmed else "unloaded")
                for name in ("tfidf_linear_svc", "textcnn")
            ]
            return httpx.Response(200, json=items)
        if request.method == "GET" and request.url.path.startswith("/v1/models/"):
            name = request.url.path.removeprefix("/v1/models/")
            if name not in {"tfidf_linear_svc", "textcnn"}:
                return httpx.Response(404, json={"detail": f"Unknown model '{name}'"})
            return httpx.Response(
                200,
                json=_model_info_payload(name, status="loaded" if name in warmed else "unloaded"),
            )
        if request.method == "POST" and request.url.path == "/v1/prewarm":
            name = json.loads(request.content)["model_name"]
            if name not in {"tfidf_linear_svc", "textcnn"}:
                return httpx.Response(404, json={"detail": f"Unknown model '{name}'"})
            warmed.add(name)
            return httpx.Response(200, json=_model_info_payload(name, status="loaded"))
        if request.method == "DELETE" and request.url.path.startswith("/v1/models/"):
            name = request.url.path.removeprefix("/v1/models/")
            if name not in {"tfidf_linear_svc", "textcnn"}:
                return httpx.Response(404, json={"detail": f"Unknown model '{name}'"})
            warmed.discard(name)
            return httpx.Response(200, json=_model_info_payload(name, status="unloaded"))
        return httpx.Response(500, json={"detail": "Unexpected path"})

    ai_state(handler)
    admin = actors["admin"]
    student = actors["student"]

    for method, url, kwargs in (
        ("GET", "/admin/ai/models", {}),
        ("GET", "/admin/ai/models/tfidf_linear_svc", {}),
        ("POST", "/admin/ai/prewarm", {"json": {"model_name": "tfidf_linear_svc"}}),
        ("DELETE", "/admin/ai/models/tfidf_linear_svc", {}),
        ("POST", "/admin/reviews/analyze", {"json": {}}),
    ):
        resp = await client.request(method, url, headers=student, **kwargs)
        assert resp.status_code == 403

    prewarm = await client.post(
        "/admin/ai/prewarm", json={"model_name": "tfidf_linear_svc"}, headers=admin
    )
    assert prewarm.status_code == 200
    assert prewarm.json()["data"]["status"] == "loaded"
    assert prewarm.json()["data"]["is_active"] is True

    listing = await client.get("/admin/ai/models", headers=admin)
    assert listing.status_code == 200
    by_name = {item["model_name"]: item for item in listing.json()["data"]}
    assert by_name["tfidf_linear_svc"]["is_active"] is True
    assert by_name["textcnn"]["is_active"] is False

    detail = await client.get("/admin/ai/models/tfidf_linear_svc", headers=admin)
    assert detail.status_code == 200
    assert detail.json()["data"]["is_active"] is True

    unloaded = await client.delete("/admin/ai/models/tfidf_linear_svc", headers=admin)
    assert unloaded.status_code == 200
    assert unloaded.json()["data"]["status"] == "unloaded"
    assert unloaded.json()["data"]["is_active"] is False

    listing_after = await client.get("/admin/ai/models", headers=admin)
    assert all(not item["is_active"] for item in listing_after.json()["data"])

    missing = await client.get("/admin/ai/models/unknown_model", headers=admin)
    assert missing.status_code == 404
    assert missing.json()["code"] == "AI_404_MODEL_NOT_FOUND"

    invalid_name = await client.get("/admin/ai/models/bad..name", headers=admin)
    assert invalid_name.status_code == 404
    assert invalid_name.json()["code"] == "AI_404_MODEL_NOT_FOUND"


async def test_admin_ai_unreachable_returns_503(client, actors, ai_state):
    def broken_handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    ai_state(broken_handler)
    resp = await client.get("/admin/ai/models", headers=actors["admin"])
    assert resp.status_code == 503
    assert resp.json()["code"] == "AI_503_SERVICE_UNAVAILABLE"


async def test_create_review_inline_analysis_and_fail_open(
    client, api_database, actors, ai_state, monkeypatch
):
    student = actors["student"]
    body = {"review_text": "Giang vien nhiet tinh va ro rang", "module_type": "M01"}

    # 1. Unconfigured AI service -> fail open, review still created
    created_unconfigured = await client.post("/reviews", json=body, headers=student)
    assert created_unconfigured.status_code == 201
    assert created_unconfigured.json()["data"]["sentiment"] is None
    assert created_unconfigured.json()["data"]["topic"] is None

    # 2. Sleeping model (409) -> fail open
    def sleeping_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"detail": "Model is sleep"})

    ai_state(sleeping_handler)
    app.state.active_ai_model = "tfidf_linear_svc"
    created_sleeping = await client.post("/reviews", json=body, headers=student)
    assert created_sleeping.status_code == 201
    assert created_sleeping.json()["data"]["sentiment"] is None

    # 3. Network timeout -> fail open
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    ai_state(timeout_handler)
    app.state.active_ai_model = "tfidf_linear_svc"
    created_timeout = await client.post("/reviews", json=body, headers=student)
    assert created_timeout.status_code == 201
    assert created_timeout.json()["data"]["sentiment"] is None

    # 4. Pre-warmed model succeeds -> persists analysis + deduplicated keywords
    def ok_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["model_name"] == "tfidf_linear_svc"
        return httpx.Response(
            200,
            json=_prediction_payload(
                payload["model_name"],
                payload["text"],
                variant=payload["variant"],
                keywords=[
                    {"term": "nhiet tinh", "weight": 0.55},
                    {"term": "nhiet tinh", "weight": 0.10},
                    {"term": "   ", "weight": 0.2},
                    {"term": "giang vien", "weight": 0.35},
                ],
            ),
        )

    ai_state(ok_handler)
    app.state.active_ai_model = "tfidf_linear_svc"
    created_ok = await client.post("/reviews", json=body, headers=student)
    assert created_ok.status_code == 201
    data = created_ok.json()["data"]
    assert data["sentiment"] == "positive"
    assert data["topic"] == "lecturer"

    async with api_database() as session:
        stored, run, kws = await SqlAlchemyKeywordRepository(session).get_review_analysis(
            data["id"]
        )
        assert run.model_version == "tfidf_linear_svc:v1"
        assert stored.sentiment_score == Decimal("0.8750")
        assert stored.topic_score is None
        assert [(k.term, k.tfidf_weight) for k in kws] == [
            ("nhiet tinh", Decimal("0.550000")),
            ("giang vien", Decimal("0.350000")),
        ]


async def test_batch_analyze_reviews_and_error_cases(
    client, api_database, actors, ai_state, monkeypatch
):
    student = actors["student"]
    admin = actors["admin"]

    # Create 3 unanalyzed reviews while AI is unconfigured
    created_ids = []
    for idx in range(3):
        resp = await client.post(
            "/reviews",
            json={"review_text": f"Review number {idx}", "module_type": "M02"},
            headers=student,
        )
        assert resp.status_code == 201
        created_ids.append(resp.json()["data"]["id"])

    # No active/default model and none in body -> 409
    ai_state(lambda _: httpx.Response(200, json=[]))
    no_model = await client.post("/admin/reviews/analyze", json={}, headers=admin)
    assert no_model.status_code == 409
    assert no_model.json()["code"] == "AI_409_MODEL_NOT_LOADED"

    # Validation errors for invalid limit or extra fields
    assert (
        await client.post("/admin/reviews/analyze", json={"limit": 0}, headers=admin)
    ).status_code == 422
    assert (
        await client.post("/admin/reviews/analyze", json={"analyze_all": True}, headers=admin)
    ).status_code == 422

    # Install mock AI that handles batch predictions and records calls
    batch_calls = 0

    def batch_handler(request: httpx.Request) -> httpx.Response:
        nonlocal batch_calls
        if request.method == "POST" and request.url.path == "/v1/predict/batch":
            batch_calls += 1
            payload = json.loads(request.content)
            return httpx.Response(
                200,
                json=[
                    _prediction_payload(payload["model_name"], text, variant=payload["variant"])
                    for text in payload["texts"]
                ],
            )
        return httpx.Response(404, json={"detail": "Not found"})

    ai_state(batch_handler)
    app.state.active_ai_model = "tfidf_linear_svc"

    # First batch: limit=2 -> 2 analyzed, 1 remaining
    first = await client.post("/admin/reviews/analyze", json={"limit": 2}, headers=admin)
    assert first.status_code == 200
    assert first.json()["data"] == {
        "model_name": "tfidf_linear_svc",
        "variant": "augmented",
        "model_version": "tfidf_linear_svc:v1",
        "analyzed_count": 2,
        "remaining_unanalyzed": 1,
    }

    # Second batch: default limit -> remaining 1 analyzed, 0 remaining
    second = await client.post("/admin/reviews/analyze", json={}, headers=admin)
    assert second.status_code == 200
    assert second.json()["data"]["analyzed_count"] == 1
    assert second.json()["data"]["remaining_unanalyzed"] == 0

    # Third batch: queue is empty -> 0 analyzed, does not call AI
    third = await client.post("/admin/reviews/analyze", json={}, headers=admin)
    assert third.status_code == 200
    assert third.json()["data"]["analyzed_count"] == 0
    assert third.json()["data"]["remaining_unanalyzed"] == 0
    assert batch_calls == 2

    async with api_database() as session:
        assert await SqlAlchemyReviewRepository(session).count_unanalyzed() == 0
        runs = (await session.scalars(select(ModelRun))).all()
        assert len(runs) == 1
        run = runs[0]
        assert run.model_version == "tfidf_linear_svc:v1"
        analyses = (await session.scalars(select(ReviewAnalysis))).all()
        assert {row.review_id for row in analyses} == set(created_ids)
        assert {(row.run_id, row.sentiment, row.topic) for row in analyses} == {
            (run.id, "positive", "lecturer")
        }


async def test_single_and_batch_repredict_by_review_ids(client, api_database, actors, ai_state):
    student = actors["student"]
    admin = actors["admin"]

    r1 = await client.post(
        "/reviews",
        json={"review_text": "Phong hoc hoi nong", "module_type": "M01"},
        headers=student,
    )
    r2 = await client.post(
        "/reviews",
        json={"review_text": "Tai lieu de hieu", "module_type": "M02"},
        headers=student,
    )
    id1, id2 = r1.json()["data"]["id"], r2.json()["data"]["id"]

    # Pre-populate id1 with an old prediction
    async with api_database.begin() as session:
        await save_prediction(
            SqlAlchemyReviewRepository(session),
            id1,
            "others",
            "neutral",
            0.0,
            "old:v0",
            [("old", 0.1)],
        )

    # Regular user cannot call single-review analyze
    assert (
        await client.post(f"/admin/reviews/{id1}/analyze", json={}, headers=student)
    ).status_code == 403

    # Missing review returns 404
    assert (
        await client.post("/admin/reviews/999999/analyze", json={}, headers=admin)
    ).status_code == 404

    # No active or requested model returns 409
    ai_state(lambda _: httpx.Response(200, json=[]))
    no_model = await client.post(f"/admin/reviews/{id1}/analyze", json={}, headers=admin)
    assert no_model.status_code == 409
    assert no_model.json()["code"] == "AI_409_MODEL_NOT_LOADED"

    def predict_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if request.url.path == "/v1/predict":
            return httpx.Response(
                200,
                json={
                    **_prediction_payload(
                        payload["model_name"],
                        payload["text"],
                        variant=payload["variant"],
                        keywords=[{"term": "phong hoc", "weight": 0.6}],
                    ),
                    "topic": "facility",
                    "sentiment": "negative",
                    "sentiment_score": -0.75,
                    "topic_score": 0.62451,
                },
            )
        if request.url.path == "/v1/predict/batch":
            return httpx.Response(
                200,
                json=[
                    _prediction_payload(payload["model_name"], text, variant=payload["variant"])
                    for text in payload["texts"]
                ],
            )
        return httpx.Response(404, json={"detail": "Not found"})

    ai_state(predict_handler)

    # Single-review re-predict with chosen model
    single = await client.post(
        f"/admin/reviews/{id1}/analyze",
        json={"model_name": "textcnn", "variant": "uit_vsfc"},
        headers=admin,
    )
    assert single.status_code == 200
    assert single.json()["data"] == {
        "review_id": id1,
        "model_name": "textcnn",
        "variant": "uit_vsfc",
        "model_version": "textcnn:v1",
        "topic": "facility",
        "sentiment": "negative",
        "sentiment_score": -0.75,
        "topic_score": 0.6245,
        "sentiment_probabilities": {"negative": 0.05, "neutral": 0.075, "positive": 0.875},
        "topic_probabilities": {
            "lecturer": 0.82,
            "curriculum": 0.1,
            "facility": 0.05,
            "others": 0.03,
        },
        "keywords": [{"term": "phong hoc", "weight": 0.6}],
    }

    async with api_database() as session:
        row, run, kws = await SqlAlchemyKeywordRepository(session).get_review_analysis(id1)
        assert row.topic == "facility"
        assert row.sentiment == "negative"
        assert row.topic_score == Decimal("0.6245")
        assert run.model_version == "textcnn:v1"
        assert [(k.term, k.tfidf_weight) for k in kws] == [("phong hoc", Decimal("0.600000"))]

    # Batch re-predict explicit review_ids (including already-analyzed id1)
    repredict_batch = await client.post(
        "/admin/reviews/analyze",
        json={"model_name": "tfidf_ridge", "review_ids": [id1, id2]},
        headers=admin,
    )
    assert repredict_batch.status_code == 200
    assert repredict_batch.json()["data"] == {
        "model_name": "tfidf_ridge",
        "variant": "augmented",
        "model_version": "tfidf_ridge:v1",
        "analyzed_count": 2,
        "remaining_unanalyzed": 0,
    }


async def test_admin_manual_label_override(client, api_database, actors):
    student = actors["student"]
    admin = actors["admin"]

    created = await client.post(
        "/reviews",
        json={"review_text": "Can sua lai giao trinh", "module_type": "M03"},
        headers=student,
    )
    review_id = created.json()["data"]["id"]

    # Regular user forbidden
    assert (
        await client.patch(
            f"/admin/reviews/{review_id}",
            json={"sentiment": "negative", "topic": "curriculum"},
            headers=student,
        )
    ).status_code == 403

    # Missing review -> 404
    assert (
        await client.patch(
            "/admin/reviews/999999",
            json={"sentiment": "negative", "topic": "curriculum"},
            headers=admin,
        )
    ).status_code == 404

    # Invalid payload -> 422
    assert (
        await client.patch(
            f"/admin/reviews/{review_id}",
            json={"sentiment": "unknown", "topic": "curriculum"},
            headers=admin,
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/admin/reviews/{review_id}",
            json={"sentiment": "positive", "topic": "curriculum", "extra": 1},
            headers=admin,
        )
    ).status_code == 422

    # Admin updates sentiment and topic
    updated = await client.patch(
        f"/admin/reviews/{review_id}",
        json={"sentiment": "positive", "topic": "curriculum"},
        headers=admin,
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["sentiment"] == "positive"
    assert updated.json()["data"]["topic"] == "curriculum"

    async with api_database() as session:
        stored, run, _ = await SqlAlchemyKeywordRepository(session).get_review_analysis(review_id)
        assert stored.sentiment == "positive"
        assert stored.topic == "curriculum"
        assert stored.run_id is run is None
        assert stored.sentiment_score is stored.topic_score is None
        assert await SqlAlchemyReviewRepository(session).count_unanalyzed() == 0


async def test_import_confirm_auto_analyzes_and_fails_open(client, api_database, actors, ai_state):
    admin = actors["admin"]
    async with api_database() as session:
        user_id = (await SqlAlchemyUserRepository(session).find_by_email("student@example.com")).id

    csv_body = (
        "user_id,review_text,module_type,timestamp\n"
        f"{user_id},Giang vien nhiet tinh,M01,\n"
        f"{user_id},Phong lab hoi nong,M02,\n"
    ).encode()

    # 1. Pre-warmed model active -> auto-analyzes during confirm and saves keywords
    batch_calls = 0

    def ok_handler(request: httpx.Request) -> httpx.Response:
        nonlocal batch_calls
        if request.url.path == "/v1/predict/batch":
            batch_calls += 1
            payload = json.loads(request.content)
            return httpx.Response(
                200,
                json=[
                    _prediction_payload(
                        payload["model_name"],
                        text,
                        variant=payload["variant"],
                        keywords=[{"term": f"kw-{idx}", "weight": 0.4}],
                        topic_score=0.721,
                    )
                    for idx, text in enumerate(payload["texts"])
                ],
            )
        return httpx.Response(404, json={"detail": "Not found"})

    ai_state(ok_handler)
    app.state.active_ai_model = "tfidf_linear_svc"

    headers = {**admin, "Content-Type": "text/csv", "Idempotency-Key": str(uuid4())}
    confirmed = await client.post("/admin/imports/confirm", headers=headers, content=csv_body)
    assert confirmed.status_code == 200
    assert confirmed.json()["data"] == {
        "count": 2,
        "module_counts": {"M01": 1, "M02": 1},
        "unanalyzed_count": 0,
    }

    retried = await client.post("/admin/imports/confirm", headers=headers, content=csv_body)
    assert retried.json() == confirmed.json()
    assert batch_calls == 1

    async with api_database() as session:
        rows = await SqlAlchemyReviewRepository(session).list_filtered()
        assert len(rows) == 2
        assert await SqlAlchemyReviewRepository(session).count_unanalyzed() == 0
        for idx, review in enumerate(reversed(rows)):
            analysis, run, terms = await SqlAlchemyKeywordRepository(session).get_review_analysis(
                review.id
            )
            assert (analysis.sentiment, analysis.topic) == ("positive", "lecturer")
            assert analysis.topic_score == Decimal("0.7210")
            assert run.model_version == "tfidf_linear_svc:v1"
            assert [(k.term, k.tfidf_weight) for k in terms] == [(f"kw-{idx}", Decimal("0.400000"))]

    # 2. AI sleeping (409) -> fail open, rows still saved as unanalyzed
    ai_state(lambda _: httpx.Response(409, json={"detail": "Model is sleep"}))
    app.state.active_ai_model = "tfidf_linear_svc"
    fallback = await client.post(
        "/admin/imports/confirm",
        headers={**admin, "Content-Type": "text/csv"},
        content=csv_body,
    )
    assert fallback.status_code == 200
    assert fallback.json()["data"]["unanalyzed_count"] == 2


async def test_get_review_analysis_returns_persisted_score_and_keywords(
    client, api_database, actors, ai_state
):
    student = actors["student"]
    admin = actors["admin"]

    def ok_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/predict":
            payload = json.loads(request.content)
            return httpx.Response(
                200,
                json=_prediction_payload(
                    payload["model_name"],
                    payload["text"],
                    variant=payload["variant"],
                    keywords=[{"term": "nhiet tinh", "weight": 0.55}],
                    topic_score=0.721,
                ),
            )
        return httpx.Response(404, json={"detail": "Not found"})

    ai_state(ok_handler)
    app.state.active_ai_model = "tfidf_linear_svc"

    created = await client.post(
        "/reviews",
        json={"review_text": "Giang vien rat nhiet tinh", "module_type": "M01"},
        headers=student,
    )
    assert created.status_code == 201
    review_id = created.json()["data"]["id"]

    # Regular user forbidden
    assert (
        await client.get(f"/admin/reviews/{review_id}/analysis", headers=student)
    ).status_code == 403
    # Missing review -> 404
    assert (await client.get("/admin/reviews/999999/analysis", headers=admin)).status_code == 404

    detail = await client.get(f"/admin/reviews/{review_id}/analysis", headers=admin)
    assert detail.status_code == 200
    assert detail.json()["data"] == {
        "review_id": review_id,
        "topic": "lecturer",
        "sentiment": "positive",
        "sentiment_score": 0.875,
        "topic_score": 0.721,
        "model_name": "tfidf_linear_svc",
        "model_version": "tfidf_linear_svc:v1",
        "keywords": [{"term": "nhiet tinh", "weight": 0.55}],
    }

    # The override takes precedence over the AI result.
    await client.patch(
        f"/admin/reviews/{review_id}",
        json={"sentiment": "neutral", "topic": "others"},
        headers=admin,
    )
    after_manual = await client.get(f"/admin/reviews/{review_id}/analysis", headers=admin)
    assert after_manual.status_code == 200
    assert after_manual.json()["data"] == {
        "review_id": review_id,
        "topic": "others",
        "sentiment": "neutral",
        "sentiment_score": None,
        "topic_score": None,
        "model_name": None,
        "model_version": None,
        "keywords": [],
    }
    async with api_database() as session:
        analyses = (await session.scalars(select(ReviewAnalysis).order_by(ReviewAnalysis.id))).all()
        assert analyses[0].run_id is not None
        assert analyses[0].topic_score == Decimal("0.7210")
        assert analyses[1].run_id is None
        assert list(await session.scalars(select(ReviewKeyword.term))) == ["nhiet tinh"]


async def test_dashboard_top_keywords_and_urgent_ranking(client, api_database, actors):
    student = actors["student"]
    admin = actors["admin"]

    specs = [
        (
            "Slide hoi cham",
            "M01",
            "lecturer",
            "negative",
            -0.30,
            [("chậm", 0.4), ("slide", 0.3)],
        ),
        (
            "Deadline qua cham va kho",
            "M02",
            "curriculum",
            "negative",
            -0.95,
            [("chậm", 0.8), ("deadline", 0.7)],
        ),
        ("Phong lab nong", "M01", "facility", "negative", None, []),
        ("Giang vien rat hay", "M01", "lecturer", "positive", 0.90, [("hay", 0.9)]),
    ]
    ids = []
    for text, module_type, topic, sentiment, score, keywords in specs:
        created = await client.post(
            "/reviews",
            json={"review_text": text, "module_type": module_type},
            headers=student,
        )
        assert created.status_code == 201
        rid = created.json()["data"]["id"]
        ids.append(rid)
        async with api_database.begin() as session:
            repo = SqlAlchemyReviewRepository(session)
            if len(ids) == 1:
                await save_prediction(
                    repo, rid, topic, sentiment, -1, "old:v1", [("chậm", 0.9), ("stale", 0.8)]
                )
            if score is None:
                await repo.update_labels(rid, topic=topic, sentiment=sentiment)
            else:
                await save_prediction(repo, rid, topic, sentiment, score, "test:v1", keywords)

    # Regular user forbidden
    assert (await client.get("/admin/keywords/top", headers=student)).status_code == 403
    assert (await client.get("/admin/reviews/urgent", headers=student)).status_code == 403

    # Top-k keywords for negative reviews: chậm (2), deadline (1, 0.7) > slide (1, 0.3)
    top = await client.get("/admin/keywords/top?sentiment=negative&limit=2", headers=admin)
    assert top.status_code == 200
    assert top.json()["data"] == [
        {"term": "chậm", "review_count": 2, "total_weight": 1.2},
        {"term": "deadline", "review_count": 1, "total_weight": 0.7},
    ]

    # Filter top keywords by module_type
    top_m01 = await client.get(
        "/admin/keywords/top?sentiment=negative&module_type=M01&limit=5", headers=admin
    )
    assert top_m01.status_code == 200
    assert [item["term"] for item in top_m01.json()["data"]] == ["chậm", "slide"]

    # Urgent negative reviews ranked strictly by sentiment_score ASC NULLS LAST
    urgent = await client.get("/admin/reviews/urgent?limit=5", headers=admin)
    assert urgent.status_code == 200
    urgent_data = urgent.json()["data"]
    assert [item["id"] for item in urgent_data] == [ids[1], ids[0], ids[2]]
    assert [item["sentiment_score"] for item in urgent_data] == [-0.95, -0.3, None]

    # Filters on urgent endpoint
    urgent_m01 = await client.get(
        "/admin/reviews/urgent?module_type=M01&topic=facility", headers=admin
    )
    assert urgent_m01.status_code == 200
    assert [item["id"] for item in urgent_m01.json()["data"]] == [ids[2]]

    urgent_query = await client.get("/admin/reviews/urgent?query=Deadline", headers=admin)
    assert urgent_query.status_code == 200
    assert [item["id"] for item in urgent_query.json()["data"]] == [ids[1]]


async def test_negative_review_token_counts_contract(client, actors):
    url = "/admin/keywords/negative-review-counts"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=actors["student"])).status_code == 403

    admin = actors["admin"]
    for limit in ("0", "51", "invalid"):
        response = await client.get(url, params={"limit": limit}, headers=admin)
        assert response.status_code == 422
        assert response.json()["code"] == "SYS_422_VALIDATION_ERROR"

    response = await client.get(url, headers=admin)
    assert response.status_code == 200
    assert response.json() == {"code": "SYS_200_OK", "message": "Success", "data": []}


def test_negative_review_token_counts_reuse_large_corpus(monkeypatch):
    texts = [f"review_{index:05}" for index in range(16_385)]
    processed = []

    def track(text, *, drop_stopwords):
        assert drop_stopwords is False
        processed.append(text)
        return f"shared shared {text}"

    monkeypatch.setattr(token_counts, "_counter", token_counts._ReviewTokenCounter())
    monkeypatch.setattr(token_counts, "preprocess_text", track)

    initial = token_counts.count_review_tokens(texts, limit=2)
    assert [(row.term, row.review_count) for row in initial] == [
        ("shared", 16_385),
        ("review_00000", 1),
    ]
    assert len(processed) == 16_385

    assert token_counts.count_review_tokens(texts, limit=2) == initial
    assert len(processed) == 16_385
    assert token_counts.count_review_tokens(reversed(texts), limit=1) == initial[:1]
    assert len(processed) == 16_385

    duplicate = token_counts.count_review_tokens([*texts, texts[1]], limit=2)
    assert [(row.term, row.review_count) for row in duplicate] == [
        ("shared", 16_386),
        ("review_00001", 2),
    ]
    assert len(processed) == 16_385

    edited_text = "edited"
    changed = token_counts.count_review_tokens([*texts[1:], edited_text], limit=2)
    assert [(row.term, row.review_count) for row in changed] == [
        ("shared", 16_385),
        (edited_text, 1),
    ]
    assert processed[16_385:] == [edited_text]


async def test_negative_review_token_counts_follow_current_reviews(
    client, api_database, actors, ai_state, monkeypatch
):
    url = "/admin/keywords/negative-review-counts"
    admin = actors["admin"]
    student = actors["student"]
    labels = {"sentiment": "negative", "topic": "lecturer"}

    async def submit(text, module="M01"):
        response = await client.post(
            "/reviews", json={"review_text": text, "module_type": module}, headers=student
        )
        assert response.status_code == 201
        return response.json()["data"]["id"]

    ai_text = "KO KO khó hiểu!"
    legacy_text = "không deadline"
    manual_text = "không chậm"
    seeded = await submit(ai_text, "M02")
    legacy = await submit(legacy_text)
    manual = await submit(manual_text)
    superseded = await submit("stale")
    deleted = await submit("wifi wifi")
    await submit("pending")
    async with api_database.begin() as session:
        reviews = SqlAlchemyReviewRepository(session)
        for review_id in (seeded, superseded, deleted):
            await save_prediction(
                reviews, review_id, "lecturer", "negative", -0.7, "v1", [("shortlist", 0.4)]
            )
        await reviews.update_labels(superseded, topic="lecturer", sentiment="positive")
        await reviews.soft_delete(deleted)
        session.add(
            ReviewAnalysis(review_id=legacy, source=AnalysisSource.LEGACY, sentiment="negative")
        )
        await session.execute(
            update(Review).where(Review.id == seeded).values(seed_source_id="test_1")
        )
    assert (await client.patch(f"/admin/reviews/{manual}", json=labels, headers=admin)).is_success

    processed = []
    preprocess = token_counts.preprocess_text

    def track(text, *, drop_stopwords):
        assert drop_stopwords is False
        processed.append(text)
        return preprocess(text, drop_stopwords=drop_stopwords)

    monkeypatch.setattr(token_counts, "_counter", token_counts._ReviewTokenCounter())
    monkeypatch.setattr(token_counts, "preprocess_text", track)

    initial = await client.get(url, headers=admin)
    assert initial.status_code == 200
    expected = [
        {"term": "không", "review_count": 3},
        {"term": "!", "review_count": 1},
        {"term": "chậm", "review_count": 1},
        {"term": "deadline", "review_count": 1},
        {"term": "khó_hiểu", "review_count": 1},
    ]
    assert initial.json()["data"] == expected
    assert sorted(processed) == sorted([ai_text, legacy_text, manual_text])

    warm = await client.get(url, params={"limit": 2}, headers=admin)
    assert warm.json()["data"] == expected[:2]
    assert len(processed) == 3
    top = await client.get("/admin/keywords/top?sentiment=negative", headers=admin)
    assert top.json()["data"] == [{"term": "shortlist", "review_count": 1, "total_weight": 0.4}]

    new_text = "không khó hiểu"
    new = await submit(new_text)
    assert (await client.patch(f"/admin/reviews/{new}", json=labels, headers=admin)).is_success
    added = await client.get(url, params={"limit": 2}, headers=admin)
    assert added.json()["data"] == [
        {"term": "không", "review_count": 4},
        {"term": "khó_hiểu", "review_count": 2},
    ]
    assert processed[3:] == [new_text]

    edited_text = "deadline deadline"
    async with api_database.begin() as session:
        reviews = SqlAlchemyReviewRepository(session)
        await reviews.update_labels(manual, topic="lecturer", sentiment="positive")
        await session.execute(update(Review).where(Review.id == legacy).values(content=edited_text))
    changed = await client.get(url, params={"limit": 50}, headers=admin)
    assert changed.json()["data"] == [
        {"term": "khó_hiểu", "review_count": 2},
        {"term": "không", "review_count": 2},
        {"term": "!", "review_count": 1},
        {"term": "deadline", "review_count": 1},
    ]
    assert processed[3:] == [new_text, edited_text]

    async with api_database.begin() as session:
        await SqlAlchemyReviewRepository(session).soft_delete(seeded)
    deleted = await client.get(url, headers=admin)
    assert deleted.json()["data"] == [
        {"term": "deadline", "review_count": 1},
        {"term": "khó_hiểu", "review_count": 1},
        {"term": "không", "review_count": 1},
    ]
    assert processed[3:] == [new_text, edited_text]
