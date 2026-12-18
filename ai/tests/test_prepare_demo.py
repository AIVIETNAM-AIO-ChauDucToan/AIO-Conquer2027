import pandas as pd

import ai.prepare_demo as prepare_demo


def test_export_test_split_writes_only_test_rows_in_seed_format(tmp_path, monkeypatch):
    rows = pd.DataFrame(
        {
            "id": ["train_00000", "test_00000"],
            "split": ["train", "test"],
            "source": ["uit_vsfc", "uit_vsfc"],
            "origin": ["uit_vsfc_human_annotated"] * 2,
            "text_raw": ["thầy dạy hay", 'phòng học nóng , "quá" .'],
            "sentiment": [2, 0],
            "topic": [0, 2],
            "sentiment_label": ["positive", "negative"],
            "topic_label": ["lecturer", "facility"],
        }
    )
    monkeypatch.setattr(prepare_demo, "load_student_feedback", lambda **kwargs: rows)

    path = prepare_demo.export_test_split(tmp_path / "seed")

    exported = pd.read_csv(path)
    assert list(exported.columns) == list(prepare_demo.SEED_COLUMNS)
    assert exported["id"].tolist() == ["test_00000"]
    assert exported["text_raw"].tolist() == ['phòng học nóng , "quá" .']


def test_missing_models_skips_trained_and_supplied_bundles(tmp_path):
    for directory, name in (("trained", "a"), ("supplied", "b")):
        (tmp_path / directory / name).mkdir(parents=True)
        (tmp_path / directory / name / "meta.json").write_text("{}")

    missing = prepare_demo.missing_models(
        ["a", "b", "c"], tmp_path / "trained", tmp_path / "supplied"
    )

    assert missing == ["c"]
