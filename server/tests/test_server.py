import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from aha.find import Card
from aha.server import Handler


@pytest.fixture
def base(monkeypatch):
    monkeypatch.setattr(Handler, "find", staticmethod(lambda page, h: iter([Card("page", "a quote", h.text, page.title)])))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def post(base, body):
    req = urllib.request.Request(base + "/api/find", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return [json.loads(line) for line in r.read().decode().splitlines()]


def test_find_streams_cards_then_done(base):
    lines = post(base, {"url": "u", "title": "T", "sections": [{"heading": "H", "id": "h", "text": "Body."}], "highlight": {"text": "Body"}})
    assert lines[0]["card"]["quote"] == "a quote" and lines[0]["card"]["pointer"] == "Body"
    assert lines[-1] == {"done": True}


def test_bad_request_is_400(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, {"sections": []})
    assert e.value.code == 400


def test_health(base):
    with urllib.request.urlopen(base + "/api/health", timeout=5) as r:
        assert json.load(r) == {"ok": True}
