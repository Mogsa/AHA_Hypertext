"""Shared stand-ins: no unit test may reach Claude, even on a machine where a key is set."""

import pytest
from aha import llm


@pytest.fixture(autouse=True)
def _no_source_naming(monkeypatch):
    """Naming sources from model knowledge (known.py) knows nothing in tests unless a test says otherwise."""
    monkeypatch.setattr(llm, "name_sources", lambda system, prompt: "NONE")


@pytest.fixture(autouse=True)
def _pick_keeps_order(monkeypatch):
    """The pick step keeps the small model's first quotes in order unless a test says otherwise."""
    monkeypatch.setattr(llm, "pick", lambda highlight, passage, question, candidates, keep=3: [(i, n) for i, (_, n, _) in enumerate(candidates[:keep])])
