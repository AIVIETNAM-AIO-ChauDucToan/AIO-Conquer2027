import numpy as np
import pytest

from lexicon import LexiconClassifier, lexicon_sentiment, lexicon_topic


@pytest.mark.parametrize(
    "tokens, expected",
    [
        (["thầy", "dạy", "hay"], "positive"),
        (["phòng", "nóng"], "negative"),
        # a negation in the two words before flips the word
        (["không", "hay"], "negative"),
        (["không", "dạy", "hay"], "negative"),
        # further away it does not
        (["không", "thầy", "dạy", "hay"], "positive"),
        (["bình_thường"], "neutral"),
    ],
)
def test_sentiment(tokens, expected):
    assert lexicon_sentiment(tokens) == expected


def test_sentiment_default_when_nothing_matches():
    assert lexicon_sentiment(["môn", "học"]) == "negative"
    assert lexicon_sentiment(["môn", "học"], default="neutral") == "neutral"


@pytest.mark.parametrize(
    "tokens, expected",
    [
        (["giảng_viên", "nhiệt_tình"], "lecturer"),
        (["đề_thi", "khó"], "curriculum"),
        (["wifi", "yếu"], "facility"),
        # ties go to facility, then curriculum
        (["wifi", "đề_thi"], "facility"),
        (["thầy", "môn"], "curriculum"),
        (["ổn"], "others"),
    ],
)
def test_topic(tokens, expected):
    assert lexicon_topic(tokens) == expected


def test_classifier_picks_the_task_from_the_labels():
    sentiment = LexiconClassifier().fit(["x"], ["negative", "neutral", "positive"])
    topic = LexiconClassifier().fit(["x"], ["lecturer", "curriculum", "facility", "others"])
    assert sentiment.task_ == "sentiment"
    assert topic.task_ == "topic"
    assert list(sentiment.predict(["thầy dạy hay", "phòng nóng"])) == ["positive", "negative"]
    assert list(topic.predict(["thầy dạy hay", "phòng nóng"])) == ["lecturer", "facility"]


def test_classifier_uses_its_defaults():
    model = LexiconClassifier(sentiment_default="neutral").fit(["x"], ["negative", "positive"])
    assert isinstance(model.predict(["môn học"]), np.ndarray)
    assert model.predict(["môn học"])[0] == "neutral"
