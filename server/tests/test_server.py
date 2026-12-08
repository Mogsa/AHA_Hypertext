import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import pytest
from aha.find import Card
from aha.server import Handler


@pytest.fixture
def base(monkeypatch, tmp_path):
    monkeypatch.setenv("AHA_DB", str(tmp_path / "graph.sqlite"))
    monkeypatch.setattr(Handler, "find", staticmethod(lambda page, h: iter([Card("page", "a quote", h.text, page.title)])))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def post(base, body, path="/api/find"):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return [json.loads(line) for line in r.read().decode().splitlines()]


def test_find_streams_cards_then_done(base):
    lines = post(base, {"url": "u", "title": "T", "sections": [{"heading": "H", "id": "h", "text": "Body."}], "highlight": {"text": "Body"}})
    assert lines[0] == {"anchor": 1}
    assert lines[1]["card"]["quote"] == "a quote" and lines[1]["card"]["pointer"] == "Body"
    assert lines[-1] == {"done": True}


def test_bad_request_is_400(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, {"sections": []})
    assert e.value.code == 400


def test_health(base):
    with urllib.request.urlopen(base + "/api/health", timeout=5) as r:
        assert json.load(r) == {"ok": True}


def get(base, path):
    with urllib.request.urlopen(base + path, timeout=5) as r:
        return json.load(r)


def test_follow_saves_a_link_that_shows_in_the_graph_and_as_a_backlink(base):
    post(
        base,
        {
            "url": "https://a.org/p#x",
            "title": "A",
            "sections": [{"heading": "H", "id": "h", "text": "Body."}],
            "highlight": {"text": "Body", "prefix": "", "suffix": "."},
        },
    )
    [reply] = post(
        base,
        {"from": 1, "to": {"url": "https://b.org/q", "title": "B", "quote": "An explanation.", "section": "S"}, "kind": "elsewhere", "pointer": "why"},
        "/api/link",
    )
    assert reply == {"edge": 1, "to": 2}
    everything = get(base, "/api/graph")
    assert [p["url"] for p in everything["pages"]] == ["https://a.org/p", "https://b.org/q"]
    assert everything["edges"][0]["from_id"] == 1 and everything["edges"][0]["to_id"] == 2
    on_b = get(base, "/api/graph?url=" + urllib.parse.quote("https://b.org/q#frag", safe=""))
    assert [a["quote"] for a in on_b["anchors"]] == ["An explanation."]
    assert on_b["backlinks"][0]["from_url"] == "https://a.org/p" and on_b["backlinks"][0]["from_quote"] == "Body"


def test_link_to_unknown_passage_is_400(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, {"from": 99, "to": 98, "kind": "manual"}, "/api/link")
    assert e.value.code == 400
