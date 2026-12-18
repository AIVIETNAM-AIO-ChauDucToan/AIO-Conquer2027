"""Prepare what a fresh checkout needs before the demo seed: models and the test split."""

import argparse
import os
from pathlib import Path

from ai.data import DEFAULT_DATA_DIR, load_student_feedback
from ai.training import DEFAULT_ARTIFACTS_DIR, train_models

# The seed's default model, plus the best model in the notebook comparison.
DEMO_MODELS = ("tfidf_linear_svc", "bow_linear_svc")
SEED_COLUMNS = (
    "id",
    "source",
    "origin",
    "text_raw",
    "sentiment",
    "topic",
    "sentiment_label",
    "topic_label",
)


def export_test_split(directory: Path) -> Path:
    """Write the held-out UIT-VSFC test split in the format `backend.seed_demo` reads."""
    feedback = load_student_feedback(with_labels=True)
    test = feedback.loc[feedback["split"] == "test", list(SEED_COLUMNS)]
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "test.csv"
    test.to_csv(path, index=False)
    return path


def missing_models(names: list[str], *artifact_dirs: Path) -> list[str]:
    """Return the models that have no trained bundle in any of the directories."""
    return [
        name
        for name in names
        if not any((directory / name / "meta.json").is_file() for directory in artifact_dirs)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed-dir", type=Path, default=DEFAULT_DATA_DIR / "seed")
    parser.add_argument(
        "--pretrained-dir",
        type=Path,
        default=Path("/app/pretrained-artifacts"),
        help="Supplied bundles that the ai service imports on startup.",
    )
    args = parser.parse_args()

    default_model = os.environ.get("AI_DEFAULT_MODEL", "").strip()
    names = list(dict.fromkeys([*DEMO_MODELS, *([default_model] if default_model else [])]))
    missing = missing_models(names, DEFAULT_ARTIFACTS_DIR, args.pretrained_dir)
    if missing:
        print(f"Training {', '.join(missing)}. This only happens once.")
        train_models(missing)

    print(f"Wrote {export_test_split(args.seed_dir)}")


if __name__ == "__main__":
    main()
