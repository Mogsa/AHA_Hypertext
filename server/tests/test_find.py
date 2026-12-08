"""find.py with the model and Wikipedia replaced by fakes: no network, no cost."""

from types import SimpleNamespace

import pytest

from aha import find, llm, web
from aha.find import Highlight
from aha.text import Page

PAGE = Page.build("https://example.org/p", "Paper", [
    {"heading": "Intro", "id": "i", "text": "We regularise with SIGReg so embeddings stay spread. It works well."},
    {"heading": "Method", "id": "m", "text": "SIGReg is a penalty that matches embeddings to an isotropic Gaussian."},
])
H = Highlight("SIGReg", "We regularise with ", " so embeddings stay spread.")
URL = "https://stats.example.edu/normal"
WEB = {URL: ("Normal distribution", [{"heading": "Definition", "id": "def", "text": "A normal distribution is a bell-shaped probability distribution."}])}


def P(note, quote, doc=0):
    return llm.Pointer(note, quote, doc, 0)


@pytest.fixture
def fakes(monkeypatch):
    state = SimpleNamespace(page=[], outside=[], said=[])

    def cite(system, documents, question):
        return state.page if len(documents) == 1 and documents[0][0] == "Paper" else state.outside

    def say(system, prompt, max_tokens=400):
        state.said.append(prompt)
        return "It is a regulariser."

    monkeypatch.setattr(llm, "cite", cite)
    monkeypatch.setattr(llm, "say", say)
    monkeypatch.setattr(llm, "search_web", lambda system, prompt, max_searches=2: [(PAGE.url, "self"), (URL, "found title"), ("https://dead.example.org/x", "dead")])
    monkeypatch.setattr(web, "fetch", lambda url: WEB.get(url, ("", [])))
    return state


def test_page_card_has_exact_quote_and_its_section(fakes):
    fakes.page = [P("where it is defined", "SIGReg is a penalty that matches embeddings to an isotropic Gaussian.")]
    cards = find.in_page(PAGE, H)
    assert len(cards) == 1 and cards[0].group == "page" and cards[0].section == "Method"
    assert cards[0].quote in cards[0].section_text


def test_invented_quote_is_never_shown(fakes):
    fakes.page = [P("made up", "SIGReg was invented in 1990 by nobody.")]
    assert find.in_page(PAGE, H) == []


def test_the_highlighted_sentence_itself_is_not_offered(fakes):
    fakes.page = [P("same place", "We regularise with SIGReg so embeddings stay spread.")]
    assert find.in_page(PAGE, H) == []


def test_elsewhere_card_points_to_the_fetched_page_and_section(fakes):
    fakes.outside = [P("background", "A normal distribution is a bell-shaped probability distribution.")]
    cards = find.elsewhere(PAGE, H)
    assert len(cards) == 1 and cards[0].group == "elsewhere"
    assert cards[0].url == URL + "#def" and cards[0].section == "Definition"
    assert cards[0].source_title == "stats.example.edu: Normal distribution"


def test_elsewhere_drops_quotes_not_in_the_fetched_page(fakes):
    fakes.outside = [P("wrong", "Something the page does not say."), P("bad index", "x", doc=9)]
    assert find.elsewhere(PAGE, H) == []


def test_own_words_only_when_no_quote_anywhere(fakes):
    cards = list(find.find(PAGE, H))
    assert [c.group for c in cards] == ["own"] and cards[0].quote == ""
    fakes.page = [P("defined", "SIGReg is a penalty that matches embeddings to an isotropic Gaussian.")]
    assert [c.group for c in find.find(PAGE, H)] == ["page"]


def test_pointers_from_blocks_reads_citations():
    cit = SimpleNamespace(cited_text="Exact words. ", document_index=0, start_char_index=7)
    blocks = [
        SimpleNamespace(type="text", text="Preamble", citations=None),
        SimpleNamespace(type="text", text=" where it is defined ", citations=[cit]),
        SimpleNamespace(type="thinking", thinking=""),
    ]
    assert llm.pointers_from_blocks(blocks) == [llm.Pointer("where it is defined", "Exact words.", 0, 7)]
