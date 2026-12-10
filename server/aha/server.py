"""The local server the extension talks to.

    uv run python -m aha.server            # http://127.0.0.1:8765

POST /api/find  {url, title, sections:[{heading,id,text}], highlight:{text,prefix,suffix,cited:[{url,text}]}, question, mode: "paper"|"web"}  (highlight or question, or both)
  -> one JSON object per line: {"anchor": id} for the saved highlight, then a
     {"card": ...} as each is ready, then {"done": true}
     "direction": "in" (only the text itself) | "out" (only outside it) | absent (both, the older Find)
GET  /api/read?url=...     -> {url, title, sections}: a page as AHA read it, for the reader view in the side panel
POST /api/link  {from: anchor id, to: anchor id | {url, title, quote, section}, kind, pointer}
  -> {"edge": id, "to": anchor id}     (saves a link the reader followed or drew)
GET  /api/graph            -> everything, for the map
GET  /api/graph?url=...    -> what is saved on one page
GET  /api/health           -> {"ok": true}
"""

from __future__ import annotations

import argparse
import json
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import cache, graph, replay, web
from . import find as finder
from .text import Page

HOST, PORT = "127.0.0.1", 8765
MAX_BODY = 5_000_000


def read_page(url: str) -> tuple[str, str, list[dict]]:
    """(url read, title, sections) of a page, fetched by this server, through the local store."""
    return cache.fetched_page(url, web.fetch_readable)


class Handler(BaseHTTPRequestHandler):
    find = staticmethod(finder.find)  # replaced in tests
    read = staticmethod(read_page)  # replaced in tests

    def _cors(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin.startswith(("chrome-extension://", "http://127.0.0.1", "http://localhost")):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _json(self, status: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self) -> None:
        parts = urllib.parse.urlsplit(self.path)
        if parts.path == "/api/health":
            self._json(200, {"ok": True})
        elif parts.path == "/api/read":
            url = urllib.parse.parse_qs(parts.query).get("url", [""])[0]
            if not url.startswith(("http://", "https://")):
                return self._json(400, {"error": "expected ?url=http(s)://..."})
            try:
                read_url, title, sections = self.read(url)
            except Exception as e:  # a page that cannot be fetched is a message for the reader, not a crash
                return self._json(502, {"error": f"Could not read that page ({type(e).__name__})."})
            if not sections:
                return self._json(502, {"error": "That page gave no readable text."})
            self._json(200, {"url": read_url, "title": title, "sections": sections})
        elif parts.path == "/api/graph":
            url = urllib.parse.parse_qs(parts.query).get("url", [""])[0]
            self._json(200, graph.for_page(url) if url else graph.everything())
        else:
            self._json(404, {"error": "not found"})

    def _body(self) -> dict | None:
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_BODY:
            self._json(413, {"error": "body too large or empty"})
            return None
        return json.loads(self.rfile.read(length))

    def _link(self) -> None:
        try:
            data = self._body()
            if data is None:
                return
            to = data["to"]
            if isinstance(to, dict):
                to = graph.save_anchor(to["url"], to["quote"], to.get("title", ""), to.get("section", ""), kind="quote")
            edge = graph.save_edge(int(data["from"]), int(to), data.get("kind", "manual"), data.get("pointer", ""))
        except (KeyError, ValueError, TypeError):
            return self._json(400, {"error": "expected {from, to, kind}"})
        if edge is None:
            return self._json(400, {"error": "unknown passage, or a passage linked to itself"})
        self._json(200, {"edge": edge, "to": to})

    def do_POST(self) -> None:
        if self.path == "/api/link":
            return self._link()
        if self.path != "/api/find":
            return self._json(404, {"error": "not found"})
        try:
            data = self._body()
            if data is None:
                return
            h = data.get("highlight") or {}
            question = " ".join(str(data.get("question") or "").split())[:300]
            cited = [{"url": str(c.get("url") or ""), "text": str(c.get("text") or "")} for c in h.get("cited") or [] if isinstance(c, dict)][:12]
            highlight = finder.Highlight(
                str(h.get("text") or "").strip(),
                h.get("prefix", ""),
                h.get("suffix", ""),
                cited,
                question,
                "paper" if data.get("mode") == "paper" else "web",
                str(data.get("direction")) if data.get("direction") in ("in", "out") else "",
            )
            page = Page.build(data.get("url", ""), data.get("title", ""), data["sections"])
        except (KeyError, ValueError, TypeError, AttributeError):
            return self._json(400, {"error": "expected {url, title, sections, highlight:{text}}"})
        if not (highlight.text or highlight.question) or not page.text:
            return self._json(400, {"error": "nothing highlighted or asked, or an empty page"})

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()

        def line(obj: dict) -> None:
            self.wfile.write(json.dumps(obj).encode() + b"\n")
            self.wfile.flush()

        try:
            if highlight.text:  # a question typed with no highlight has no place on the page to save
                section = page.section_containing(highlight.text)
                line(
                    {
                        "anchor": graph.save_anchor(
                            page.url,
                            highlight.text,
                            page.title,
                            section.heading if section else "",
                            highlight.prefix,
                            highlight.suffix,
                        )
                    }
                )
            for card in self.find(page, highlight):
                line({"card": card.to_dict()})
            line({"done": True})
        except BrokenPipeError:
            pass
        except Exception as e:  # tell the panel instead of hanging
            line({"error": f"{type(e).__name__}: {e}"})

    def log_message(self, fmt: str, *args) -> None:
        print("aha:", fmt % args)


def main() -> None:
    parser = argparse.ArgumentParser(description="AHA local server")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    print(f"AHA server on http://{HOST}:{args.port}  (Ctrl+C to stop)")
    if not replay.mode():  # a recorded or replayed run must see every call, not stored answers
        cache.open()
    ThreadingHTTPServer((HOST, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
