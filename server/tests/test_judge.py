"""The T2 judge reads its model's reply strictly: anything unclear is a fail."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import anthropic
import pytest

spec = importlib.util.spec_from_file_location("judge", Path(__file__).resolve().parents[2] / "browser_test" / "judge.py")
judge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(judge)

CARD = {
    "page": "https://example.org",
    "highlight": "SIGReg",
    "quote": "SIGReg is a penalty.",
    "pointer": "defines it",
    "source": "Paper",
    "url": "https://example.org",
}


def reply_with(monkeypatch, tmp_path, text):
    monkeypatch.setenv("AHA_USAGE_LOG", str(tmp_path / "u.jsonl"))
    response = SimpleNamespace(model="claude-opus-5-5", usage=None, content=[SimpleNamespace(type="text", text=text)])
    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: response)))
    monkeypatch.setattr(anthropic, "Anthropic", lambda: fake)


@pytest.mark.parametrize(
    "text, passes",
    [
        ('{"addresses": "yes", "named": "yes", "faithful": "yes", "why": "defines it"}', True),
        ('Here: {"addresses": "partly", "named": "yes", "faithful": "yes", "why": "close"}', False),
        ("I think it is fine.", False),
    ],
)
def test_only_a_clear_yes_on_all_three_passes(monkeypatch, tmp_path, text, passes):
    reply_with(monkeypatch, tmp_path, text)
    assert judge.ask(CARD)["pass"] is passes


def test_only_quote_cards_are_judged():
    report = {
        "finds": [{"page": "p", "highlight": "h", "cards": [{"group": "own", "quote": "", "pointer": "x"}, {"group": "page", "quote": "q", "pointer": "y"}]}]
    }
    assert [c["quote"] for c in judge.quote_cards(report)] == ["q"]
