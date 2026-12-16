import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline

from ai.api import create_app
from ai.manager import extract_review_keywords
from ai.training import prepare_datasets, train_models


def _check_topic_score(prediction):
    first, second, *_ = sorted(prediction["topic_probabilities"].values(), reverse=True)
    assert 0 <= prediction["topic_score"] <= 1
    # The API rounds each probability independently of the margin.
    assert prediction["topic_score"] == pytest.approx(first - second, abs=0.00011)


def test_keywords_keep_mixed_ngrams_after_filtering():
    text = "không ít một the wifi"
    vectorizer = TfidfVectorizer(ngram_range=(1, 2)).fit([text])
    model = Pipeline([("features", vectorizer), ("classifier", "passthrough")])
    keywords = extract_review_keywords(model, text, "negative", top_k=2)
    assert {keyword.term for keyword in keywords} == {"wifi", "the wifi"}


def _make_raw_df() -> pd.DataFrame:
    samples = [
        ("Giảng viên giảng bài quá nhanh và khó hiểu", 0, 0),
        ("Thầy không nhiệt tình trả lời câu hỏi", 0, 0),
        ("Cô đọc slide hơi chán", 0, 0),
        ("Giảng viên đi trễ nhiều buổi", 0, 0),
        ("Đồ án môn học bình thường", 1, 1),
        ("Bài kiểm tra ở mức trung bình", 1, 1),
        ("Nội dung học trực tuyến tạm ổn", 1, 1),
        ("Thời hạn nộp bài tập chấp nhận được", 1, 1),
        ("Phòng thực hành máy tính rất hiện đại", 2, 2),
        ("Phòng học sạch sẽ và thoáng mát", 2, 2),
        ("Phòng thí nghiệm có thiết bị tốt", 2, 2),
        ("Wifi ở trường rất mạnh và ổn định", 2, 2),
        ("Dịch vụ hỗ trợ sinh viên rất tuyệt vời", 2, 3),
        ("Hoạt động ngoại khóa rất vui và bổ ích", 2, 3),
        ("Môi trường học tập thân thiện", 2, 3),
        ("Thủ tục hành chính nhanh gọn", 2, 3),
    ]
    rows = []
    idx = 0
    for split, repeat in [("train", 2), ("validation", 1), ("test", 1)]:
        for r in range(repeat):
            for text, sent, topic in samples:
                suffix = f" đợt {r + 1}" if repeat > 1 else ""
                rows.append(
                    {
                        "id": f"{split}_{idx:05d}",
                        "split": split,
                        "source": "uit_vsfc",
                        "text_raw": f"{text}{suffix}",
                        "sentiment": sent,
                        "topic": topic,
                    }
                )
                idx += 1
    return pd.DataFrame(rows)


def test_api_lifecycle_and_predict(tmp_path):
    raw_df = _make_raw_df()
    datasets_by_variant = prepare_datasets(raw_df, fixed_aug_n=4, verifier_path=None, seed=42)
    models = [
        "tfidf_linear_svc",
        "tfidf_naive_bayes",
        "tfidf_random_forest",
        "lsa_logreg",
        "wc_ridge",
        "tfidf_rbf_svc",
        "textcnn",
        "ensemble_soft",
    ]
    train_models(
        models,
        datasets_by_variant=datasets_by_variant,
        artifacts_dir=tmp_path,
        n_jobs=2,
        min_df=1,
        lsa_components=4,
        textcnn_epochs=2,
    )

    client = TestClient(create_app(artifacts_dir=tmp_path))

    # Health check
    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    assert health_resp.json() == {"status": "ok"}

    # List models -> all start unloaded
    list_resp = client.get("/v1/models")
    assert list_resp.status_code == 200
    listed = {item["model_name"]: item for item in list_resp.json()}
    assert set(listed) == set(models)
    assert listed["tfidf_linear_svc"]["status"] == "unloaded"
    assert listed["tfidf_linear_svc"]["device"] is None
    assert listed["textcnn"]["artifact_format"] == "torch"

    # Get single model -> unloaded, unknown or invalid -> 404
    assert client.get("/v1/models/tfidf_linear_svc").json()["status"] == "unloaded"
    assert client.get("/v1/models/nonexistent").status_code == 404
    assert client.get("/v1/models/..").status_code == 404

    # Path traversal protection on prewarm / delete
    for bad_name in ("../etc", "foo/bar", ".."):
        assert client.post("/v1/prewarm", json={"model_name": bad_name}).status_code == 404
    assert client.delete("/v1/models/nonexistent").status_code == 404

    # Idempotent delete while already unloaded
    sleep_del = client.delete("/v1/models/tfidf_linear_svc")
    assert sleep_del.status_code == 200
    assert sleep_del.json()["status"] == "unloaded"

    # Predict while unloaded -> 409 Conflict
    sleep_pred = client.post(
        "/v1/predict",
        json={"model_name": "tfidf_linear_svc", "text": "Thầy giảng bài rất hay"},
    )
    assert sleep_pred.status_code == 409

    sleep_batch = client.post(
        "/v1/predict/batch",
        json={"model_name": "tfidf_linear_svc", "texts": ["Thầy giảng bài rất hay"]},
    )
    assert sleep_batch.status_code == 409

    # Prewarm -> 200 and idempotent on second call
    assert client.post("/v1/prewarm", json={"model_name": "nonexistent"}).status_code == 404
    for _ in range(2):
        prewarm_resp = client.post("/v1/prewarm", json={"model_name": "tfidf_linear_svc"})
        assert prewarm_resp.status_code == 200
        prewarm_data = prewarm_resp.json()
        assert prewarm_data["status"] == "loaded"
        assert prewarm_data["device"] in {"cpu", "cuda", "mps"}

    assert client.get("/v1/models/tfidf_linear_svc").json()["status"] == "loaded"

    # Predict on both variants
    for variant in ("augmented", "uit_vsfc"):
        pred_resp = client.post(
            "/v1/predict",
            json={
                "model_name": "tfidf_linear_svc",
                "text": "Phòng thực hành sạch sẽ và hiện đại",
                "variant": variant,
                "top_k_keywords": 3,
            },
        )
        assert pred_resp.status_code == 200
        payload = pred_resp.json()
        assert payload["model_name"] == "tfidf_linear_svc"
        assert payload["variant"] == variant
        assert len(payload["model_version"]) <= 50
        assert payload["sentiment"] in {"negative", "neutral", "positive"}
        assert payload["topic"] in {"lecturer", "curriculum", "facility", "others"}
        assert -1.0 <= payload["sentiment_score"] <= 1.0
        _check_topic_score(payload)
        assert len(payload["keywords"]) <= 3

    # Edge-case inputs: emoji/punctuation-only -> 200 with empty keywords; blank/invalid -> 422
    for empty_tok_text in ("😀😀😀", "...", "không ít một và the"):
        edge_resp = client.post(
            "/v1/predict",
            json={"model_name": "tfidf_linear_svc", "text": empty_tok_text},
        )
        assert edge_resp.status_code == 200
        assert edge_resp.json()["keywords"] == []

    assert (
        client.post(
            "/v1/predict",
            json={"model_name": "tfidf_linear_svc", "text": "   "},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/predict",
            json={"model_name": "tfidf_linear_svc", "text": "Thầy dạy hay", "variant": "invalid"},
        ).status_code
        == 422
    )

    # Batch predict
    batch_resp = client.post(
        "/v1/predict/batch",
        json={
            "model_name": "tfidf_linear_svc",
            "texts": ["Giảng viên nhiệt tình", "Phòng học hơi nóng"],
        },
    )
    assert batch_resp.status_code == 200
    assert len(batch_resp.json()) == 2
    for prediction in batch_resp.json():
        _check_topic_score(prediction)

    # Prediction & keyword extraction across all other model families (including wc_ridge, rbf_svc, textcnn)
    for model_name in (
        "tfidf_naive_bayes",
        "tfidf_random_forest",
        "lsa_logreg",
        "wc_ridge",
        "tfidf_rbf_svc",
        "textcnn",
        "ensemble_soft",
    ):
        assert client.post("/v1/prewarm", json={"model_name": model_name}).status_code == 200
        for variant in ("augmented", "uit_vsfc"):
            resp = client.post(
                "/v1/predict",
                json={
                    "model_name": model_name,
                    "text": "Phòng thực hành máy tính rất hiện đại",
                    "variant": variant,
                    "top_k_keywords": 3,
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["sentiment"] in {"negative", "neutral", "positive"}
            assert data["topic"] in {"lecturer", "curriculum", "facility", "others"}
            assert -1.0 <= data["sentiment_score"] <= 1.0
            _check_topic_score(data)
        filtered = client.post(
            "/v1/predict", json={"model_name": model_name, "text": "không ít một và the"}
        )
        assert filtered.status_code == 200
        assert filtered.json()["keywords"] == []

    # Delete removes from the loaded cache (back to unloaded), keeps .pt / .joblib files on disk
    del_cnn = client.delete("/v1/models/textcnn")
    assert del_cnn.status_code == 200
    assert del_cnn.json()["status"] == "unloaded"
    assert (tmp_path / "textcnn" / "augmented_sentiment.pt").is_file()
    assert (
        client.post(
            "/v1/predict",
            json={"model_name": "textcnn", "text": "Thầy dạy hay"},
        ).status_code
        == 409
    )

    del_resp = client.delete("/v1/models/tfidf_linear_svc")
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "unloaded"
    assert del_resp.json()["device"] is None
    assert (tmp_path / "tfidf_linear_svc" / "augmented_sentiment.joblib").is_file()

    # Predict after unload -> 409 Conflict again
    after_unload = client.post(
        "/v1/predict",
        json={"model_name": "tfidf_linear_svc", "text": "Thầy dạy hay"},
    )
    assert after_unload.status_code == 409
