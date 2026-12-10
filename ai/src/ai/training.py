import argparse
import json
import os
from collections.abc import Iterable
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from sklearn.ensemble import VotingClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.pipeline import Pipeline

from ai.augmentation import augment_dataset
from ai.data import add_text_labels, load_student_feedback
from ai.models import DATASET_VARIANTS, MODEL_REGISTRY, SEED, TASKS, get_model_spec
from ai.preprocessing import preprocess_dataset

DEFAULT_ARTIFACTS_DIR = Path(
    os.environ.get("AI_ARTIFACTS_DIR", Path(__file__).resolve().parents[2] / "artifacts")
)
ARTIFACT_FILENAME_TEMPLATE = "{variant}_{task}.joblib"


def prepare_datasets(
    raw_df: pd.DataFrame | None = None,
    *,
    fixed_aug_n: int | None = None,
    seed: int = SEED,
) -> dict[str, pd.DataFrame]:
    """Preprocess raw UIT-VSFC data and produce both `uit_vsfc` and `augmented` DataFrames."""
    if raw_df is None:
        raw_df = load_student_feedback(with_labels=True)
    elif not {"sentiment_label", "topic_label", "origin"}.issubset(raw_df.columns):
        raw_df = add_text_labels(raw_df)

    processed_rows, _ = preprocess_dataset(raw_df.to_dict("records"))
    uit_vsfc_df = pd.DataFrame(processed_rows)
    uit_vsfc_df["is_codeswitch_aug"] = 0

    augmented_df = augment_dataset(uit_vsfc_df, fixed_n=fixed_aug_n, seed=seed)
    return {"uit_vsfc": uit_vsfc_df, "augmented": augmented_df}


def _set_min_df(estimator: object, min_df: int) -> None:
    if isinstance(estimator, Pipeline):
        features = estimator.named_steps.get("features")
        if hasattr(features, "min_df"):
            features.min_df = min_df
    elif isinstance(estimator, VotingClassifier):
        for _, sub in estimator.estimators:
            _set_min_df(sub, min_df)


def _train_single_artifact(
    model_name: str,
    variant: str,
    task: str,
    train_texts: list[str],
    train_labels: list[str],
    eval_texts: list[str],
    eval_labels: list[str],
    output_path: Path,
    min_df: int | None = None,
) -> tuple[str, str, str, dict[str, float]]:
    model = get_model_spec(model_name).make()
    if min_df is not None:
        _set_min_df(model, min_df)

    model.fit(train_texts, train_labels)

    metrics: dict[str, float] = {}
    if eval_texts:
        preds = model.predict(eval_texts)
        metrics = {
            "macro_f1": round(float(f1_score(eval_labels, preds, average="macro", zero_division=0)), 4),
            "accuracy": round(float(accuracy_score(eval_labels, preds)), 4),
        }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, output_path, compress=3)
    return model_name, variant, task, metrics


def train_models(
    model_names: Iterable[str] | None = None,
    *,
    datasets_by_variant: dict[str, pd.DataFrame] | None = None,
    artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR,
    n_jobs: int = -1,
    fixed_aug_n: int | None = None,
    min_df: int | None = None,
    seed: int = SEED,
) -> dict[str, dict]:
    """Train 4 `.joblib` artifacts per model (`uit_vsfc`/`augmented` x `sentiment`/`topic`) in parallel."""
    names = list(MODEL_REGISTRY) if model_names is None else list(model_names)
    for name in names:
        get_model_spec(name)

    if datasets_by_variant is None:
        datasets_by_variant = prepare_datasets(fixed_aug_n=fixed_aug_n, seed=seed)

    base_dir = Path(artifacts_dir)
    jobs = []
    for model_name in names:
        spec = get_model_spec(model_name)
        text_col = spec.text_col
        for variant in DATASET_VARIANTS:
            df = datasets_by_variant[variant]
            dev_df = df.loc[df["split"].isin(["train", "validation"])]
            test_df = df.loc[df["split"] == "test"]
            for task, task_spec in TASKS.items():
                label_col = task_spec["label"]
                output_path = base_dir / model_name / ARTIFACT_FILENAME_TEMPLATE.format(
                    variant=variant, task=task
                )
                jobs.append(
                    joblib.delayed(_train_single_artifact)(
                        model_name,
                        variant,
                        task,
                        dev_df[text_col].tolist(),
                        dev_df[label_col].tolist(),
                        test_df[text_col].tolist(),
                        test_df[label_col].tolist(),
                        output_path,
                        min_df,
                    )
                )

    results = joblib.Parallel(n_jobs=n_jobs)(jobs)

    metrics_by_model: dict[str, dict[str, dict[str, dict[str, float]]]] = {
        name: {variant: {} for variant in DATASET_VARIANTS} for name in names
    }
    for model_name, variant, task, metrics in results:
        metrics_by_model[model_name][variant][task] = metrics

    metadata_by_model: dict[str, dict] = {}
    for model_name in names:
        spec = get_model_spec(model_name)
        artifacts = {
            f"{variant}_{task}": ARTIFACT_FILENAME_TEMPLATE.format(variant=variant, task=task)
            for variant in DATASET_VARIANTS
            for task in TASKS
        }
        meta = {
            "model_name": model_name,
            "model_version": f"{model_name}-v1",
            "description": spec.description,
            "text_col": spec.text_col,
            "variants": list(DATASET_VARIANTS),
            "tasks": list(TASKS),
            "artifacts": artifacts,
            "classes": {task: task_spec["classes"] for task, task_spec in TASKS.items()},
            "metrics": metrics_by_model[model_name],
            "sklearn_version": sklearn.__version__,
        }
        meta_path = base_dir / model_name / "meta.json"
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        metadata_by_model[model_name] = meta

    return metadata_by_model


def main() -> None:
    parser = argparse.ArgumentParser(description="Train UIT-VSFC + augmented sentiment/topic bundles.")
    parser.add_argument(
        "--models",
        nargs="+",
        default=None,
        help=f"Model names to train (default: all registered: {', '.join(MODEL_REGISTRY)})",
    )
    parser.add_argument(
        "--artifacts-dir",
        type=Path,
        default=DEFAULT_ARTIFACTS_DIR,
        help="Directory to write model bundles.",
    )
    parser.add_argument("--n-jobs", type=int, default=-1, help="joblib.Parallel worker count.")
    parser.add_argument(
        "--fixed-aug-n",
        type=int,
        default=None,
        help="Fixed number of code-switching train replacements (optional).",
    )
    args = parser.parse_args()

    metadata = train_models(
        args.models,
        artifacts_dir=args.artifacts_dir,
        n_jobs=args.n_jobs,
        fixed_aug_n=args.fixed_aug_n,
    )
    for name, meta in metadata.items():
        print(f"Trained {name} ({meta['model_version']}) -> {args.artifacts_dir / name}")


if __name__ == "__main__":
    main()
