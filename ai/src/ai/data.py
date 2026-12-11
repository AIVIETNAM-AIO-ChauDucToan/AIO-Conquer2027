import os
from pathlib import Path

import pandas as pd

DATASET_NAME = "uitnlp/vietnamese_students_feedback"
DATASET_REVISION = "refs/convert/parquet"
RAW_COLUMNS = ["id", "split", "source", "text_raw", "sentiment", "topic"]
SENTIMENT_NAMES = {0: "negative", 1: "neutral", 2: "positive"}
TOPIC_NAMES = {0: "lecturer", 1: "curriculum", 2: "facility", 3: "others"}
SENTIMENT_TO_ID = {v: k for k, v in SENTIMENT_NAMES.items()}
TOPIC_TO_ID = {v: k for k, v in TOPIC_NAMES.items()}

DEFAULT_DATA_DIR = Path(
    os.environ.get("AI_DATA_DIR", Path(__file__).resolve().parents[2] / "data")
)
DEFAULT_RAW_FILE = DEFAULT_DATA_DIR / "raw" / "uit_vsfc_raw.parquet"
DEFAULT_NOTEBOOKS_DATA_DIR = Path(
    os.environ.get(
        "AI_NOTEBOOKS_DATA_DIR",
        Path(__file__).resolve().parents[3] / "notebooks" / "data",
    )
)
DEFAULT_PILOT_FILE = DEFAULT_NOTEBOOKS_DATA_DIR / "pilot_50.csv"


def download_student_feedback(raw_file: Path | str = DEFAULT_RAW_FILE) -> Path:
    """Download UIT-VSFC from Hugging Face and save it as a single parquet file."""
    try:
        from datasets import concatenate_datasets, load_dataset
    except ModuleNotFoundError as error:
        if error.name != "datasets":
            raise
        raise ModuleNotFoundError("Install `datasets` to download UIT-VSFC.") from error

    raw_file = Path(raw_file)
    online = load_dataset(DATASET_NAME, revision=DATASET_REVISION)

    uit_dataset = concatenate_datasets(
        [
            data.add_column("id", [f"{split}_{i:05d}" for i in range(len(data))]).add_column(
                "split", [split] * len(data)
            )
            for split, data in online.items()
        ]
    )
    uit_dataset = (
        uit_dataset.rename_column("sentence", "text_raw")
        .add_column("source", ["uit_vsfc"] * len(uit_dataset))
        .select_columns(RAW_COLUMNS)
    )

    raw_file.parent.mkdir(parents=True, exist_ok=True)
    uit_dataset.to_parquet(raw_file)
    return raw_file


def add_text_labels(feedback_df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with human-readable sentiment, topic, and origin columns."""
    labeled = feedback_df.copy()
    labeled["sentiment_label"] = labeled["sentiment"].map(SENTIMENT_NAMES)
    labeled["topic_label"] = labeled["topic"].map(TOPIC_NAMES)
    labeled["origin"] = "uit_vsfc_human_annotated"
    return labeled


def load_student_feedback(
    raw_file: Path | str = DEFAULT_RAW_FILE,
    *,
    with_labels: bool = False,
) -> pd.DataFrame:
    """Load raw UIT-VSFC feedback from parquet, downloading it first if missing."""
    raw_file = Path(raw_file)
    if not raw_file.exists():
        download_student_feedback(raw_file)

    df = pd.read_parquet(raw_file)
    if with_labels:
        return add_text_labels(df)
    return df


def load_pilot_feedback(pilot_file: Path | str = DEFAULT_PILOT_FILE) -> pd.DataFrame:
    """Load the unverified code-switching pilot CSV in standardized schema."""
    pilot_df = pd.read_csv(pilot_file)
    return pd.DataFrame(
        {
            "id": [f"cs_pilot_{i:04d}" for i in range(len(pilot_df))],
            "split": "pilot_unverified",
            "source": "codeswitch_pilot_unverified",
            "origin": pilot_df["origin"].astype(str),
            "text_raw": pilot_df["text"].astype(str),
            "sentiment": pilot_df["sentiment_label"].map(SENTIMENT_TO_ID),
            "topic": pilot_df["topic_label"].map(TOPIC_TO_ID),
            "sentiment_label": pilot_df["sentiment_label"].astype(str),
            "topic_label": pilot_df["topic_label"].astype(str),
        }
    )
