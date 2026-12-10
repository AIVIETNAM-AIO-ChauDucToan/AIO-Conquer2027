import csv
from pathlib import Path

import pytest

from ai.preprocessing import preprocess_text

# 300 sentences exported by notebooks/pipeline.ipynb, which trains the models.
# The app must process text exactly like training did, or the models see tokens they never learned.
# When the notebook's preprocessing changes, copy outputs/dataset/preprocessing_parity_sample.csv here.
SAMPLE = Path(__file__).parent / "data" / "preprocessing_parity.csv"


def load_sample():
    with SAMPLE.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


@pytest.mark.parametrize(
    ("column", "drop_stopwords"),
    [("text_processed", False), ("text_processed_nostop", True)],
)
def test_matches_notebook(column, drop_stopwords):
    rows = load_sample()
    assert len(rows) == 300
    mismatches = []
    for r in rows:
        result = preprocess_text(r["text_raw"], drop_stopwords=drop_stopwords)
        if result != r[column]:
            mismatches.append(f"{r['id']}: notebook {r[column]!r}, ai {result!r}")
    # list every difference, not only the first one
    assert not mismatches, f"{len(mismatches)} sentence(s) differ:\n" + "\n".join(mismatches[:10])
