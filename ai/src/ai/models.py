from collections.abc import Callable
from dataclasses import dataclass

from sklearn.calibration import CalibratedClassifierCV
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import RandomForestClassifier, VotingClassifier
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import Normalizer, StandardScaler
from sklearn.svm import LinearSVC

SEED = 42
DATASET_VARIANTS = ("uit_vsfc", "augmented")
TASKS = {
    "sentiment": {
        "label": "sentiment_label",
        "classes": ["negative", "neutral", "positive"],
    },
    "topic": {
        "label": "topic_label",
        "classes": ["lecturer", "curriculum", "facility", "others"],
    },
}
TEXT_COLUMNS = ("text_train", "text_processed", "text_processed_nostop")


def make_bow(min_df: int = 2) -> CountVectorizer:
    return CountVectorizer(
        token_pattern=r"\S+",
        lowercase=False,
        ngram_range=(1, 2),
        min_df=min_df,
    )


def make_tfidf(min_df: int = 2) -> TfidfVectorizer:
    return TfidfVectorizer(
        token_pattern=r"\S+",
        lowercase=False,
        ngram_range=(1, 2),
        min_df=min_df,
        sublinear_tf=True,
    )


def make_lsa(n_components: int = 100, min_df: int = 2) -> Pipeline:
    return Pipeline(
        [
            ("tfidf", make_tfidf(min_df=min_df)),
            ("svd", TruncatedSVD(n_components=n_components, random_state=SEED)),
            ("norm", Normalizer()),
            ("scale", StandardScaler()),
        ]
    )


def _make_tfidf_linear_svc() -> Pipeline:
    return Pipeline(
        [
            ("features", make_tfidf()),
            ("clf", CalibratedClassifierCV(LinearSVC(C=0.5, class_weight="balanced", random_state=SEED), cv=3)),
        ]
    )


def _make_bow_linear_svc() -> Pipeline:
    return Pipeline(
        [
            ("features", make_bow()),
            ("clf", CalibratedClassifierCV(LinearSVC(C=0.5, class_weight="balanced", random_state=SEED), cv=3)),
        ]
    )


def _make_tfidf_logreg() -> Pipeline:
    return Pipeline(
        [
            ("features", make_tfidf()),
            ("clf", LogisticRegression(C=1.0, max_iter=3000, class_weight="balanced", random_state=SEED)),
        ]
    )


def _make_bow_logreg() -> Pipeline:
    return Pipeline(
        [
            ("features", make_bow()),
            ("clf", LogisticRegression(C=1.0, max_iter=3000, class_weight="balanced", random_state=SEED)),
        ]
    )


def _make_tfidf_naive_bayes() -> Pipeline:
    return Pipeline(
        [
            ("features", make_tfidf()),
            ("clf", MultinomialNB(alpha=0.5, fit_prior=False)),
        ]
    )


def _make_bow_naive_bayes() -> Pipeline:
    return Pipeline(
        [
            ("features", make_bow()),
            ("clf", MultinomialNB(alpha=0.5, fit_prior=False)),
        ]
    )


def _make_tfidf_random_forest() -> Pipeline:
    return Pipeline(
        [
            ("features", make_tfidf()),
            (
                "clf",
                RandomForestClassifier(
                    n_estimators=100,
                    class_weight="balanced_subsample",
                    n_jobs=1,
                    random_state=SEED,
                ),
            ),
        ]
    )


def _make_lsa_logreg() -> Pipeline:
    return Pipeline(
        [
            ("features", make_lsa()),
            ("clf", LogisticRegression(C=1.0, max_iter=3000, class_weight="balanced", random_state=SEED)),
        ]
    )


def _make_lsa_linear_svc() -> Pipeline:
    return Pipeline(
        [
            ("features", make_lsa()),
            ("clf", CalibratedClassifierCV(LinearSVC(C=0.5, class_weight="balanced", random_state=SEED), cv=3)),
        ]
    )


def _make_ensemble_soft() -> VotingClassifier:
    return VotingClassifier(
        estimators=[
            ("svc", _make_tfidf_linear_svc()),
            ("lr", _make_bow_logreg()),
            ("nb", _make_bow_naive_bayes()),
        ],
        voting="soft",
    )


@dataclass(frozen=True)
class ModelSpec:
    name: str
    make: Callable[[], object]
    text_col: str = "text_processed"
    description: str = ""


MODEL_REGISTRY: dict[str, ModelSpec] = {
    "tfidf_linear_svc": ModelSpec(
        name="tfidf_linear_svc",
        make=_make_tfidf_linear_svc,
        description="TF-IDF (1-2 gram) + Calibrated LinearSVC",
    ),
    "bow_linear_svc": ModelSpec(
        name="bow_linear_svc",
        make=_make_bow_linear_svc,
        description="Bag-of-Words (1-2 gram) + Calibrated LinearSVC",
    ),
    "tfidf_logreg": ModelSpec(
        name="tfidf_logreg",
        make=_make_tfidf_logreg,
        description="TF-IDF (1-2 gram) + Logistic Regression",
    ),
    "bow_logreg": ModelSpec(
        name="bow_logreg",
        make=_make_bow_logreg,
        description="Bag-of-Words (1-2 gram) + Logistic Regression",
    ),
    "tfidf_naive_bayes": ModelSpec(
        name="tfidf_naive_bayes",
        make=_make_tfidf_naive_bayes,
        description="TF-IDF (1-2 gram) + Multinomial Naive Bayes",
    ),
    "bow_naive_bayes": ModelSpec(
        name="bow_naive_bayes",
        make=_make_bow_naive_bayes,
        description="Bag-of-Words (1-2 gram) + Multinomial Naive Bayes",
    ),
    "tfidf_random_forest": ModelSpec(
        name="tfidf_random_forest",
        make=_make_tfidf_random_forest,
        description="TF-IDF (1-2 gram) + Random Forest (100 trees)",
    ),
    "lsa_logreg": ModelSpec(
        name="lsa_logreg",
        make=_make_lsa_logreg,
        description="TF-IDF + TruncatedSVD (LSA 100d) + Logistic Regression",
    ),
    "lsa_linear_svc": ModelSpec(
        name="lsa_linear_svc",
        make=_make_lsa_linear_svc,
        description="TF-IDF + TruncatedSVD (LSA 100d) + Calibrated LinearSVC",
    ),
    "ensemble_soft": ModelSpec(
        name="ensemble_soft",
        make=_make_ensemble_soft,
        description="Soft Voting Ensemble (Calibrated SVC + Logistic Regression + Naive Bayes)",
    ),
}


def get_model_spec(name: str) -> ModelSpec:
    if name not in MODEL_REGISTRY:
        raise KeyError(f"Unknown model {name!r}. Available: {sorted(MODEL_REGISTRY)}")
    return MODEL_REGISTRY[name]


def list_registered_models() -> list[ModelSpec]:
    return [MODEL_REGISTRY[name] for name in sorted(MODEL_REGISTRY)]
