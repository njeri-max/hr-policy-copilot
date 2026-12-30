"""Find the clauses that match a question.

`LexicalRetriever` is BM25 in plain Python: instant, deterministic, no downloads.
`HybridRetriever` adds Chroma embeddings, which also match on meaning.
Both report a 0-1 confidence so callers can decline instead of guessing.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from app.policies import Clause

_STOP = frozenset(
    """a about am an and any are as at be been being but by can could did do does for from get
    had has have how i if in into is it its may me my need of on or our should so some than that
    the their them then there they this to up us was we what when where which who why will with
    would you your much many long take company policy work acacia works employee employees
    say tell please know want allowed happen happens""".split()
)
_SUFFIXES = ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ed", "es", "s", "e", "y")


def tokens(text: str) -> list[str]:
    out = []
    for word in re.findall(r"[a-z0-9]+", text.lower().replace("wi-fi", "wifi")):
        if word in _STOP:
            continue
        for suffix in _SUFFIXES:
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                word = word[: -len(suffix)]
                break
        out.append(word)
    return out


@dataclass(frozen=True)
class Hit:
    clause: Clause
    confidence: float


class Retriever(Protocol):
    min_confidence: float

    def search(self, query: str, k: int = 4) -> list[Hit]: ...


class LexicalRetriever:
    min_confidence = 0.5

    def __init__(self, clauses: Iterable[Clause]) -> None:
        self._clauses = list(clauses)
        # The title counts twice: it is the best summary of a clause.
        self._docs = [
            Counter(tokens(f"{c.title} {c.title} {c.policy} {c.text}")) for c in self._clauses
        ]
        self._lengths = [d.total() for d in self._docs]
        self._mean = sum(self._lengths) / len(self._lengths)
        df = Counter(t for d in self._docs for t in d)
        n = len(self._docs)
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self._unseen = math.log(1 + (n + 0.5) / 0.5)

    def search(self, query: str, k: int = 4) -> list[Hit]:
        terms = set(tokens(query))
        # Words found in no clause still count here, so off-topic questions score low.
        total = sum(self._idf.get(t, self._unseen) for t in terms)
        scored = []
        for clause, doc, length in zip(self._clauses, self._docs, self._lengths, strict=True):
            matched = [t for t in terms if t in doc]
            if not matched:
                continue
            norm = 1.2 * (0.25 + 0.75 * length / self._mean)
            score = sum(self._idf[t] * doc[t] * 2.2 / (doc[t] + norm) for t in matched)
            scored.append((score, Hit(clause, sum(self._idf[t] for t in matched) / total)))
        scored.sort(key=lambda s: (-s[0], s[1].clause.id))
        return [hit for _, hit in scored[:k]]


class HybridRetriever:
    """Reciprocal-rank fusion of BM25 and embeddings. Confidence is cosine similarity."""

    min_confidence = 0.4

    def __init__(self, clauses: Iterable[Clause]) -> None:
        # Optional extra: `uv sync --extra semantic`
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        items = list(clauses)
        self._by_id = {c.id: c for c in items}
        self._lexical = LexicalRetriever(items)
        client = chromadb.EphemeralClient(ChromaSettings(anonymized_telemetry=False))
        self._index: Any = client.get_or_create_collection(
            "clauses", configuration={"hnsw": {"space": "cosine"}}
        )
        self._index.upsert(
            ids=[c.id for c in items], documents=[f"{c.title}. {c.text}" for c in items]
        )

    def search(self, query: str, k: int = 4) -> list[Hit]:
        found = self._index.query(query_texts=[query], n_results=len(self._by_id))
        similarity = {i: 1 - d for i, d in zip(found["ids"][0], found["distances"][0], strict=True)}
        fused: Counter[str] = Counter()
        ranked = [found["ids"][0][:10], [h.clause.id for h in self._lexical.search(query, 10)]]
        for ids in ranked:
            for rank, clause_id in enumerate(ids):
                fused[clause_id] += 1 / (60 + rank)  # type: ignore[assignment]
        return [
            Hit(self._by_id[i], max(0.0, similarity.get(i, 0.0))) for i, _ in fused.most_common(k)
        ]


def build_retriever(kind: str, clauses: Iterable[Clause]) -> Retriever:
    return HybridRetriever(clauses) if kind == "hybrid" else LexicalRetriever(clauses)
