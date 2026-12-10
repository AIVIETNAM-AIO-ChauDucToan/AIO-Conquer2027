import logging
from numbers import Integral

import numpy as np

from ai.preprocessing.cleaning import clean_sentence
from ai.preprocessing.stopwords import remove_stopwords
from ai.preprocessing.tokenizing import learn_vietnamese_words, tokenize

TEXT_KEYS = ("text_train", "text_processed", "text_processed_nostop")
EVAL_SPLITS = {"validation", "test"}
# synthetic sentences, they must never decide which real rows are kept
PILOT_SPLIT = "pilot_unverified"
SPLITS = {"train", PILOT_SPLIT} | EVAL_SPLITS
SENTIMENTS = {0, 1, 2}
TOPICS = {0, 1, 2, 3}
# with fewer rows, the longest 0.1% is less than one sentence
MIN_ROWS_FOR_LENGTH_CUT = 1000

logger = logging.getLogger(__name__)


def is_integer(value):
    # Integral also covers NumPy integers
    return isinstance(value, Integral) and not isinstance(value, bool)


def describe(number, row):
    return f"row {number} (id={row['id']!r})" if "id" in row else f"row {number}"


def validate_rows(rows):
    # report every problem at once, not only the first one
    problems = []
    seen_ids = set()
    for number, r in enumerate(rows):
        name = describe(number, r)
        missing = [key for key in ("split", "text_raw", "sentiment", "topic") if key not in r]
        if missing:
            problems.append(f"{name}: missing {', '.join(missing)}")
            continue

        if r["split"] not in SPLITS:
            problems.append(f"{name}: unknown split {r['split']!r}")
        if not isinstance(r["text_raw"], str) or not r["text_raw"].strip():
            problems.append(f"{name}: text_raw is missing or blank")
        for key, allowed in (("sentiment", SENTIMENTS), ("topic", TOPICS)):
            if not is_integer(r[key]) or r[key] not in allowed:
                problems.append(f"{name}: invalid {key} {r[key]!r}")

        # id is optional, but when given it must be usable
        if "id" in r:
            row_id = r["id"]
            if not (is_integer(row_id) or (isinstance(row_id, str) and row_id.strip())):
                problems.append(f"{name}: id is missing or blank")
            elif row_id in seen_ids:
                problems.append(f"{name}: duplicate id")
            else:
                seen_ids.add(row_id)

    if problems:
        shown = "\n".join(problems[:10])
        raise ValueError(f"{len(problems)} input problem(s):\n{shown}")


def drop_empty_rows(rows):
    # punctuation-only or emoji-only sentences end up with no words
    empty = [r for r in rows if not r["text_processed"]]
    # evaluation data is never dropped silently
    # name them by id or text, so they are easy to find
    bad = [
        f"{r['split']} id={r['id']!r}" if "id" in r else f"{r['split']} text={r['text_raw']!r}"
        for r in empty
        if r["split"] != "train"
    ]
    if bad:
        raise ValueError(f"{len(bad)} evaluation row(s) have no words left: {', '.join(bad[:10])}")

    if empty:
        logger.warning("dropped %d train row(s) with no words left", len(empty))
    return [r for r in rows if r["text_processed"]]


def filter_train_rows(rows):
    # only train rows are removed, validation and test stay complete
    train = [r for r in rows if r["split"] == "train"]
    others = [r for r in rows if r["split"] != "train"]

    eval_texts = {r["text_train"] for r in others if r["split"] in EVAL_SPLITS}
    train = [r for r in train if r["text_train"] not in eval_texts]

    # same sentence with different labels: drop all of them
    labels = {}
    for r in train:
        labels.setdefault(r["text_train"], set()).add((r["sentiment"], r["topic"]))
    train = [r for r in train if len(labels[r["text_train"]]) == 1]

    # same sentence with same labels: keep the first one
    unique = {}
    for r in train:
        unique.setdefault(r["text_train"], r)
    train = list(unique.values())

    if len(train) >= MIN_ROWS_FOR_LENGTH_CUT:
        lengths = [len(r["text_train"].split()) for r in train]
        # cut only the longest 0.1% of sentences
        max_words = int(np.quantile(lengths, 0.999))
        train = [r for r, n in zip(train, lengths) if n <= max_words]

    return train + others


def remove_label_conflicts(rows):
    # different sentences can look the same to the model after tokenizing
    # if their labels disagree, drop all of those train rows
    conflicts = {}
    for key in ("text_processed", "text_processed_nostop"):
        labels = {}
        for r in rows:
            if r["split"] == "train":
                labels.setdefault(r[key], set()).add((r["sentiment"], r["topic"]))
        conflicts[key] = {text for text, found in labels.items() if len(found) > 1}
    return [
        r
        for r in rows
        if r["split"] != "train" or not any(r[key] in texts for key, texts in conflicts.items())
    ]


def remove_train_overlaps(rows):
    # sentences can become identical after tokenizing, which would leak eval data
    eval_rows = [r for r in rows if r["split"] in EVAL_SPLITS]
    seen = {key: {r[key] for r in eval_rows} for key in TEXT_KEYS}
    return [
        r
        for r in rows
        if r["split"] != "train" or not any(r[key] in seen[key] for key in TEXT_KEYS)
    ]


def remove_pilot_overlaps(rows):
    # a pilot sentence is only useful if no real row already has it
    real_rows = [r for r in rows if r["split"] != PILOT_SPLIT]
    seen = {key: {r[key] for r in real_rows} for key in TEXT_KEYS}
    kept = []
    pilot_texts = set()
    for r in rows:
        if r["split"] == PILOT_SPLIT:
            if r["text_train"] in pilot_texts or any(r[key] in seen[key] for key in TEXT_KEYS):
                continue
            pilot_texts.add(r["text_train"])
        kept.append(r)
    return kept


def preprocess_dataset(rows):
    # each row needs: split, text_raw, sentiment, topic (id is optional)
    rows = list(rows)
    validate_rows(rows)
    rows = [{**r, "text_train": clean_sentence(r["text_raw"])} for r in rows]

    for r in rows:
        tokens = tokenize(r["text_train"])
        r["text_processed"] = " ".join(tokens)
        r["text_processed_nostop"] = " ".join(remove_stopwords(tokens))

    # empty rows go first, so they don't affect the filters below
    rows = filter_train_rows(drop_empty_rows(rows))
    vi_words = learn_vietnamese_words(r["text_train"] for r in rows if r["split"] == "train")

    rows = remove_train_overlaps(remove_label_conflicts(rows))
    return remove_pilot_overlaps(rows), vi_words
