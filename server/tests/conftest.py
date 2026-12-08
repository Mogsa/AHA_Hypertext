"""Shared stand-ins: no unit test may reach Claude, even on a machine where a key is set."""

import pytest
from aha import llm


@pytest.fixture(autouse=True)
def _no_source_naming(monkeypatch):
    """Naming sources from model knowledge (known.py) knows nothing in tests unless a test says otherwise."""
    monkeypatch.setattr(llm, "name_sources", lambda system, prompt: "NONE")
