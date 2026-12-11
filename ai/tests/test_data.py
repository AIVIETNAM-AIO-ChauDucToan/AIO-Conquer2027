import datasets
import pandas as pd

import ai.data as ai_data
from ai.data import (
    DEFAULT_PILOT_FILE,
    RAW_COLUMNS,
    add_text_labels,
    download_student_feedback,
    load_pilot_feedback,
    load_student_feedback,
)
from ai.preprocessing import preprocess_dataset


def make_mock_dataset_dict() -> datasets.DatasetDict:
    return datasets.DatasetDict(
        {
            "train": datasets.Dataset.from_dict(
                {
                    "sentence": ["Thầy dạy rất hay", "Phòng học hơi nóng"],
                    "sentiment": [2, 0],
                    "topic": [0, 2],
                }
            ),
            "validation": datasets.Dataset.from_dict(
                {
                    "sentence": ["Nội dung môn học ổn"],
                    "sentiment": [1],
                    "topic": [1],
                }
            ),
            "test": datasets.Dataset.from_dict(
                {
                    "sentence": ["Tài liệu chi tiết và dễ hiểu"],
                    "sentiment": [2],
                    "topic": [1],
                }
            ),
        }
    )


def test_download_student_feedback_writes_parquet(tmp_path, monkeypatch):
    mock_online = make_mock_dataset_dict()
    monkeypatch.setattr(datasets, "load_dataset", lambda *args, **kwargs: mock_online)

    raw_file = tmp_path / "raw" / "uit_vsfc_raw.parquet"
    returned = download_student_feedback(raw_file)

    assert returned == raw_file
    assert raw_file.exists()

    df = pd.read_parquet(raw_file)
    assert list(df.columns) == RAW_COLUMNS
    assert df["id"].tolist() == [
        "train_00000",
        "train_00001",
        "validation_00000",
        "test_00000",
    ]
    assert df["split"].tolist() == ["train", "train", "validation", "test"]
    assert df["source"].unique().tolist() == ["uit_vsfc"]
    assert df["text_raw"].tolist() == [
        "Thầy dạy rất hay",
        "Phòng học hơi nóng",
        "Nội dung môn học ổn",
        "Tài liệu chi tiết và dễ hiểu",
    ]


def test_load_student_feedback_uses_existing_parquet(tmp_path, monkeypatch):
    raw_file = tmp_path / "raw" / "uit_vsfc_raw.parquet"
    raw_file.parent.mkdir(parents=True, exist_ok=True)
    expected = pd.DataFrame(
        [
            {
                "id": "train_00000",
                "split": "train",
                "source": "uit_vsfc",
                "text_raw": "Giảng viên nhiệt tình",
                "sentiment": 2,
                "topic": 0,
            }
        ]
    )
    expected.to_parquet(raw_file, index=False)

    def fail_download(*args, **kwargs):
        raise AssertionError("download_student_feedback should not be called on cache hit")

    monkeypatch.setattr(ai_data, "download_student_feedback", fail_download)

    loaded = load_student_feedback(raw_file)
    pd.testing.assert_frame_equal(loaded, expected)


def test_load_student_feedback_downloads_when_missing(tmp_path, monkeypatch):
    mock_online = make_mock_dataset_dict()
    monkeypatch.setattr(datasets, "load_dataset", lambda *args, **kwargs: mock_online)

    raw_file = tmp_path / "raw" / "uit_vsfc_raw.parquet"
    assert not raw_file.exists()

    loaded = load_student_feedback(raw_file)
    assert raw_file.exists()
    assert list(loaded.columns) == RAW_COLUMNS
    assert len(loaded) == 4


def test_add_text_labels_and_with_labels_flag(tmp_path, monkeypatch):
    mock_online = make_mock_dataset_dict()
    monkeypatch.setattr(datasets, "load_dataset", lambda *args, **kwargs: mock_online)

    raw_file = tmp_path / "raw" / "uit_vsfc_raw.parquet"
    raw_df = load_student_feedback(raw_file)
    before_cols = list(raw_df.columns)

    labeled = add_text_labels(raw_df)
    assert list(raw_df.columns) == before_cols
    assert labeled["sentiment_label"].tolist() == ["positive", "negative", "neutral", "positive"]
    assert labeled["topic_label"].tolist() == ["lecturer", "facility", "curriculum", "curriculum"]
    assert labeled["origin"].unique().tolist() == ["uit_vsfc_human_annotated"]

    loaded_with_labels = load_student_feedback(raw_file, with_labels=True)
    pd.testing.assert_frame_equal(loaded_with_labels, labeled)


def test_load_student_feedback_interoperates_with_preprocess_dataset(tmp_path, monkeypatch):
    mock_online = make_mock_dataset_dict()
    monkeypatch.setattr(datasets, "load_dataset", lambda *args, **kwargs: mock_online)

    raw_file = tmp_path / "raw" / "uit_vsfc_raw.parquet"
    df = load_student_feedback(raw_file)

    processed = preprocess_dataset(df.to_dict("records"))
    assert len(processed) == 4
    assert {row["split"] for row in processed} == {"train", "validation", "test"}


def test_load_pilot_feedback_synthetic_and_notebook_file(tmp_path):
    pilot_csv = tmp_path / "pilot.csv"
    pd.DataFrame(
        [
            {
                "text": "Thầy giảng bài rất cuốn, ví dụ thực tế hay",
                "sentiment_label": "positive",
                "topic_label": "lecturer",
                "origin": "llm_synthetic_unverified",
            }
        ]
    ).to_csv(pilot_csv, index=False)

    pilot_df = load_pilot_feedback(pilot_csv)
    assert pilot_df["id"].tolist() == ["cs_pilot_0000"]
    assert pilot_df["split"].tolist() == ["pilot_unverified"]
    assert pilot_df["source"].tolist() == ["codeswitch_pilot_unverified"]
    assert pilot_df["sentiment"].tolist() == [2]
    assert pilot_df["topic"].tolist() == [0]

    processed = preprocess_dataset(
        [
            {"id": "tr_0", "split": "train", "text_raw": "Phòng học sạch", "sentiment": 2, "topic": 2},
            *pilot_df.to_dict("records"),
        ]
    )
    assert {row["split"] for row in processed} == {"train", "pilot_unverified"}

    if DEFAULT_PILOT_FILE.is_file():
        real_pilot = load_pilot_feedback(DEFAULT_PILOT_FILE)
        assert len(real_pilot) == 50
        assert (real_pilot["split"] == "pilot_unverified").all()
