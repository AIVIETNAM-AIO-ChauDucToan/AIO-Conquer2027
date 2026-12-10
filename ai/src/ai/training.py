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
from sklearn.model_selection import StratifiedGroupKFold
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


def compute_metrics(y_true, y_pred, classes: list[str]) -> dict[str, float]:
    """Compute macro-F1, accuracy, and per-class F1 scores."""
    metrics: dict[str, float] = {
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
    }
    per_class = f1_score(y_true, y_pred, labels=classes, average=None, zero_division=0)
    for cls, score in zip(classes, per_class, strict=True):
        metrics[f"f1_{cls}"] = round(float(score), 4)
    return metrics


def _set_overrides(
    estimator: object,
    min_df: int | None = None,
    lsa_components: int | None = None,
) -> None:
    if isinstance(estimator, Pipeline):
        features = estimator.named_steps.get("features")
        if isinstance(features, Pipeline):
            tfidf = features.named_steps.get("tfidf")
            if min_df is not None and hasattr(tfidf, "min_df"):
                tfidf.min_df = min_df
            svd = features.named_steps.get("svd")
            if lsa_components is not None and hasattr(svd, "n_components"):
                svd.n_components = lsa_components
        elif min_df is not None and hasattr(features, "min_df"):
            features.min_df = min_df
    elif isinstance(estimator, VotingClassifier):
        for _, sub in estimator.estimators:
            _set_overrides(sub, min_df=min_df, lsa_components=lsa_components)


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
    lsa_components: int | None = None,
) -> tuple[str, str, str, dict[str, float]]:
    model = get_model_spec(model_name).make()
    _set_overrides(model, min_df=min_df, lsa_components=lsa_components)

    model.fit(train_texts, train_labels)

    metrics: dict[str, float] = {}
    if eval_texts:
        preds = model.predict(eval_texts)
        metrics = compute_metrics(eval_labels, preds, TASKS[task]["classes"])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, output_path, compress=3)
    return model_name, variant, task, metrics


def _evaluate_single_fold(
    model_name: str,
    variant: str,
    task: str,
    fold: int,
    train_texts: list[str],
    train_labels: list[str],
    eval_texts: list[str],
    eval_labels: list[str],
    min_df: int | None = None,
    lsa_components: int | None = None,
) -> dict[str, object]:
    model = get_model_spec(model_name).make()
    _set_overrides(model, min_df=min_df, lsa_components=lsa_components)
    model.fit(train_texts, train_labels)
    preds = model.predict(eval_texts)
    return {
        "model": model_name,
        "variant": variant,
        "task": task,
        "fold": fold,
        **compute_metrics(eval_labels, preds, TASKS[task]["classes"]),
    }


def evaluate_cv(
    model_names: Iterable[str] | None = None,
    *,
    datasets_by_variant: dict[str, pd.DataFrame] | None = None,
    n_splits: int = 5,
    n_jobs: int = -1,
    fixed_aug_n: int | None = None,
    min_df: int | None = None,
    lsa_components: int | None = None,
    seed: int = SEED,
) -> pd.DataFrame:
    """Run StratifiedGroupKFold cross-validation on real dev rows, keeping aug rows train-only."""
    names = list(MODEL_REGISTRY) if model_names is None else list(model_names)
    for name in names:
        get_model_spec(name)

    if datasets_by_variant is None:
        datasets_by_variant = prepare_datasets(fixed_aug_n=fixed_aug_n, seed=seed)

    jobs = []
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    for variant in DATASET_VARIANTS:
        df = datasets_by_variant[variant]
        dev_df = df.loc[df["split"].isin(["train", "validation"])].reset_index(drop=True)
        dev_real = dev_df.loc[dev_df["is_codeswitch_aug"] == 0].reset_index(drop=True)
        dev_aug = dev_df.loc[dev_df["is_codeswitch_aug"] == 1].reset_index(drop=True)

        for task, task_spec in TASKS.items():
            label_col = task_spec["label"]
            folds = list(
                splitter.split(
                    dev_real,
                    dev_real[label_col],
                    groups=dev_real["text_processed_nostop"],
                )
            )
            for model_name in names:
                text_col = get_model_spec(model_name).text_col
                for fold, (train_idx, eval_idx) in enumerate(folds):
                    fit_df = pd.concat(
                        [dev_real.iloc[train_idx], dev_aug], ignore_index=True
                    )
                    eval_part = dev_real.iloc[eval_idx]
                    jobs.append(
                        joblib.delayed(_evaluate_single_fold)(
                            model_name,
                            variant,
                            task,
                            fold,
                            fit_df[text_col].tolist(),
                            fit_df[label_col].tolist(),
                            eval_part[text_col].tolist(),
                            eval_part[label_col].tolist(),
                            min_df,
                            lsa_components,
                        )
                    )

    records = joblib.Parallel(n_jobs=n_jobs)(jobs)
    return pd.DataFrame(records)


def cv_leaderboard(
    cv_df: pd.DataFrame, task: str, variant: str = "augmented"
) -> pd.DataFrame:
    """Aggregate CV fold scores into a sorted leaderboard with macro_f1_std."""
    sub = cv_df.loc[(cv_df["task"] == task) & (cv_df["variant"] == variant)]
    metric_cols = [
        col for col in sub.columns if col not in {"model", "variant", "task", "fold"}
    ]
    board = sub.groupby("model")[metric_cols].mean()
    board.insert(1, "macro_f1_std", sub.groupby("model")["macro_f1"].std())
    return board.sort_values("macro_f1", ascending=False)


def train_models(
    model_names: Iterable[str] | None = None,
    *,
    datasets_by_variant: dict[str, pd.DataFrame] | None = None,
    artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR,
    n_jobs: int = -1,
    fixed_aug_n: int | None = None,
    min_df: int | None = None,
    lsa_components: int | None = None,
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
                        lsa_components,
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
    parser.add_argument(
        "--run-cv",
        action="store_true",
        help="Run StratifiedGroupKFold cross-validation before final training.",
    )
    parser.add_argument(
        "--cv-folds",
        type=int,
        default=5,
        help="Number of CV folds when --run-cv is enabled (default: 5).",
    )
    args = parser.parse_args()

    datasets_by_variant = prepare_datasets(fixed_aug_n=args.fixed_aug_n)

    if args.run_cv:
        cv_df = evaluate_cv(
            args.models,
            datasets_by_variant=datasets_by_variant,
            n_splits=args.cv_folds,
            n_jobs=args.n_jobs,
        )
        args.artifacts_dir.mkdir(parents=True, exist_ok=True)
        cv_path = args.artifacts_dir / "cv_results.csv"
        cv_df.to_csv(cv_path, index=False)
        print(f"Saved CV results to {cv_path}")
        for variant in DATASET_VARIANTS:
            for task in TASKS:
                print(f"\n=== CV Leaderboard ({variant} / {task}) ===")
                print(cv_leaderboard(cv_df, task=task, variant=variant).round(4).to_string())

    metadata = train_models(
        args.models,
        datasets_by_variant=datasets_by_variant,
        artifacts_dir=args.artifacts_dir,
        n_jobs=args.n_jobs,
    )
    for name, meta in metadata.items():
        print(f"Trained {name} ({meta['model_version']}) -> {args.artifacts_dir / name}")


if __name__ == "__main__":
    main()
