"""The cost cuts in a Find: matching passages only, model knowledge before web search, the card store,
and the small model quoting first. Stand-ins only: no network, no cost."""

from types import SimpleNamespace

import pytest
from aha import cache, excerpt, find, llm, sources, web
from aha.find import Highlight
from aha.text import Page

PAGE = Page.build("https://example.org/p", "Paper", [{"heading": "Intro", "id": "i", "text": "We regularise with SIGReg so embeddings stay spread."}])
H = Highlight("SIGReg", "We regularise with ", " so embeddings stay spread.")
VICREG = "https://arxiv.org/abs/2105.04906"
WIKI = "https://en.wikipedia.org/wiki/Covariance_matrix"
BLOG = "https://someblog.example.com/post"
WEB = {
    VICREG: ("VICReg", [{"heading": "Method", "id": "m", "text": "The covariance term pushes off-diagonal entries to zero."}]),
    WIKI: ("Covariance matrix", [{"heading": "", "id": "", "text": "A covariance matrix is a square matrix of covariances."}]),
    BLOG: ("A blog", [{"heading": "", "id": "", "text": "SIGReg keeps embeddings spread out, says this blog."}]),
}


@pytest.fixture
def fakes(monkeypatch):
    state = SimpleNamespace(named="NONE", searched=[], engine=[], cite_docs=[], outside=[], page=[])
    monkeypatch.setattr(find, "SEARCH_POLICY", "fallback")  # these tests check the knowledge-first order

    monkeypatch.setattr(llm, "name_sources", lambda system, prompt: state.named)

    def search_web(system, prompt, max_searches=2):
        state.searched.append(prompt)
        return [(BLOG, "a blog")]

    def cite(system, documents, question):
        state.cite_docs.append(documents)
        if len(documents) == 1 and documents[0][0] == "Paper":
            return state.page
        return state.outside.pop(0) if state.outside else []

    monkeypatch.setattr(llm, "search_web", search_web)
    monkeypatch.setattr(llm, "cite", cite)
    monkeypatch.setattr(llm, "judge", lambda highlight, passage, quotes, question="": ["answers"] * len(quotes))
    monkeypatch.setattr(llm, "say", lambda system, prompt, max_tokens=400: "own words")
    monkeypatch.setattr(sources, "web", lambda query, limit=5: state.engine)
    monkeypatch.setattr(sources, "semantic_scholar", lambda query, limit=4: [])
    monkeypatch.setattr(sources, "google_enabled", lambda: False)
    monkeypatch.setattr(web, "fetch", lambda url: WEB.get(url, ("", [])))
    return state


def P(note, quote, doc=0):
    return llm.Pointer(note, quote, doc, 0)


# ---- model knowledge first --------------------------------------------------


def test_two_known_sources_mean_no_web_search(fakes):
    fakes.named = "arxiv: 2105.04906\nwikipedia: Covariance matrix"
    pages, searched = find._outside_pages_searched(PAGE, H)
    assert not searched and fakes.searched == []
    assert sorted(p.url for p, _ in pages) == sorted([VICREG, WIKI])


def test_a_named_source_that_leads_nowhere_does_not_count_and_the_web_is_searched(fakes):
    fakes.named = "arxiv: 2105.04906\nwikipedia: An Article That Does Not Exist"
    pages, searched = find._outside_pages_searched(PAGE, H)
    assert searched and len(fakes.searched) == 1
    assert {p.url for p, _ in pages} == {VICREG, BLOG}


def test_when_known_sources_give_no_quote_the_web_is_searched_once(fakes):
    fakes.named = "arxiv: 2105.04906\nwikipedia: Covariance matrix"
    fakes.outside = [[], [P("blog", "SIGReg keeps embeddings spread out, says this blog.", 0)]]
    cards = find.elsewhere(PAGE, H)
    assert len(fakes.searched) == 1
    assert [c.url for c in cards] == [BLOG]


def test_when_known_sources_give_a_quote_there_is_no_search(fakes):
    fakes.named = "arxiv: 2105.04906\nwikipedia: Covariance matrix"
    fakes.outside = [[P("def", "A covariance matrix is a square matrix of covariances.", 1)]]
    cards = find.elsewhere(PAGE, H)
    assert fakes.searched == [] and len(cards) == 1 and cards[0].source_kind == "encyclopedia"


# ---- only matching passages are read -----------------------------------------


def _long_page() -> Page:
    filler = [{"heading": f"Part {i}", "id": f"p{i}", "text": ("Unrelated words about training schedules. " * 60)} for i in range(12)]
    target = {"heading": "Regularisers", "id": "r", "text": "SIGReg is a sketched isotropic Gaussian regulariser for embeddings."}
    return Page.build("https://long.example.org", "Long", filler[:6] + [target] + filler[6:])


def test_a_short_page_is_sent_whole():
    page = WEB[WIKI]
    p = Page.build(WIKI, page[0], page[1])
    assert excerpt.pick(p, "covariance") == p.text


def test_a_long_page_is_cut_to_the_passages_that_match_within_budget():
    page = _long_page()
    assert len(page.text) > excerpt.BUDGET_CHARS
    sent = excerpt.pick(page, excerpt.query_for("SIGReg", "We regularise with [[SIGReg]]"))
    assert "SIGReg is a sketched isotropic Gaussian regulariser" in sent
    assert len(sent) <= excerpt.BUDGET_CHARS + 200


def test_outside_pages_are_sent_as_excerpts_but_quotes_are_checked_against_the_whole_page(fakes, monkeypatch):
    long_page = _long_page()
    url = long_page.url
    WEB[url] = ("Long", [{"heading": s.heading, "id": s.id, "text": s.text} for s in long_page.sections])
    try:
        fakes.named = f"url: {url}\narxiv: 2105.04906"
        fakes.outside = [[P("here", "SIGReg is a sketched isotropic Gaussian regulariser for embeddings.", 1)]]
        monkeypatch.setattr(web, "is_public_url", lambda u: True)
        cards = find.elsewhere(PAGE, H)
        sent = dict(fakes.cite_docs[0])  # the first round: the sources the model named
        assert len(sent["Long"]) < len(long_page.text)
        assert [c.section for c in cards] == ["Regularisers"]
    finally:
        del WEB[url]


# ---- the card store -------------------------------------------------------------


def test_the_same_highlight_twice_is_answered_from_the_store(fakes, tmp_path, monkeypatch):
    monkeypatch.delenv("AHA_CACHE", raising=False)
    assert cache.open(tmp_path / "c.sqlite")
    try:
        text = "We regularise with SIGReg so embeddings stay spread. SIGReg is a penalty on embeddings."
        page = Page.build(PAGE.url, "Paper", [{"heading": "Method", "id": "m", "text": text}])
        fakes.page = [P("where", "SIGReg is a penalty on embeddings.")]
        first = [c.to_dict() for c in find.find(page, H)]
        calls = len(fakes.cite_docs)
        second = [c.to_dict() for c in find.find(page, H)]
        assert first == second and first and len(fakes.cite_docs) == calls  # no Claude call the second time
        other = Highlight("embeddings", "SIGReg is a penalty on ", ".")
        list(find.find(page, other))
        assert len(fakes.cite_docs) > calls  # a different highlight is a new Find
    finally:
        cache.close()


def test_a_find_with_no_quote_is_not_stored(fakes, tmp_path, monkeypatch):
    monkeypatch.delenv("AHA_CACHE", raising=False)
    assert cache.open(tmp_path / "c.sqlite")
    try:
        assert [c.group for c in find.find(PAGE, H)] == ["own"]
        calls = len(fakes.cite_docs)
        list(find.find(PAGE, H))
        assert len(fakes.cite_docs) > calls
    finally:
        cache.close()


# ---- the small model quotes first, the larger one only when it finds nothing -----


def _response(model, pointers):
    blocks = [
        SimpleNamespace(type="text", text=note, citations=[SimpleNamespace(cited_text=quote, document_index=0, start_char_index=0)]) for note, quote in pointers
    ]
    return SimpleNamespace(stop_reason="end_turn", content=blocks, model=model)


def test_the_small_model_answers_first_and_the_documents_are_cached(monkeypatch):
    sent = []

    def send(call, beta=True, **request):
        sent.append(request)
        return _response(request["model"], [("defined", "Exact words.")])

    monkeypatch.setattr(llm, "_send", send)
    monkeypatch.setattr(llm, "QUOTE_MODEL", "claude-haiku-5-5")
    found = llm.cite("sys", [("A", "text a"), ("B", "text b")], "q?")
    assert [p.quote for p in found] == ["Exact words."]
    assert [r["model"] for r in sent] == ["claude-haiku-5-5"]
    content = sent[0]["messages"][0]["content"]
    assert content[-2]["cache_control"] == {"type": "ephemeral"} and "cache_control" not in content[0]
    assert content[-1] == {"type": "text", "text": "q?"}


def test_when_the_small_model_cites_nothing_the_larger_one_reads_once(monkeypatch):
    sent = []

    def send(call, beta=True, **request):
        sent.append(request["model"])
        return _response(request["model"], [] if request["model"] == "claude-haiku-5-5" else [("found", "Words.")])

    monkeypatch.setattr(llm, "_send", send)
    monkeypatch.setattr(llm, "QUOTE_MODEL", "claude-haiku-5-5")
    assert [p.quote for p in llm.cite("sys", [("A", "text")], "q?")] == ["Words."]
    assert sent == ["claude-haiku-5-5", llm.MODEL]


def test_quote_model_set_to_the_main_model_makes_one_call(monkeypatch):
    sent = []
    monkeypatch.setattr(llm, "_send", lambda call, beta=True, **r: sent.append(r["model"]) or _response(r["model"], []))
    monkeypatch.setattr(llm, "QUOTE_MODEL", llm.MODEL)
    assert llm.cite("sys", [("A", "text")], "q?") == []
    assert sent == [llm.MODEL]


# ---- found in the head-to-head on the Mac -------------------------------------------


def test_the_paper_being_read_is_never_an_outside_source_whatever_its_address(fakes):
    paper = Page.build("https://arxiv.org/html/2511.08544v2", "LeJEPA", [{"heading": "", "id": "", "text": "We use SIGReg here."}])
    fakes.named = "arxiv: 2511.08544\narxiv: 2105.04906\nwikipedia: Covariance matrix"
    pages, _ = find._outside_pages_searched(paper, Highlight("SIGReg"))
    assert all("2511.08544" not in p.url for p, _ in pages)


def test_a_long_title_is_cut_before_it_reaches_the_api(monkeypatch):
    sent = []
    monkeypatch.setattr(llm, "_send", lambda call, beta=True, **r: sent.append(r) or _response(r["model"], [("n", "q")]))
    llm.cite("sys", [("Figure 1. " + "A very long caption. " * 60, "text")], "q?")
    assert len(sent[0]["messages"][0]["content"][0]["title"]) <= 500


def test_a_note_that_only_repeats_the_quote_is_replaced_by_the_line_before_it():
    cit = SimpleNamespace(cited_text="The covariance term pushes entries to zero.", document_index=0, start_char_index=3)
    blocks = [
        SimpleNamespace(type="text", text="Why off-diagonal terms vanish: ", citations=None),
        SimpleNamespace(type="text", text="The covariance term pushes entries to zero.", citations=[cit]),
        SimpleNamespace(type="text", text="Second place, ", citations=None),
        SimpleNamespace(type="text", text="where it is defined", citations=[cit]),
    ]
    assert [p.note for p in llm.pointers_from_blocks(blocks)] == ["Why off-diagonal terms vanish", "where it is defined"]


def test_a_caption_long_title_is_shortened_on_the_card(fakes, monkeypatch):
    caption = "Figure 1. LeJEPA overview. " + "Training loss correlates with probe accuracy. " * 20
    page = Page.build(
        PAGE.url, caption, [{"heading": "M", "id": "m", "text": "We regularise with SIGReg so embeddings stay spread. SIGReg is a penalty on embeddings."}]
    )
    monkeypatch.setattr(llm, "cite", lambda system, documents, question: [P("where", "SIGReg is a penalty on embeddings.")])
    cards = find.in_page(page, H)
    assert cards and len(cards[0].source_title) <= 120
