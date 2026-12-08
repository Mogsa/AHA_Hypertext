"""find.py with the model and Wikipedia replaced by fakes: no network, no cost."""

from types import SimpleNamespace

import pytest
from aha import find, llm, sources, web
from aha.find import Highlight
from aha.text import Page

PAGE = Page.build(
    "https://example.org/p",
    "Paper",
    [
        {"heading": "Intro", "id": "i", "text": "We regularise with SIGReg so embeddings stay spread. It works well."},
        {"heading": "Method", "id": "m", "text": "SIGReg is a penalty that matches embeddings to an isotropic Gaussian."},
    ],
)
H = Highlight("SIGReg", "We regularise with ", " so embeddings stay spread.")
URL = "https://stats.example.edu/normal"
BLOG = "https://someblog.example.com/post"
CITED = "https://arxiv.org/abs/1234.5678"
WEB = {
    BLOG: ("A blog", [{"heading": "", "id": "", "text": "Bell curves are everywhere, people say."}]),
    CITED: ("The cited paper", [{"heading": "Abstract", "id": "", "text": "We introduce SIGReg, a sketched isotropic Gaussian regulariser."}]),
    URL: ("Normal distribution", [{"heading": "Definition", "id": "def", "text": "A normal distribution is a bell-shaped probability distribution."}]),
}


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

    state.fits = None  # None: the check passes everything
    state.searched = []

    def judge(highlight, passage, quotes, question=""):
        state.judged = (highlight, passage, question)
        return state.fits or ["answers"] * len(quotes)

    monkeypatch.setattr(llm, "judge", judge)
    monkeypatch.setattr(llm, "cite", cite)
    monkeypatch.setattr(llm, "say", say)

    def search_web(system, prompt, max_searches=2):
        state.searched.append(prompt)
        return [(PAGE.url, "self"), (BLOG, "a blog"), (URL, "found title"), ("https://dead.example.org/x", "dead")]

    monkeypatch.setattr(llm, "search_web", search_web)
    state.engine, state.scholar, state.asked = [], [], []
    monkeypatch.setattr(sources, "web", lambda query, limit=5: state.asked.append(("web", query)) or state.engine)
    monkeypatch.setattr(sources, "semantic_scholar", lambda query, limit=4: state.asked.append(("scholar", query)) or state.scholar)
    monkeypatch.setattr(sources, "google_enabled", lambda: False)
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


# ---- trust: cited sources first, kinds of source, the "explains" check ------


def test_outside_pages_put_cited_first_then_better_kinds_and_block_nothing(fakes):
    h = Highlight(
        "SIGReg",
        "We regularise with ",
        " so.",
        cited=[{"url": CITED + "#x", "text": "Balestriero 2025"}, {"url": "", "text": "LeCun. A path towards autonomous machine intelligence. 2022"}],
    )
    pages = find._outside_pages(PAGE, h)
    assert [(p.url, cited) for p, cited in pages] == [(CITED, True), (URL, False), (BLOG, False)]
    assert "LeCun. A path towards" in fakes.searched[0]  # works cited without a link steer the search


def test_cards_say_what_kind_of_source_they_are(fakes):
    h = Highlight("SIGReg", cited=[{"url": CITED, "text": ""}])
    fakes.outside = [
        P("a blog", "Bell curves are everywhere, people say.", 2),
        P("the paper", "We introduce SIGReg, a sketched isotropic Gaussian regulariser.", 0),
    ]
    cards = find.elsewhere(PAGE, h)
    assert [(c.source_kind, c.cited) for c in cards] == [("paper", True), ("web page", False)]


def test_a_quote_that_does_not_explain_is_dropped_and_a_half_answer_goes_last(fakes):
    fakes.outside = [P("blog", "Bell curves are everywhere, people say.", 1), P("def", "A normal distribution is a bell-shaped probability distribution.", 0)]
    fakes.fits = ["partial", "answers"]
    cards = find.elsewhere(PAGE, H)  # order before the check: university page, then blog
    assert [(c.fit, c.source_kind) for c in cards] == [("answers", "web page"), ("partial", "university page")]
    fakes.fits = ["no", "answers"]
    assert [c.source_kind for c in find.elsewhere(PAGE, H)] == ["web page"]


def test_when_the_check_drops_everything_the_labelled_fallback_is_used(fakes):
    fakes.page = [P("where", "SIGReg is a penalty that matches embeddings to an isotropic Gaussian.")]
    fakes.fits = ["no"]
    assert [c.group for c in find.find(PAGE, H)] == ["own"]


def test_the_check_reads_plain_lines_and_keeps_a_card_when_unsure():
    assert llm.parse_fits("1: answers\n2: NO.\n3 : partial\nnonsense", 4) == ["answers", "no", "partial", "answers"]
    assert llm.parse_fits("", 2) == ["answers", "answers"]
    assert llm.parse_fits("7: no", 2) == ["answers", "answers"]


def test_a_broken_check_removes_nothing(monkeypatch):
    def boom():
        raise RuntimeError("no key")

    monkeypatch.setattr(llm, "client", boom)
    assert llm.judge("x", "y", ["a", "b"]) == ["answers", "answers"]


def test_kinds_of_source():
    assert web.kind("https://arxiv.org/abs/1")[0] == "paper"
    assert web.kind("https://en.wikipedia.org/wiki/X")[0] == "encyclopedia"
    assert web.kind("https://math.stackexchange.com/q/1") == ("question and answer site", 2)
    assert web.kind("https://cs.brown.edu/notes")[0] == "university page"
    assert web.kind("https://www.cam.ac.uk/x")[0] == "university page"
    assert web.kind("https://randomblog.io/x") == ("web page", 3)
    assert web.kind("https://notarxiv.org/x")[0] == "web page"


# ---- the typed question --------------------------------------------------


def test_a_typed_question_gets_a_quick_answer_first_then_quotes(fakes):
    fakes.page = [P("where", "SIGReg is a penalty that matches embeddings to an isotropic Gaussian.")]
    h = Highlight("SIGReg", "We regularise with ", " so.", question="why a Gaussian?")
    cards = list(find.find(PAGE, h))
    assert [c.group for c in cards] == ["answer", "page"]
    assert cards[0].pointer == "It is a regulariser." and cards[0].quote == ""
    assert "why a Gaussian?" in fakes.said[0] and "why a Gaussian?" in fakes.searched[0]
    assert fakes.judged[2] == "why a Gaussian?"


def test_a_question_with_no_highlight_reads_the_page_and_needs_no_fallback(fakes):
    h = Highlight("", question="what is SIGReg?")
    cards = list(find.find(PAGE, h))
    assert [c.group for c in cards] == ["answer"]  # no quotes found, and no second own-words card
    assert len(fakes.said) == 1 and "The page begins" in fakes.said[0]
    assert "highlighted" not in fakes.searched[0].lower()


def test_without_a_question_nothing_changes(fakes):
    fakes.page = [P("where", "SIGReg is a penalty that matches embeddings to an isotropic Gaussian.")]
    assert [c.group for c in find.find(PAGE, H)] == ["page"] and fakes.said == []


# ---- more than one search engine, paper mode, Google kept apart ------------


def test_in_a_paper_semantic_scholar_is_asked_and_its_papers_go_first(fakes):
    fakes.scholar = [(CITED, "The cited paper")]
    pages = find._outside_pages(PAGE, Highlight("SIGReg", mode="paper"))
    assert [p.url for p, _ in pages][0] == CITED
    assert ("scholar", "SIGReg") in fakes.asked


def test_on_a_web_page_semantic_scholar_is_not_asked(fakes):
    find._outside_pages(PAGE, Highlight("SIGReg"))
    assert [who for who, _ in fakes.asked] == ["web"]


def test_pages_from_every_engine_are_merged_once_and_accurate_kinds_come_first(fakes):
    fakes.engine = [(BLOG, "again"), (CITED, "paper via the extra engine")]
    pages = find._outside_pages(PAGE, H)
    assert [p.url for p, _ in pages] == [CITED, URL, BLOG]  # paper, university page, blog; the blog only once


def test_one_engine_failing_does_not_lose_the_others(fakes, monkeypatch):
    def boom(query, limit=5):
        raise OSError("down")

    monkeypatch.setattr(sources, "web", boom)
    assert [p.url for p, _ in find._outside_pages(PAGE, H)] == [URL, BLOG]


def test_googles_answer_is_one_separate_last_card_and_its_links_are_never_fetched(fakes, monkeypatch):
    fetched = []
    monkeypatch.setattr(web, "fetch", lambda url: fetched.append(url) or WEB.get(url, ("", [])))
    monkeypatch.setattr(sources, "google_enabled", lambda: True)
    monkeypatch.setattr(
        sources,
        "google",
        lambda prompt: {
            "text": "Gemini says so.",
            "chip": "<div>chip</div>",
            "links": [{"uri": "https://vertexaisearch.cloud.google.com/x", "title": "example.com"}],
        },
    )
    fakes.page = [P("where", "SIGReg is a penalty that matches embeddings to an isotropic Gaussian.")]
    cards = list(find.find(PAGE, H))
    assert [c.group for c in cards] == ["page", "google"]
    assert cards[-1].pointer == "Gemini says so." and cards[-1].extra["chip"] == "<div>chip</div>"
    assert not any("vertexaisearch" in url for url in fetched)
