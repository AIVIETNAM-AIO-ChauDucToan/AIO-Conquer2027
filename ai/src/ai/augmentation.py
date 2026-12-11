import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score

from ai.data import DEFAULT_NOTEBOOKS_DATA_DIR
from ai.preprocessing import clean_sentence, remove_stopwords, tokenize
from ai.preprocessing.dataset import remove_label_conflicts, remove_train_overlaps

DEFAULT_VERIFIER_PATH = DEFAULT_NOTEBOOKS_DATA_DIR / "aug_verifier_raw.jsonl"
CANDIDATE_COLUMNS = ["id", "raw", "new", "spans", "candidate_source"]

NEGATION_WORDS = {"không", "chưa", "chẳng", "chả", "đừng"}
PUNCTUATION_RE = re.compile(r'[.,!?;:()"…]+')
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")

NATURAL_CS_TERMS = {
    "slide", "homework", "project", "lab", "deadline", "quiz", "exam", "test",
    "feedback", "teamwork", "group discussion", "syllabus", "online", "offline",
    "email", "case study", "presentation", "schedule", "software", "report",
    "workshop", "seminar", "assignment", "wifi", "office hour", "rubric",
    "code", "file", "laptop", "app", "web", "website", "link", "video", "record",
}

PROTECTED_SENTIMENT_VI = {
    "tốt", "hay", "xấu", "tệ", "kém", "chán", "vui", "nhiệt", "tận", "dễ", "khó",
    "rõ", "nhanh", "chậm", "hiệu", "quả", "thân", "thiện", "hài", "lòng", "thích",
    "ghét", "ổn", "tuyệt", "vời", "ngầu", "bận", "kỹ", "càng", "nhẹ", "nặng",
}

CURATED_PHRASE_RULES = [
    (r"(?<!\w)trang chiếu(?!\w)", "slide", "slide"),
    (r"(?<!\w)bài giảng điện tử(?!\w)", "slide", "slide"),
    (r"(?<!\w)bài tập về nhà(?!\w)", "homework", "homework"),
    (r"(?<!\w)bài tập lớn(?!\w)", "project", "project"),
    (r"(?<!\w)đồ án(?!\w)", "project", "project"),
    (r"(?<!\w)phòng thực hành(?!\w)", "phòng lab", "lab"),
    (r"(?<!\w)phòng thí nghiệm(?!\w)", "phòng lab", "lab"),
    (r"(?<!\w)phòng máy(?!\w)", "phòng lab", "lab"),
    (r"(?<!\w)thời hạn nộp(?!\w)", "deadline nộp", "deadline"),
    (r"(?<!\w)hạn nộp(?!\w)", "deadline", "deadline"),
    (r"(?<!\w)bài kiểm tra(?!\w)", "quiz", "quiz"),
    (r"(?<!\w)làm việc nhóm(?!\w)", "teamwork", "teamwork"),
    (r"(?<!\w)thảo luận nhóm(?!\w)", "group discussion", "group discussion"),
    (r"(?<!\w)đề cương(?!\w)", "syllabus", "syllabus"),
    (r"(?<!\w)trực tuyến(?!\w)", "online", "online"),
    (r"(?<!\w)thư điện tử(?!\w)", "email", "email"),
    (r"(?<!\w)ví dụ thực tế(?!\w)", "case study", "case study"),
    (r"(?<!\w)tình huống thực tế(?!\w)", "case study", "case study"),
    (r"(?<!\w)thuyết trình(?!\w)", "presentation", "presentation"),
    (r"(?<!\w)lịch học(?!\w)", "schedule", "schedule"),
    (r"(?<!\w)phần mềm(?!\w)", "software", "software"),
    (r"(?<!\w)báo cáo(?!\w)", "report", "report"),
    (r"(?<!\w)hội thảo(?!\w)", "workshop", "workshop"),
    (r"(?<!\w)phản hồi(?!\w)", "feedback", "feedback"),
    (r"(?<!\w)bài tập(?!\s+(?:ví dụ|mẫu|minh họa))(?!\w)", "assignment", "assignment"),
    (r"(?<!\w)bài thi(?!\w)", "exam", "exam"),
    (r"(?<!\w)kỳ thi(?!\w)", "exam", "exam"),
]

DEFAULT_REPLACEMENT_COUNTS = (300, 600, 900, 1150, 1400)
DEFAULT_MAX_F1_DROP_PP = 1.0


def _count_negation_words(sentence: str) -> int:
    return sum(w in NEGATION_WORDS for w in sentence.split())


def _list_punctuation(sentence: str) -> list[str]:
    return [w for w in sentence.split() if PUNCTUATION_RE.fullmatch(w)]


def _list_numbers(sentence: str) -> list[str]:
    return NUMBER_RE.findall(sentence)


def _check_ordered_context_preserved(
    old_sentence: str, new_sentence: str, english_spans: list[str]
) -> tuple[bool, str]:
    old_toks = old_sentence.split()
    new_toks = new_sentence.split()
    en_word_set = {w for sp in english_spans for w in sp.split()}

    kept_new = [w for w in new_toks if w not in en_word_set]
    it = iter(old_toks)
    if not all(tok in it for tok in kept_new):
        return False, "vietnamese context order changed or unexpected token added"

    removed_vi = Counter(old_toks) - Counter(kept_new)
    lost_sent = sorted(set(removed_vi) & PROTECTED_SENTIMENT_VI)
    if lost_sent:
        return False, f"protected sentiment words lost: {', '.join(lost_sent[:3])}"

    return True, "ok"


def validate_candidate_strict(
    old_sentence: str, new_sentence: str, english_spans: list[str]
) -> tuple[bool, str]:
    """Validate a code-switched rewrite before allowing in-place replacement."""
    new_clean = clean_sentence(new_sentence)
    spans_clean = [clean_sentence(sp) for sp in english_spans if sp and clean_sentence(sp)]
    if not spans_clean or new_clean == old_sentence:
        return False, "no change or missing english spans"

    single_en = [w for sp in spans_clean for w in sp.split()]
    if not 1 <= len(single_en) <= 4:
        return False, "english word count outside 1-4"
    if not all(re.fullmatch(r"[a-z][a-z\-']*", w) for w in single_en):
        return False, "invalid english token"
    if not all(re.search(r"(?<!\w)" + re.escape(sp) + r"(?!\w)", new_clean) for sp in spans_clean):
        return False, "english span not on word boundary"
    if not all(sp in NATURAL_CS_TERMS for sp in spans_clean):
        return False, "english span outside natural code-switching terms"
    if _count_negation_words(new_clean) != _count_negation_words(old_sentence):
        return False, "negation count changed"
    if _list_punctuation(new_clean) != _list_punctuation(old_sentence):
        return False, "punctuation changed"
    if _list_numbers(new_clean) != _list_numbers(old_sentence):
        return False, "numbers changed"
    if not 0.6 <= len(new_clean.split()) / max(len(old_sentence.split()), 1) <= 1.5:
        return False, "length ratio out of bounds"

    return _check_ordered_context_preserved(old_sentence, new_clean, spans_clean)


def generate_curated_candidates(
    train_df: pd.DataFrame, max_replacements: int = 2
) -> pd.DataFrame:
    """Generate validated Vietnamese-English candidates from training rows."""
    rows = []
    for r in train_df.sort_values("id").itertuples(index=False):
        text = r.text_train
        spans = []
        for pat, repl, span in CURATED_PHRASE_RULES:
            if len(spans) >= max_replacements:
                break
            if re.search(pat, text):
                text = re.sub(pat, repl, text, count=1)
                spans.append(span)
        if not spans:
            continue
        ok, _ = validate_candidate_strict(r.text_train, text, spans)
        if ok:
            rows.append(
                {
                    "id": r.id,
                    "raw": r.text_train,
                    "new": clean_sentence(text),
                    "spans": spans,
                    "candidate_source": "curated_phrase",
                }
            )
    if not rows:
        return pd.DataFrame(columns=CANDIDATE_COLUMNS)
    return pd.DataFrame(rows)


def review_verifier_cache(
    train_df: pd.DataFrame,
    verifier_path: Path | str | None = DEFAULT_VERIFIER_PATH,
) -> pd.DataFrame:
    """Load and strictly validate cached verifier rewrites from JSONL."""
    if verifier_path is None or not Path(verifier_path).is_file():
        return pd.DataFrame(columns=CANDIDATE_COLUMNS)

    verifier_df = pd.read_json(verifier_path, lines=True)
    if verifier_df.empty:
        return pd.DataFrame(columns=CANDIDATE_COLUMNS)

    train_by_id = train_df.set_index("id")
    kept = []
    for r in verifier_df.itertuples(index=False):
        if not getattr(r, "accepted", False):
            continue
        if r.id not in train_by_id.index:
            continue
        current_text = train_by_id.loc[r.id, "text_train"]
        if isinstance(current_text, pd.Series):
            current_text = current_text.iloc[0]
        if clean_sentence(r.raw) != current_text:
            continue
        ok, _ = validate_candidate_strict(current_text, r.new, r.spans)
        if not ok:
            continue
        kept.append(
            {
                "id": r.id,
                "raw": current_text,
                "new": clean_sentence(r.new),
                "spans": [clean_sentence(s) for s in r.spans],
                "candidate_source": "verifier_cache_strict",
            }
        )
    if not kept:
        return pd.DataFrame(columns=CANDIDATE_COLUMNS)
    return pd.DataFrame(kept).drop_duplicates("id").reset_index(drop=True)


def swap_in_rewritten_sentences(df: pd.DataFrame, rewrites: pd.DataFrame) -> pd.DataFrame:
    """Replace `text_train` in-place by `id` without adding or removing rows."""
    updated = df.copy()
    if rewrites.empty:
        return updated
    new_text_by_id = dict(zip(rewrites["id"], rewrites["new"], strict=True))
    to_swap = updated["id"].isin(new_text_by_id)
    updated.loc[to_swap, "text_train"] = updated.loc[to_swap, "id"].map(new_text_by_id)
    return updated


def _measure_simple_f1(train_df: pd.DataFrame, validation_df: pd.DataFrame) -> dict[str, float]:
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2).fit(train_df["text_train"])
    x_train = vec.transform(train_df["text_train"])
    x_val = vec.transform(validation_df["text_train"])
    scores = {}
    for task in ("sentiment", "topic"):
        model = LogisticRegression(max_iter=1000, C=5).fit(x_train, train_df[task])
        scores[task] = float(
            f1_score(validation_df[task], model.predict(x_val), average="macro")
        )
    return scores


def choose_replacement_count(
    train_df: pd.DataFrame,
    validation_df: pd.DataFrame,
    candidates_df: pd.DataFrame,
    options: tuple[int, ...] = DEFAULT_REPLACEMENT_COUNTS,
    max_drop_pp: float = DEFAULT_MAX_F1_DROP_PP,
) -> int:
    """Pick the largest replacement count whose validation macro-F1 drop <= max_drop_pp."""
    if (
        candidates_df.empty
        or validation_df.empty
        or train_df["sentiment"].nunique() < 2
        or train_df["topic"].nunique() < 2
    ):
        return 0

    base = _measure_simple_f1(train_df, validation_df)
    chosen = 0
    for how_many in options:
        if how_many > len(candidates_df):
            continue
        runs = []
        for seed in (1, 2, 3):
            picked = candidates_df.sample(n=how_many, random_state=seed)
            sc = _measure_simple_f1(swap_in_rewritten_sentences(train_df, picked), validation_df)
            runs.append([sc["sentiment"], sc["topic"]])
        f1_s, f1_t = np.mean(runs, axis=0)
        drop_s = (base["sentiment"] - f1_s) * 100
        drop_t = (base["topic"] - f1_t) * 100
        if max(drop_s, drop_t) <= max_drop_pp:
            chosen = how_many
    return chosen


def augment_dataset(
    df: pd.DataFrame,
    *,
    fixed_n: int | None = None,
    replacement_counts: tuple[int, ...] = DEFAULT_REPLACEMENT_COUNTS,
    max_f1_drop_pp: float = DEFAULT_MAX_F1_DROP_PP,
    verifier_path: Path | str | None = DEFAULT_VERIFIER_PATH,
    seed: int = 42,
) -> pd.DataFrame:
    """Apply in-place code-switching augmentation to train rows and prevent eval leakage."""
    train_df = df.loc[df["split"] == "train"]
    validation_df = df.loc[df["split"] == "validation"]

    curated = generate_curated_candidates(train_df)
    cached = review_verifier_cache(train_df, verifier_path=verifier_path)
    candidates = (
        pd.concat([curated, cached], ignore_index=True)
        .drop_duplicates("id")
        .sort_values("id")
        .reset_index(drop=True)
    )
    if fixed_n is not None:
        chosen_n = min(max(fixed_n, 0), len(candidates))
    else:
        chosen_n = choose_replacement_count(
            train_df,
            validation_df,
            candidates,
            options=replacement_counts,
            max_drop_pp=max_f1_drop_pp,
        )

    if chosen_n > 0:
        selected = candidates.sample(n=chosen_n, random_state=seed).sort_values("id")
    else:
        selected = candidates.iloc[0:0]

    updated = swap_in_rewritten_sentences(df, selected)
    swapped_ids = set(selected["id"])
    is_swapped = updated["id"].isin(swapped_ids)
    updated["is_codeswitch_aug"] = is_swapped.astype(int)

    if is_swapped.any():
        for idx in updated.index[is_swapped]:
            tokens = tokenize(updated.at[idx, "text_train"])
            updated.at[idx, "text_processed"] = " ".join(tokens)
            updated.at[idx, "text_processed_nostop"] = " ".join(remove_stopwords(tokens))

    cleaned_records = remove_train_overlaps(remove_label_conflicts(updated.to_dict("records")))
    return pd.DataFrame(cleaned_records).reset_index(drop=True)
