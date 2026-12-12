import numpy as np

from keyword_baseline import KeywordBaseline

# 3 topics; "wifi" only appears in facility, "thầy" in lecturer, "bài_tập" in curriculum.
TEXTS = (
    ["thầy dạy hay"] * 6 + ["thầy nhiệt_tình"] * 6
    + ["bài_tập khó"] * 5 + ["bài_tập nhiều"] * 5
    + ["wifi yếu"] * 3 + ["wifi chậm"] * 3
    + ["môn học"] * 8
)
LABELS = (
    ["lecturer"] * 12 + ["curriculum"] * 10 + ["facility"] * 6 + ["others"] * 8
)


def fitted(**kwargs):
    return KeywordBaseline(min_df=2, **kwargs).fit(TEXTS, LABELS)


def test_keywords_are_learned_from_the_training_data():
    model = fitted(k=3)
    assert "thầy" in model.keywords_["lecturer"]
    assert "bài_tập" in model.keywords_["curriculum"]
    assert "wifi" in model.keywords_["facility"]
    assert all(len(words) <= 3 for words in model.keywords_.values())


def test_predict_counts_keyword_hits():
    model = fitted(k=3)
    assert list(model.predict(["thầy dạy", "bài_tập khó", "wifi yếu"])) == ["lecturer", "curriculum", "facility"]


def test_a_tie_goes_to_the_rarer_label():
    model = fitted(k=3)
    # one hit for lecturer (12 sentences) and one for facility (6 sentences)
    assert model.predict(["thầy wifi"])[0] == "facility"


def test_no_keyword_gives_the_most_common_label():
    model = fitted(k=3)
    assert model.default_ == "lecturer"
    assert model.predict(["xyz abc"])[0] == "lecturer"
    assert isinstance(model.predict(["xyz"]), np.ndarray)


def test_a_word_rarer_than_min_df_is_never_a_keyword():
    model = KeywordBaseline(k=10, min_df=4).fit(TEXTS, LABELS)
    assert "wifi" in model.keywords_["facility"]      # appears in 6 sentences, at least min_df
    assert "yếu" not in model.keywords_["facility"]   # appears in only 3 sentences
