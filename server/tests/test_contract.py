"""The extension and the server must agree on what passes between them.

They share no code (plain JS on one side, Python on the other), so nothing else notices when a card field is
renamed on one side only, a new card group is never drawn, or the panel calls an address the server does not
answer. These tests read the extension's source for the names it uses and hold them against the real server.
"""

import dataclasses
import json
import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import get_args

import pytest
from aha import llm
from aha.find import Card, Group
from aha.server import Handler

EXTENSION = Path(__file__).resolve().parents[2] / "extension"
SOURCE = "\n".join(path.read_text() for path in sorted(EXTENSION.glob("*.js")))
PANEL = (EXTENSION / "sidepanel.js").read_text()
FIND_BODY = {"url": "u", "title": "T", "sections": [{"heading": "H", "id": "h", "text": "Body."}], "highlight": {"text": "Body"}}


def named(pattern: str, text: str = SOURCE) -> set[str]:
    return set(re.findall(pattern, text))


def test_every_card_field_the_extension_reads_is_one_the_server_sends():
    unpacked = ",".join(re.findall(r"\{([^{}]*)\}\s*=\s*card\b", SOURCE))  # const { quote, url: where } = card
    reads = named(r"\bcard\??\.(\w+)") | named(r"(\w+)\s*(?::\s*\w+)?\s*(?:,|$)", unpacked)
    assert reads, "the extension no longer reads cards as `card.<field>`; update this test's pattern"
    assert reads <= {f.name for f in dataclasses.fields(Card)}


def test_the_panel_draws_every_card_group_and_names_no_other():
    where = re.search(r"const WHERE = \{(.*?)\}", PANEL)
    assert where, "the panel's WHERE table of group labels has moved; update this test"
    drawn = named(r"(\w+):", where.group(1)) | named(r'card\.group === "(\w+)"')
    assert drawn == set(get_args(Group))


def test_every_verdict_the_panel_looks_for_is_one_the_check_can_give():
    looked_for = named(r'card\.fit === "(\w+)"')
    assert looked_for and looked_for <= set(llm.FITS)


@pytest.fixture
def base(monkeypatch, tmp_path):
    monkeypatch.setenv("AHA_DB", str(tmp_path / "graph.sqlite"))
    monkeypatch.setattr(Handler, "find", staticmethod(lambda page, h: iter([Card("page", "Body.", "why", page.title)])))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def status(url: str, body: dict | None = None) -> int:
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}), timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_every_address_the_extension_calls_is_answered_by_the_server(base):
    paths = named(r"[\"`/}](/api/\w+)")
    assert {"/api/find", "/api/link", "/api/graph"} <= paths
    for path in paths:
        as_get, as_post = status(base + path), status(base + path, {"not": "a real request"})
        assert {as_get, as_post} != {404}, f"the extension calls {path}, which the server does not answer"


def stream(base: str) -> list[dict]:
    request = urllib.request.Request(base + "/api/find", data=json.dumps(FIND_BODY).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as r:
        return [json.loads(line) for line in r.read().decode().splitlines()]


def test_the_panel_reads_every_kind_of_line_the_server_streams(base, monkeypatch):
    reads = named(r"\bmessage\.(\w+)", PANEL)
    sent = {key for line in stream(base) for key in line}
    assert sent == {"anchor", "card", "done"}

    def broken(page, h):
        raise RuntimeError("the model is down")

    monkeypatch.setattr(Handler, "find", staticmethod(broken))
    sent |= {key for line in stream(base) for key in line}
    assert "error" in sent and sent <= reads
