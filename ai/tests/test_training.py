import json

import pandas as pd

from ai.models import DATASET_VARIANTS, TASKS
from ai.training import cv_leaderboard, evaluate_cv, prepare_datasets, train_models


def build_synthetic_raw_df() -> pd.DataFrame:
    samples = [
        # negative (0), lecturer (0)
        ("Giảng viên giảng bài quá nhanh và khó hiểu", 0, 0),
        ("Thầy không nhiệt tình trả lời câu hỏi", 0, 0),
        ("Cô đọc slide hơi chán", 0, 0),
        ("Giảng viên đi trễ nhiều buổi", 0, 0),
        # neutral (1), curriculum (1)
        ("Đồ án môn học bình thường", 1, 1),
        ("Bài kiểm tra ở mức trung bình", 1, 1),
        ("Nội dung học trực tuyến tạm ổn", 1, 1),
        ("Thời hạn nộp bài tập chấp nhận được", 1, 1),
        # positive (2), facility (2)
        ("Phòng thực hành máy tính rất hiện đại", 2, 2),
        ("Phòng học sạch sẽ và thoáng mát", 2, 2),
        ("Phòng thí nghiệm có thiết bị tốt", 2, 2),
        ("Wifi ở trường rất mạnh và ổn định", 2, 2),
        # positive (2), others (3)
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


def test_train_models_creates_four_joblibs_per_bundle(tmp_path):
    raw_df = build_synthetic_raw_df()
    datasets_by_variant = prepare_datasets(raw_df, fixed_aug_n=4, seed=42)

    assert (datasets_by_variant["uit_vsfc"]["is_codeswitch_aug"] == 0).all()
    assert int(datasets_by_variant["augmented"]["is_codeswitch_aug"].sum()) == 4

    models_to_train = [
        "tfidf_linear_svc",
        "tfidf_logreg",
        "tfidf_naive_bayes",
        "tfidf_random_forest",
        "bow_logreg",
        "lsa_logreg",
        "ensemble_soft",
    ]
    metadata = train_models(
        models_to_train,
        datasets_by_variant=datasets_by_variant,
        artifacts_dir=tmp_path,
        n_jobs=2,
        min_df=1,
        lsa_components=4,
    )

    assert set(metadata) == set(models_to_train)
    for model_name in models_to_train:
        bundle_dir = tmp_path / model_name
        meta_file = bundle_dir / "meta.json"
        assert meta_file.is_file()
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        assert meta["model_name"] == model_name
        assert len(meta["artifacts"]) == 4

        for variant in DATASET_VARIANTS:
            for task, task_spec in TASKS.items():
                artifact_path = bundle_dir / f"{variant}_{task}.joblib"
                assert artifact_path.is_file()
                metrics = meta["metrics"][variant][task]
                assert "macro_f1" in metrics
                assert "accuracy" in metrics
                for cls in task_spec["classes"]:
                    assert f"f1_{cls}" in metrics


def test_evaluate_cv_and_leaderboard():
    raw_df = build_synthetic_raw_df()
    datasets_by_variant = prepare_datasets(raw_df, fixed_aug_n=4, seed=42)

    cv_df = evaluate_cv(
        ["tfidf_logreg", "lsa_logreg"],
        datasets_by_variant=datasets_by_variant,
        n_splits=3,
        n_jobs=2,
        min_df=1,
        lsa_components=4,
    )

    assert len(cv_df) == 2 * 2 * 2 * 3
    assert {"model", "variant", "task", "fold", "macro_f1", "accuracy"}.issubset(cv_df.columns)

    for task, task_spec in TASKS.items():
        board = cv_leaderboard(cv_df, task=task, variant="augmented")
        assert list(board.index.sort_values()) == ["lsa_logreg", "tfidf_logreg"]
        assert "macro_f1_std" in board.columns
        for cls in task_spec["classes"]:
            assert f"f1_{cls}" in board.columns
