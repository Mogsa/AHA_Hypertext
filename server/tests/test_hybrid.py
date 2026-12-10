"""The hybrid Find: a word-filtered slice of the page first, search driven by the small model, and a second look
(the pick step) that keeps the best few outside quotes. Stand-ins only: no network, no cost."""

from types import SimpleNamespace

import anthropic
import pytest
from aha import excerpt, find, llm, sources, web
from aha.find import Highlight
from aha.text import Page

REAL_PICK = llm.pick  # the shared stand-in replaces llm.pick during each test

# --- the page slice --------------------------------------------------------------------------------------------

FILLER = " ".join(f"Unrelated sentence number {i} talks about weather." for i in range(400))
LONG = FILLER + " Isotropy means every direction has the same spread. SIGReg pushes embeddings toward isotropy. " + FILLER


def test_slice_keeps_matching_sentences_with_one_either_side_and_marks_gaps():
    part = excerpt.slice_around(LONG, "SIGReg", budget=2000)
    assert "SIGReg pushes embeddings toward isotropy." in part
    assert "Isotropy means every direction has the same spread." in part  # the sentence before
    assert part.startswith("[...] ") is False and "weather" in part  # neighbours come along
    assert len(part) < 2000


def test_slice_is_empty_when_the_page_fits_or_nothing_matches():
    assert excerpt.slice_around("Short page. SIGReg here.", "SIGReg") == ""
    assert excerpt.slice_around(LONG, "zebra") == ""


def test_slice_puts_the_rarest_word_first_when_the_budget_is_tight():
    text = " ".join("Embeddings are vectors." for _ in range(300)) + " The SIGReg embeddings term is new."
    part = excerpt.slice_around(text, "SIGReg embeddings", budget=200)
    assert "SIGReg" in part


def test_in_page_reads_the_slice_first_and_the_whole_page_only_when_it_finds_nothing(monkeypatch):
    page = Page.build("https://example.org/p", "P", [{"heading": "", "id": "", "text": LONG}])
    h = Highlight("SIGReg", "", " pushes embeddings")
    read: list[int] = []

    def cite(system, documents, question):
        read.append(len(documents[0][1]))
        return [] if len(read) == 1 else [llm.Pointer("spread", "Isotropy means every direction has the same spread.", 0, 0)]

    monkeypatch.setattr(llm, "cite", cite)
    monkeypatch.setattr(llm, "judge", lambda *a, **k: ["answers"] * len(a[2]))
    cards = find.in_page(page, h)
    assert read[0] < len(LONG) and read[1] == len(LONG)
    assert [c.quote for c in cards] == ["Isotropy means every direction has the same spread."]


# --- the pick step ---------------------------------------------------------------------------------------------


def test_parse_picks_reads_numbers_and_notes_and_ignores_the_rest():
    fallback = [(0, "a")]
    assert llm.parse_picks("2: how it spreads\n1. : x\nnoise\n2: again\n5: out of range", 3, 3, fallback) == [(1, "how it spreads"), (0, "x")]
    assert llm.parse_picks("NONE", 3, 3, fallback) == []
    assert llm.parse_picks("I cannot tell", 3, 3, fallback) == fallback
    assert llm.parse_picks("1: a\n2: b\n3: c", 3, 2, fallback) == [(0, "a"), (1, "b")]


def test_pick_fails_open_with_the_first_quotes(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("no network")

    monkeypatch.setattr(llm, "_send", broken)
    monkeypatch.setattr(llm, "PICK_MODEL", "claude-sonnet-5-5")
    cands = [("A", "n1", "q1"), ("B", "n2", "q2"), ("C", "n3", "q3"), ("D", "n4", "q4")]
    assert REAL_PICK("w", "p", "", cands, keep=3) == [(0, "n1"), (1, "n2"), (2, "n3")]


PAGE = Page.build("https://example.org/p", "Paper", [{"heading": "Intro", "id": "i", "text": "We regularise with SIGReg so embeddings stay spread."}])
H = Highlight("SIGReg", "We regularise with ", " so embeddings stay spread.")
OUT = [Page.build(f"https://example.org/{n}", n, [{"heading": "", "id": "", "text": f"Quote from {n} explains it."}]) for n in ("one", "two", "three", "four")]


def test_outside_quotes_go_through_the_pick_step_which_orders_them_and_rewrites_notes(monkeypatch):
    asked = []
    monkeypatch.setattr(
        llm,
        "cite",
        lambda system, documents, question: (
            asked.append(question) or [llm.Pointer(f"note {i}", f"Quote from {p.title} explains it.", i, 0) for i, p in enumerate(OUT)]
        ),
    )
    monkeypatch.setattr(llm, "judge", lambda *a, **k: ["answers"] * len(a[2]))
    seen = []

    def pick(highlight, passage, question, candidates, keep=3):
        seen.append(candidates)
        return [(3, "the clearest"), (1, "")]

    monkeypatch.setattr(llm, "pick", pick)
    cards = find._quotes_from([(p, False) for p in OUT], H)
    assert f"up to {find.PLACES} places" in asked[0]
    assert len(seen[0]) == 4 and seen[0][0][1] == "note 0"
    assert [(c.quote, c.pointer) for c in cards] == [("Quote from four explains it.", "the clearest"), ("Quote from two explains it.", "note 1")]


# --- search driven by the small model --------------------------------------------------------------------------


def _search_reply(urls):
    return SimpleNamespace(
        stop_reason="end_turn",
        content=[
            SimpleNamespace(type="web_search_tool_result", content=[SimpleNamespace(url=u, title=u) for u in urls]),
            SimpleNamespace(type="text", text=urls[0]),
        ],
    )


def test_search_uses_the_small_model_without_betas(monkeypatch):
    sent = []
    monkeypatch.setattr(llm, "_send", lambda call, beta=True, **r: sent.append((beta, r)) or _search_reply(["https://a.org", "https://b.org"]))
    monkeypatch.setattr(llm, "SEARCH_MODEL", "claude-haiku-5-5")
    assert [u for u, _ in llm.search_web("sys", "q")] == ["https://a.org", "https://b.org"]
    beta, request = sent[0]
    assert beta is False and request["model"] == "claude-haiku-5-5" and "betas" not in request and "fallbacks" not in request


def test_search_falls_back_to_the_main_model_when_the_small_one_fails(monkeypatch):
    sent = []

    def send(call, beta=True, **r):
        sent.append(r["model"])
        if r["model"] == "claude-haiku-5-5":
            raise anthropic.APIError.__new__(anthropic.APIError)  # what the API raises when the small model cannot search
        return _search_reply(["https://a.org"])

    monkeypatch.setattr(llm, "_send", send)
    monkeypatch.setattr(llm, "SEARCH_MODEL", "claude-haiku-5-5")
    assert [u for u, _ in llm.search_web("sys", "q")] == ["https://a.org"]
    assert sent == ["claude-haiku-5-5", llm.MODEL]


def test_by_default_one_search_runs_beside_the_named_sources(monkeypatch):
    calls = []
    monkeypatch.setattr(find, "SEARCH_POLICY", "always")
    monkeypatch.setattr(llm, "name_sources", lambda system, prompt: calls.append("name") or "NONE")
    monkeypatch.setattr(llm, "search_web", lambda system, prompt, max_searches=2: calls.append("claude") or [])
    monkeypatch.setattr(sources, "web", lambda ask: calls.append("engine") or [])
    monkeypatch.setattr(web, "fetch", lambda url: pytest.fail("nothing to fetch"))
    pages, searched = find._outside_pages_searched(PAGE, H)
    assert searched and pages == []
    assert sorted(calls) == ["claude", "engine", "name"]
