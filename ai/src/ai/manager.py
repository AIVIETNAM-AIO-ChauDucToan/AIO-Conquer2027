import asyncio
import gc
import importlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import VotingClassifier
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from sklearn.pipeline import FeatureUnion, Pipeline

from ai.models import DATASET_VARIANTS, TASKS
from ai.preprocessing import preprocess_text
from ai.preprocessing.stopwords import STOPWORDS
from ai.schemas import DatasetVariant, KeywordWeight, ModelInfo, PredictionResult
from ai.textcnn import TextCNNClassifier
from ai.training import DEFAULT_ARTIFACTS_DIR

MODEL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


KEYWORD_STOPWORDS = STOPWORDS | ENGLISH_STOP_WORDS | {
    "không", "ít", "chưa", "chẳng", "rất", "quá", "hơi", "nhiều", "được", "có",
}


def _informative_term(term: str) -> bool:
    for token in term.casefold().split():
        if token in KEYWORD_STOPWORDS:
            continue
        words = re.findall(r"[^\W_]+", token)
        if any(len(word) > 1 and word not in KEYWORD_STOPWORDS for word in words):
            return True
    return False


class ModelNotFoundError(KeyError):
    """Raised when a requested model bundle does not exist on disk."""


class ModelNotPrewarmedError(RuntimeError):
    """Raised when inference is requested for a model that is currently sleeping."""


@dataclass
class _LoadedBundle:
    meta: dict
    device: str
    models: dict[tuple[str, str], object]


def detect_device() -> str:
    """Detect available GPU backend, falling back to CPU when unavailable."""
    try:
        torch = importlib.import_module("torch")
        if getattr(torch, "cuda", None) and torch.cuda.is_available():
            return "cuda"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass

    try:
        importlib.import_module("cuml")
        return "cuda"
    except ImportError:
        pass

    return "cpu"


def resolve_model_device(models: dict[tuple[str, str], object]) -> str:
    """Resolve runtime device for loaded models; scikit-learn pipelines run on CPU + RAM."""
    candidate = detect_device()
    if candidate == "cpu":
        return "cpu"
    for model in models.values():
        module_name = type(model).__module__
        if module_name.startswith("sklearn"):
            return "cpu"
    return candidate


def _extract_class_coef(clf: object, predicted_class: str) -> np.ndarray | None:
    classes = getattr(clf, "classes_", None)
    if classes is None:
        return None
    class_list = list(classes)
    if predicted_class not in class_list:
        return None
    cls_idx = class_list.index(predicted_class)

    if isinstance(clf, CalibratedClassifierCV):
        coefs = []
        for cal in getattr(clf, "calibrated_classifiers_", []):
            est_coef = getattr(cal.estimator, "coef_", None)
            if est_coef is not None:
                coefs.append(est_coef)
        if not coefs:
            return None
        coef_matrix = np.mean(coefs, axis=0)
    else:
        coef_matrix = getattr(clf, "coef_", None)
        if coef_matrix is None:
            return None

    if coef_matrix.shape[0] == 1 and len(class_list) == 2:
        return coef_matrix[0] if cls_idx == 1 else -coef_matrix[0]
    return coef_matrix[cls_idx]


def _unwrap_pipeline(model: object, predicted_class: str) -> tuple[object | None, np.ndarray | None]:
    if isinstance(model, Pipeline):
        features = model.steps[0][1]
        clf = model.steps[-1][1]
        if isinstance(features, Pipeline):
            return features.steps[0][1], None
        if isinstance(features, FeatureUnion):
            for name, sub in features.transformer_list:
                if name == "word" and hasattr(sub, "get_feature_names_out"):
                    n_word = len(sub.get_feature_names_out())
                    coef = _extract_class_coef(clf, predicted_class)
                    return sub, coef[:n_word] if coef is not None else None
            return None, None
        return features, _extract_class_coef(clf, predicted_class)
    if isinstance(model, VotingClassifier):
        for est in getattr(model, "estimators_", []):
            vec, coef = _unwrap_pipeline(est, predicted_class)
            if vec is not None:
                return vec, coef
    return None, None


def extract_review_keywords(
    model: object,
    processed_text: str,
    predicted_class: str,
    top_k: int = 5,
) -> list[KeywordWeight]:
    """Extract top-k positive contributing terms for a single preprocessed review."""
    if top_k <= 0 or not processed_text.strip():
        return []

    if isinstance(model, TextCNNClassifier):
        pairs = sorted(
            (
                (tok[:100], score)
                for tok, score in model.token_weights(processed_text)
                if _informative_term(tok)
            ),
            key=lambda item: (-item[1], item[0]),
        )
        return [
            KeywordWeight(
                term=term,
                weight=round(min(max(score, 0.000001), 99.999999), 6),
            )
            for term, score in pairs[:top_k]
        ]

    vec, class_coef = _unwrap_pipeline(model, predicted_class)
    if vec is None or not hasattr(vec, "transform") or not hasattr(vec, "get_feature_names_out"):
        return []

    x_vec = vec.transform([processed_text])
    indices = x_vec.indices
    if len(indices) == 0:
        return []

    feature_names = vec.get_feature_names_out()
    data = x_vec.data.astype(float)
    if class_coef is not None and len(class_coef) == len(feature_names):
        raw_scores = data * class_coef[indices]
    else:
        raw_scores = data

    positive_pairs = [
        (str(feature_names[idx])[:100], float(score))
        for idx, score in zip(indices, raw_scores, strict=True)
        if score > 0 and _informative_term(str(feature_names[idx]))
    ]
    positive_pairs.sort(key=lambda item: (-item[1], item[0]))

    keywords = []
    for term, score in positive_pairs[:top_k]:
        clamped = min(max(score, 0.000001), 99.999999)
        keywords.append(KeywordWeight(term=term, weight=round(clamped, 6)))
    return keywords


def _load_bundle_artifacts(bundle_dir: Path, meta: dict) -> _LoadedBundle:
    artifacts_map = meta.get("artifacts", {})
    artifact_format = meta.get("artifact_format", "joblib")
    target_torch_device = detect_device() if artifact_format == "torch" else "cpu"
    models: dict[tuple[str, str], object] = {}
    for variant in DATASET_VARIANTS:
        for task in TASKS:
            key = f"{variant}_{task}"
            filename = artifacts_map.get(key)
            if not filename:
                raise ModelNotFoundError(f"Missing artifact entry {key!r} in {bundle_dir / 'meta.json'}")
            artifact_path = bundle_dir / filename
            if not artifact_path.exists():
                raise ModelNotFoundError(f"Missing artifact file {artifact_path}")
            if artifact_format == "torch" or artifact_path.suffix == ".pt":
                models[(variant, task)] = TextCNNClassifier.load(
                    artifact_path, device=target_torch_device
                )
            else:
                models[(variant, task)] = joblib.load(artifact_path)

    device = target_torch_device if artifact_format == "torch" else resolve_model_device(models)
    return _LoadedBundle(meta=meta, device=device, models=models)


class ModelManager:
    """Manage model discovery, pre-warm/sleep lifecycle, and thread-safe inference."""

    def __init__(self, artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR) -> None:
        self.artifacts_dir = Path(artifacts_dir)
        self._loaded: dict[str, _LoadedBundle] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, model_name: str) -> asyncio.Lock:
        lock = self._locks.get(model_name)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[model_name] = lock
        return lock

    def _read_bundle_meta(self, model_name: str) -> tuple[Path, dict]:
        if not MODEL_NAME_PATTERN.fullmatch(model_name):
            raise ModelNotFoundError(f"Invalid model name {model_name!r}")

        base_dir = self.artifacts_dir.resolve()
        bundle_dir = (base_dir / model_name).resolve()
        if bundle_dir.parent != base_dir:
            raise ModelNotFoundError(f"Invalid model path for {model_name!r}")

        meta_path = bundle_dir / "meta.json"
        if not meta_path.is_file():
            raise ModelNotFoundError(f"Model {model_name!r} not found in {self.artifacts_dir}")

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        artifacts_map = meta.get("artifacts", {})
        for variant in DATASET_VARIANTS:
            for task in TASKS:
                filename = artifacts_map.get(f"{variant}_{task}")
                if not filename or not (bundle_dir / filename).is_file():
                    raise ModelNotFoundError(
                        f"Model {model_name!r} is missing required .joblib artifacts"
                    )
        return bundle_dir, meta

    def _to_model_info(self, model_name: str, meta: dict) -> ModelInfo:
        loaded = self._loaded.get(model_name)
        return ModelInfo(
            model_name=model_name,
            status="pre-warm" if loaded is not None else "sleep",
            device=loaded.device if loaded is not None else None,
            artifact_format=meta.get("artifact_format", "joblib"),
            variants=meta.get("variants", list(DATASET_VARIANTS)),
            tasks=meta.get("tasks", list(TASKS)),
            model_version=meta.get("model_version"),
            description=meta.get("description", ""),
            metrics=meta.get("metrics"),
            pilot_metrics=meta.get("pilot_metrics"),
        )

    def list_models(self) -> list[ModelInfo]:
        if not self.artifacts_dir.is_dir():
            return []
        infos = []
        for entry in sorted(self.artifacts_dir.iterdir()):
            if not entry.is_dir():
                continue
            try:
                _, meta = self._read_bundle_meta(entry.name)
            except ModelNotFoundError:
                continue
            infos.append(self._to_model_info(entry.name, meta))
        return infos

    def get_model(self, model_name: str) -> ModelInfo:
        _, meta = self._read_bundle_meta(model_name)
        return self._to_model_info(model_name, meta)

    async def prewarm(self, model_name: str) -> ModelInfo:
        bundle_dir, meta = self._read_bundle_meta(model_name)
        async with self._get_lock(model_name):
            if model_name not in self._loaded:
                self._loaded[model_name] = await asyncio.to_thread(
                    _load_bundle_artifacts, bundle_dir, meta
                )
            return self._to_model_info(model_name, meta)

    async def unload(self, model_name: str) -> ModelInfo:
        _, meta = self._read_bundle_meta(model_name)
        async with self._get_lock(model_name):
            removed = self._loaded.pop(model_name, None)
            if removed is not None:
                was_cuda = removed.device == "cuda"
                del removed
                gc.collect()
                if was_cuda:
                    try:
                        torch = importlib.import_module("torch")
                        if getattr(torch, "cuda", None) and torch.cuda.is_available():
                            torch.cuda.empty_cache()
                    except ImportError:
                        pass
            return self._to_model_info(model_name, meta)

    def _predict_sync(
        self,
        model_name: str,
        bundle: _LoadedBundle,
        texts: list[str],
        variant: DatasetVariant,
        top_k_keywords: int,
    ) -> list[PredictionResult]:
        meta = bundle.meta
        drop_stopwords = meta.get("text_col") == "text_processed_nostop"
        processed_texts = [
            preprocess_text(text, drop_stopwords=drop_stopwords) for text in texts
        ]

        sent_model = bundle.models[(variant, "sentiment")]
        topic_model = bundle.models[(variant, "topic")]

        sent_probs_batch = sent_model.predict_proba(processed_texts)
        topic_probs_batch = topic_model.predict_proba(processed_texts)
        sent_classes = list(sent_model.classes_)
        topic_classes = list(topic_model.classes_)

        base_version = meta.get("model_version") or model_name
        model_version = f"{base_version}:{variant}"[:50]

        results = []
        for processed, sent_probs, topic_probs in zip(
            processed_texts, sent_probs_batch, topic_probs_batch, strict=True
        ):
            sent_prob_map = {
                str(cls): round(float(prob), 4)
                for cls, prob in zip(sent_classes, sent_probs, strict=True)
            }
            topic_prob_map = {
                str(cls): round(float(prob), 4)
                for cls, prob in zip(topic_classes, topic_probs, strict=True)
            }
            pred_sentiment = max(sent_prob_map, key=sent_prob_map.__getitem__)
            pred_topic = max(topic_prob_map, key=topic_prob_map.__getitem__)

            p_pos = sent_prob_map.get("positive", 0.0)
            p_neg = sent_prob_map.get("negative", 0.0)
            sentiment_score = round(max(-1.0, min(1.0, p_pos - p_neg)), 4)

            ranked_topics = sorted(map(float, topic_probs), reverse=True)
            margin = ranked_topics[0] - ranked_topics[1] if len(ranked_topics) > 1 else 0.0
            keywords = extract_review_keywords(
                sent_model, processed, pred_sentiment, top_k=top_k_keywords
            )
            results.append(
                PredictionResult(
                    model_name=model_name,
                    variant=variant,
                    model_version=model_version,
                    topic=pred_topic,
                    topic_score=round(min(1.0, max(0.0, margin)), 4),
                    sentiment=pred_sentiment,
                    sentiment_score=sentiment_score,
                    sentiment_probabilities=sent_prob_map,
                    topic_probabilities=topic_prob_map,
                    keywords=keywords,
                )
            )
        return results

    async def predict(
        self,
        model_name: str,
        texts: list[str],
        *,
        variant: DatasetVariant = "augmented",
        top_k_keywords: int = 5,
    ) -> list[PredictionResult]:
        self._read_bundle_meta(model_name)
        bundle = self._loaded.get(model_name)
        if bundle is None:
            raise ModelNotPrewarmedError(
                f"Model {model_name!r} is currently in 'sleep' state. Prewarm it via POST /v1/prewarm first."
            )
        return await asyncio.to_thread(
            self._predict_sync, model_name, bundle, texts, variant, top_k_keywords
        )
