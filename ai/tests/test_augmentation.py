import json

import pandas as pd

from ai.augmentation import (
    augment_dataset,
    generate_curated_candidates,
    review_verifier_cache,
    validate_candidate_strict,
)
from ai.data import add_text_labels
from ai.preprocessing import preprocess_dataset


def test_validate_candidate_strict_rules():
    ok, reason = validate_candidate_strict(
        "đồ án môn này rất hay",
        "project môn này rất hay",
        ["project"],
    )
    assert ok, reason

    # Negation word dropped -> rejected
    ok, _ = validate_candidate_strict(
        "đồ án không hay",
        "project hay",
        ["project"],
    )
    assert not ok

    # Protected sentiment word dropped -> rejected
    ok, _ = validate_candidate_strict(
        "đồ án rất tốt",
        "project rất",
        ["project"],
    )
    assert not ok

    # Number changed -> rejected
    ok, _ = validate_candidate_strict(
        "đồ án có 2 phần",
        "project có 3 phần",
        ["project"],
    )
    assert not ok

    # Punctuation changed -> rejected
    ok, _ = validate_candidate_strict(
        "đồ án rất hay !",
        "project rất hay",
        ["project"],
    )
    assert not ok


def test_generate_curated_candidates_and_augment_dataset():
    raw_rows = [
        {"id": "tr_0", "split": "train", "text_raw": "Đồ án môn này rất hay", "sentiment": 2, "topic": 1},
        {"id": "tr_1", "split": "train", "text_raw": "Phòng thực hành hơi nóng", "sentiment": 0, "topic": 2},
        {"id": "tr_2", "split": "train", "text_raw": "Thầy giảng bài dễ hiểu", "sentiment": 2, "topic": 0},
        {"id": "va_0", "split": "validation", "text_raw": "Đồ án khá khó", "sentiment": 0, "topic": 1},
        {"id": "te_0", "split": "test", "text_raw": "Phòng thực hành mới rất sạch", "sentiment": 2, "topic": 2},
    ]
    raw_df = add_text_labels(pd.DataFrame(raw_rows))
    processed_rows = preprocess_dataset(raw_df.to_dict("records"))
    uit_df = pd.DataFrame(processed_rows)

    candidates = generate_curated_candidates(uit_df.loc[uit_df["split"] == "train"])
    assert set(candidates["id"]) == {"tr_0", "tr_1"}

    aug_df = augment_dataset(uit_df, fixed_n=2, seed=42)
    assert len(aug_df) == len(uit_df)

    # Validation and test rows are never marked as augmented or modified
    eval_rows = aug_df.loc[aug_df["split"].isin(["validation", "test"])]
    assert (eval_rows["is_codeswitch_aug"] == 0).all()
    assert eval_rows.loc[eval_rows["id"] == "te_0", "text_train"].iloc[0] == "phòng thực hành mới rất sạch"

    # Train rows were swapped in-place and re-tokenized
    swapped = aug_df.loc[aug_df["is_codeswitch_aug"] == 1].set_index("id")
    assert set(swapped.index) == {"tr_0", "tr_1"}
    assert "project" in swapped.loc["tr_0", "text_processed"]
    assert "lab" in swapped.loc["tr_1", "text_processed"]


def test_review_verifier_cache_and_curated_priority(tmp_path):
    raw_rows = [
        {"id": "tr_0", "split": "train", "text_raw": "Đồ án môn này rất hay", "sentiment": 2, "topic": 1},
        {"id": "tr_1", "split": "train", "text_raw": "Thầy giảng bài tập rất kỹ", "sentiment": 2, "topic": 0},
        {"id": "tr_2", "split": "train", "text_raw": "Cô giảng bài rất nhiệt tình", "sentiment": 2, "topic": 0},
        {"id": "va_0", "split": "validation", "text_raw": "Phòng học rất sạch", "sentiment": 2, "topic": 2},
    ]
    raw_df = add_text_labels(pd.DataFrame(raw_rows))
    uit_df = pd.DataFrame(preprocess_dataset(raw_df.to_dict("records")))

    verifier_path = tmp_path / "aug_verifier_raw.jsonl"
    entries = [
        # Shared with curated on tr_0 -> curated should win in augment_dataset
        {"id": "tr_0", "raw": "đồ án môn này rất hay", "new": "homework môn này rất hay", "spans": ["homework"], "accepted": True},
        # Accepted and valid on tr_1
        {"id": "tr_1", "raw": "thầy giảng bài tập rất kỹ", "new": "thầy giảng assignment rất kỹ", "spans": ["assignment"], "accepted": True},
        # Rejected by verifier -> skipped
        {"id": "tr_2", "raw": "cô giảng bài rất nhiệt tình", "new": "cô giảng lecture rất nhiệt tình", "spans": ["lecture"], "accepted": False},
        # Raw mismatch -> skipped
        {"id": "tr_2", "raw": "câu khác hẳn", "new": "cô giảng slide rất nhiệt tình", "spans": ["slide"], "accepted": True},
    ]
    verifier_path.write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in entries),
        encoding="utf-8",
    )

    cached = review_verifier_cache(uit_df.loc[uit_df["split"] == "train"], verifier_path)
    assert set(cached["id"]) == {"tr_0", "tr_1"}
    assert (cached["candidate_source"] == "verifier_cache_strict").all()

    aug_df = augment_dataset(uit_df, fixed_n=2, verifier_path=verifier_path, seed=42)
    swapped = aug_df.loc[aug_df["is_codeswitch_aug"] == 1].set_index("id")
    assert set(swapped.index) == {"tr_0", "tr_1"}
    # Curated rule ("đồ án" -> "project") takes priority over verifier ("homework") on tr_0
    assert "project" in swapped.loc["tr_0", "text_processed"]
    assert "assignment" in swapped.loc["tr_1", "text_processed"]
