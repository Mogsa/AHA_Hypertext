"""Push in and pop out: the two chips at a selection ask one direction each.

"in" looks only in the text being read and may honestly find nothing; "out" looks
only outside it, with the labelled own-words fallback. The side panel's reader
view reads a page through /api/read.
"""

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from aha import find as finder
from aha.find import Card, Highlight
from aha.server import Handler
from aha.text import Page

PAGE = Page.build("https://a.org/p", "A", [{"heading": "H", "id": "h", "text": "SIGReg is a penalty. It keeps things spread."}])


@pytest.fixture
def calls(monkeypatch):
    seen: list[str] = []

    def in_page(page, h):
        seen.append("in")
        return [Card("page", "SIGReg is a penalty.", "defined here")]

    def elsewhere(page, h):
        seen.append("out")
        return []

    monkeypatch.setattr(finder, "in_page", in_page)
    monkeypatch.setattr(finder, "elsewhere", elsewhere)
    monkeypatch.setattr(finder, "own_words", lambda page, h: Card("own", "", "in AHA's words"))
    monkeypatch.setattr(finder, "quick_answer", lambda page, h: Card("answer", "", "quick"))
    monkeypatch.setattr(finder.sources, "google_enabled", lambda: True)
    monkeypatch.setattr(finder, "google_answer", lambda page, h: Card("google", "", "google"))
    return seen


def test_push_in_reads_only_the_page_and_has_no_fallback(calls, monkeypatch):
    monkeypatch.setattr(finder, "in_page", lambda page, h: calls.append("in") or [])
    cards = list(finder.find(PAGE, Highlight("SIGReg", question="why?", direction="in")))
    assert calls == ["in"]
    assert cards == []  # "not in this text" is an answer, not a reason to make one up


def test_pop_out_reads_only_outside_and_falls_back_labelled(calls):
    cards = list(finder.find(PAGE, Highlight("SIGReg", question="why?", direction="out")))
    assert calls == ["out"]
    assert [c.group for c in cards] == ["own"]


def test_no_quick_answer_or_google_card_in_either_direction(calls):
    for direction in ("in", "out"):
        groups = {c.group for c in finder.find(PAGE, Highlight("SIGReg", question="why?", direction=direction))}
        assert not groups & {"answer", "google"}


@pytest.fixture
def base(monkeypatch, tmp_path):
    monkeypatch.setenv("AHA_DB", str(tmp_path / "graph.sqlite"))
    asked: list[Highlight] = []
    monkeypatch.setattr(Handler, "find", staticmethod(lambda page, h: asked.append(h) or iter([])))
    monkeypatch.setattr(
        Handler,
        "read",
        staticmethod(
            lambda url: (url, "Gregor Mendel", [{"heading": "Rediscovery", "id": "r", "text": "Found again in 1900."}]) if "ok" in url else (url, "", [])
        ),
    )
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}", asked
    srv.shutdown()


def test_the_server_passes_the_direction_on(base):
    url, asked = base
    for direction, expect in (("in", "in"), ("out", "out"), ("sideways", ""), (None, "")):
        body = {"url": "u", "title": "T", "sections": [{"heading": "", "id": "", "text": "Body."}], "highlight": {"text": "Body"}, "direction": direction}
        req = urllib.request.Request(url + "/api/find", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5).read()
        assert asked[-1].direction == expect


def test_read_gives_a_page_as_aha_read_it(base):
    url, _ = base
    with urllib.request.urlopen(url + "/api/read?url=" + urllib.request.quote("https://ok.org/m", safe=""), timeout=5) as r:
        page = json.load(r)
    assert page["title"] == "Gregor Mendel" and page["sections"][0]["text"] == "Found again in 1900."


def test_read_says_so_when_a_page_has_no_text_or_no_address(base):
    url, _ = base
    for query in ("https://empty.org/x", "file:///etc/passwd"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(url + "/api/read?url=" + urllib.request.quote(query, safe=""), timeout=5)
        assert e.value.code in (400, 502)
        assert "error" in json.load(e.value)
