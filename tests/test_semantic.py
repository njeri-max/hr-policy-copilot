"""Runs only when the `semantic` extra is installed."""

import pytest

from app.rag import build_retriever

pytest.importorskip("chromadb")


def test_matches_on_meaning(policies):
    retriever = build_retriever("hybrid", policies.clauses.values())
    hits = retriever.search("Can I expense a cab?", k=4)
    assert "TE-4.2" in [h.clause.id for h in hits]
    assert all(0 <= h.confidence <= 1.001 for h in hits)
