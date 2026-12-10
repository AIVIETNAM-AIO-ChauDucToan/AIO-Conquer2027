import logging
import unicodedata

import numpy as np
import pytest

from ai.preprocessing import (
    clean_sentence,
    preprocess_dataset,
    preprocess_text,
    remove_stopwords,
)
from ai.preprocessing.dataset import filter_train_rows
from ai.preprocessing.tokenizing import learn_vietnamese_words, to_singular


def row(split, text, sentiment=2, topic=0):
    return {"split": split, "text_raw": text, "text_train": text, "sentiment": sentiment, "topic": topic}


def test_cleaning_lowercases_shortens_and_expands():
    assert clean_sentence("  Thầy dạy HAYYY,ko chán!!  ") == "thầy dạy hay , không chán !!"


def test_cleaning_keeps_double_letters_and_decimals():
    assert clean_sentence("good class 3.5") == "good class 3.5"


def test_cleaning_normalizes_unicode():
    decomposed = unicodedata.normalize("NFD", "giảng viên")
    assert clean_sentence(decomposed) == "giảng viên"


def test_stopwords_keep_negation():
    assert remove_stopwords(["thầy", "và", "không", "hay"]) == ["thầy", "không", "hay"]


def test_stopwords_never_empty_the_sentence():
    assert remove_stopwords(["và", "là"]) == ["và", "là"]


def test_singular():
    assert to_singular("assignments") == "assignment"
    assert to_singular("studies") == "study"
    assert to_singular("class") == "class"


def test_vietnamese_words_need_enough_examples():
    words = learn_vietnamese_words(["dạy sinh"] * 3)
    assert "dạy" in words
    assert "sinh" not in words


def test_preprocess_text_example_from_notebook():
    sentence = "Thầy dạy hayyy nhưng deadline assignments quá gấp, ko kịp làm!"
    result = preprocess_text(sentence, set(), drop_stopwords=True)
    assert result == "thầy dạy hay nhưng deadline assignment quá gấp không kịp làm !"


def test_preprocess_text_empty_input():
    assert preprocess_text("   ", set(), drop_stopwords=True) == ""


def test_filter_only_removes_train_rows():
    rows = [
        row("train", "in eval"),
        row("train", "conflict", sentiment=0),
        row("train", "conflict", sentiment=2),
        row("train", "twice"),
        row("train", "twice"),
        row("validation", "in eval"),
        row("test", "twice again"),
        row("test", "twice again"),
    ]
    result = [(r["split"], r["text_train"]) for r in filter_train_rows(rows)]
    assert result == [
        ("train", "twice"),
        ("validation", "in eval"),
        ("test", "twice again"),
        ("test", "twice again"),
    ]


def test_dataset_removes_overlap_after_tokenizing():
    # these only match once the comma is dropped
    rows = [
        row("train", "cô dạy hay , dễ hiểu ."),
        row("train", "phòng học nóng"),
        row("test", "cô dạy hay dễ hiểu ."),
    ]
    result, _ = preprocess_dataset(rows)
    assert [r["split"] for r in result] == ["train", "test"]
    assert result[0]["text_processed"] == "phòng_học nóng"


def data(split, text, **extra):
    return {"split": split, "text_raw": text, "sentiment": 2, "topic": 0, **extra}


@pytest.mark.parametrize(
    "change, message",
    [
        ({"split": "trian"}, "unknown split"),
        ({"sentiment": 3}, "invalid sentiment"),
        ({"sentiment": -1}, "invalid sentiment"),
        ({"sentiment": "2"}, "invalid sentiment"),
        ({"sentiment": 1.0}, "invalid sentiment"),
        ({"sentiment": True}, "invalid sentiment"),
        ({"sentiment": None}, "invalid sentiment"),
        ({"topic": 4}, "invalid topic"),
        ({"text_raw": None}, "text_raw is missing"),
        ({"text_raw": float("nan")}, "text_raw is missing"),
        ({"text_raw": "   "}, "text_raw is missing"),
        ({"id": ""}, "id is missing"),
        ({"id": None}, "id is missing"),
        ({"id": float("nan")}, "id is missing"),
    ],
)
def test_dataset_rejects_invalid_rows(change, message):
    with pytest.raises(ValueError, match=message):
        preprocess_dataset([data("train", "thầy dạy hay") | change])


@pytest.mark.parametrize("key", ["split", "text_raw", "sentiment", "topic"])
def test_dataset_rejects_missing_fields(key):
    bad = data("train", "thầy dạy hay")
    del bad[key]
    with pytest.raises(ValueError, match=f"missing {key}"):
        preprocess_dataset([bad])


def test_dataset_rejects_duplicate_ids_across_splits():
    rows = [data("train", "thầy dạy hay", id="a"), data("test", "phòng nóng", id="a")]
    with pytest.raises(ValueError, match="duplicate id"):
        preprocess_dataset(rows)


def test_dataset_reports_every_problem():
    with pytest.raises(ValueError, match="2 input problem"):
        preprocess_dataset([data("trian", "thầy dạy hay"), data("train", None)])


def test_dataset_accepts_numpy_labels_generators_and_leaves_input_alone():
    original = data("train", "thầy dạy hay", id=np.int64(1)) | {
        "sentiment": np.int64(0),
        "topic": np.int64(3),
    }
    before = dict(original)
    result, _ = preprocess_dataset(r for r in [original])
    assert len(result) == 1
    assert original == before


@pytest.mark.parametrize("text", [None, float("nan"), 5])
def test_preprocess_text_rejects_non_text(text):
    with pytest.raises(TypeError):
        preprocess_text(text, set())


@pytest.mark.parametrize("text", ["...", "😀😀", ":)))", "___"])
def test_dataset_drops_empty_train_rows(text, caplog):
    with caplog.at_level(logging.WARNING):
        result, _ = preprocess_dataset([data("train", text), data("train", "thầy dạy hay")])
    assert [r["text_raw"] for r in result] == ["thầy dạy hay"]
    assert "dropped 1 train row" in caplog.text


@pytest.mark.parametrize("split", ["validation", "test", "pilot_unverified"])
def test_dataset_rejects_empty_evaluation_rows(split):
    with pytest.raises(ValueError, match="no words left.*'e1'"):
        preprocess_dataset([data("train", "phòng nóng"), data(split, "😀", id="e1")])


@pytest.mark.parametrize(
    "train_text, pilot_text",
    [
        ("thầy dạy hay", "thầy dạy hay"),
        # these only match after tokenizing
        ("thầy dạy hay , vui", "Thầy dạy hay vui"),
        # these only match after removing stopwords
        ("thầy dạy hay", "thầy dạy hay ạ"),
    ],
)
def test_pilot_never_removes_real_train_rows(train_text, pilot_text):
    result, _ = preprocess_dataset(
        [data("train", train_text), data("pilot_unverified", pilot_text)]
    )
    assert [r["split"] for r in result] == ["train"]


@pytest.mark.parametrize("split", ["validation", "test"])
def test_pilot_repeating_evaluation_row_is_dropped(split):
    result, _ = preprocess_dataset(
        [data(split, "thầy dạy hay"), data("pilot_unverified", "thầy dạy hay")]
    )
    assert [r["split"] for r in result] == [split]


def test_pilot_keeps_new_sentences_once():
    rows = [
        data("train", "phòng nóng"),
        data("pilot_unverified", "cô góp ý chi tiết"),
        data("pilot_unverified", "Cô góp ý chi tiết"),
    ]
    result, _ = preprocess_dataset(rows)
    assert [r["split"] for r in result] == ["train", "pilot_unverified"]


@pytest.mark.parametrize(
    "word",
    ["this", "campus", "analysis", "always", "does", "news", "series", "status", "focus", "lens", "physics", "windows", "virus", "thanks"],
)
def test_singular_leaves_unlisted_words_alone(word):
    assert to_singular(word) == word


@pytest.mark.parametrize(
    "plural, singular",
    [("classes", "class"), ("quizzes", "quiz"), ("activities", "activity"),
     ("courses", "course"), ("exercises", "exercise"), ("slides", "slide")],
)
def test_singular_known_plurals(plural, singular):
    assert to_singular(plural) == singular


def test_english_stopword_this_is_removed():
    result = preprocess_text("this class is good", set(), drop_stopwords=True)
    assert result == "class good"


def test_empty_evaluation_row_without_id_is_named_by_text():
    with pytest.raises(ValueError, match="test text='😀'"):
        preprocess_dataset([data("test", "😀"), data("train", "nóng")])


@pytest.mark.parametrize("change", [{"sentiment": 0}, {"topic": 1}])
def test_conflicting_labels_after_tokenizing_are_all_dropped(change):
    rows = [
        data("train", "thầy dạy hay , dễ hiểu"),
        data("train", "thầy dạy hay . dễ hiểu") | change,
        # a third copy with the first labels must go too
        data("train", "thầy dạy hay ; dễ hiểu"),
        data("train", "phòng nóng"),
    ]
    result, _ = preprocess_dataset(rows)
    assert [r["text_raw"] for r in result] == ["phòng nóng"]


def test_conflicting_labels_after_removing_stopwords_are_dropped():
    rows = [
        data("train", "thầy dạy hay"),
        data("train", "thầy dạy hay ạ", sentiment=0),
        data("train", "phòng nóng"),
    ]
    result, _ = preprocess_dataset(rows)
    assert [r["text_raw"] for r in result] == ["phòng nóng"]


def test_same_labels_after_tokenizing_are_kept():
    rows = [data("train", "thầy dạy hay , vui"), data("train", "thầy dạy hay . vui")]
    result, _ = preprocess_dataset(rows)
    assert len(result) == 2


@pytest.mark.parametrize("split", ["validation", "test"])
def test_conflicting_labels_in_evaluation_rows_are_kept(split):
    rows = [data(split, "thầy dạy hay , vui"), data(split, "thầy dạy hay . vui", sentiment=0)]
    result, _ = preprocess_dataset(rows)
    assert len(result) == 2


@pytest.mark.parametrize("count", [9, 10, 50])
def test_frequent_plurals_are_still_singular(count):
    sentence = "classes assignments slides courses"
    expected = "class assignment slide course"
    vi_words = learn_vietnamese_words([sentence] * count)
    assert preprocess_text(sentence, vi_words) == expected

    rows = [data("train", f"{sentence} {number}") for number in range(count)]
    result, _ = preprocess_dataset(rows)
    assert [r["text_processed"] for r in result] == [f"{expected} {n}" for n in range(count)]


def test_preprocess_text_works_without_vi_words():
    assert preprocess_text("the classes", drop_stopwords=True) == "class"


@pytest.mark.parametrize("texts", [["nóng", "thầy dạy hay"], ["a b", "c d e"]])
def test_small_datasets_are_not_cut_by_length(texts):
    result, _ = preprocess_dataset([data("train", text) for text in texts])
    assert [r["text_raw"] for r in result] == texts


@pytest.mark.parametrize("short_rows, long_kept", [(998, True), (999, False)])
def test_length_cut_starts_at_1000_rows(short_rows, long_kept):
    rows = [row("train", f"câu {number}") for number in range(short_rows)]
    rows.append(row("train", "một câu dài hơn hẳn"))
    result = filter_train_rows(rows)
    assert len(result) == short_rows + long_kept


def test_empty_rows_do_not_count_toward_length_cut():
    rows = [data("train", f"câu {number}") for number in range(998)]
    rows.append(data("train", "một câu dài hơn hẳn"))
    rows.append(data("train", "..."))
    result, _ = preprocess_dataset(rows)
    assert len(result) == 999
