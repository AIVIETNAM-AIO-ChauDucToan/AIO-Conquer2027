from sklearn.feature_extraction.text import CountVectorizer
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from feedback_text import (
    load_predictor,
    remove_stopwords_safe,
    save_predictor,
    split_tokens,
    turn_english_plural_to_singular,
)


def test_only_plurals_become_singular():
    assert turn_english_plural_to_singular("courses") == "course"
    # cutting every final "s" used to turn these into syllabu and viru
    assert turn_english_plural_to_singular("syllabus") == "syllabus"
    assert turn_english_plural_to_singular("virus") == "virus"
    # names and Vietnamese words without accents are not in the dictionary or too short
    assert turn_english_plural_to_singular("ielts") == "ielts"
    assert turn_english_plural_to_singular("ra") == "ra"
    assert turn_english_plural_to_singular("em") == "em"


def test_stopword_filter_never_empties_a_sentence():
    assert remove_stopwords_safe(["và", "không", "hay"], {"và"}) == ["không", "hay"]
    assert remove_stopwords_safe(["và", "là"], {"và", "là"}) == ["và", "là"]


def test_saved_models_load_and_predict(tmp_path):
    model = Pipeline([
        ("features", CountVectorizer(tokenizer=split_tokens, token_pattern=None, lowercase=False)),
        ("clf", LinearSVC()),
    # three classes like the real sentiment task; with two, decision_function returns one number per sentence
    ]).fit(["thầy dạy hay", "phòng nóng", "bình_thường", "giảng_viên nhiệt_tình", "máy_chiếu hỏng", "tạm"],
           ["positive", "negative", "neutral", "positive", "negative", "neutral"])
    save_predictor(
        tmp_path,
        {"sentiment": model},
        meta={"models": {"sentiment": "bow+linear_svc"}, "text_col": {"sentiment": "text_processed"}},
        resources={"active_stopwords": {"và"}},
    )

    result = load_predictor(tmp_path)("Thầy dạy hay")["sentiment"]
    assert result["label"] == "positive"
    assert set(result["scores"]) == {"negative", "neutral", "positive"}
    # LinearSVC has no probabilities, so the scores are decision values
    assert result["is_probability"] is False
