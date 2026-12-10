import pandas as pd

from ai.augmentation import (
    augment_dataset,
    generate_curated_candidates,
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
    processed_rows, _ = preprocess_dataset(raw_df.to_dict("records"))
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
