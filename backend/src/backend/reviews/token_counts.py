from collections import Counter
from collections.abc import Iterable
from threading import Lock

from ai.preprocessing import preprocess_text

from backend.reviews.schemas import ReviewTokenCount


class _ReviewTokenCounter:
    def __init__(self) -> None:
        self._lock = Lock()
        self._texts: Counter[str] = Counter()
        self._tokens: dict[str, frozenset[str]] = {}
        self._ranked: list[tuple[str, int]] = []

    def count(self, texts: Iterable[str], limit: int) -> list[ReviewTokenCount]:
        snapshot = Counter(texts)
        with self._lock:
            if snapshot != self._texts:
                self._refresh(snapshot)
            ranked = self._ranked[:limit]
        return [ReviewTokenCount(term=term, review_count=count) for term, count in ranked]

    def _refresh(self, snapshot: Counter[str]) -> None:
        tokens_by_text: dict[str, frozenset[str]] = {}
        counts: Counter[str] = Counter()
        for text, review_count in snapshot.items():
            tokens = self._tokens.get(text)
            if tokens is None:
                tokens = frozenset(preprocess_text(text, drop_stopwords=False).split())
            tokens_by_text[text] = tokens
            for term in tokens:
                counts[term] += review_count
        self._ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        self._texts = snapshot
        self._tokens = tokens_by_text


_counter = _ReviewTokenCounter()


def count_review_tokens(texts: Iterable[str], limit: int) -> list[ReviewTokenCount]:
    return _counter.count(texts, limit)
