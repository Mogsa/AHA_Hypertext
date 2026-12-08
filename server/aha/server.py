"""The local server the extension talks to.

    uv run python -m aha.server            # http://127.0.0.1:8765

POST /api/find  {url, title, sections:[{heading,id,text}], highlight:{text,prefix,suffix}}
  -> one JSON object per line as each card is ready, then {"done": true}
GET  /api/health -> {"ok": true}
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import find as finder
from .text import Page

HOST, PORT = "127.0.0.1", 8765
MAX_BODY = 5_000_000


class Handler(BaseHTTPRequestHandler):
    find = staticmethod(finder.find)  # replaced in tests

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
        if self.path == "/api/health":
            self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/api/find":
            return self._json(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self._json(413, {"error": "page too large or empty"})
            data = json.loads(self.rfile.read(length))
            h = data["highlight"]
            highlight = finder.Highlight(h["text"].strip(), h.get("prefix", ""), h.get("suffix", ""))
            page = Page.build(data.get("url", ""), data.get("title", ""), data["sections"])
        except (KeyError, ValueError, TypeError, AttributeError):
            return self._json(400, {"error": "expected {url, title, sections, highlight:{text}}"})
        if not highlight.text or not page.text:
            return self._json(400, {"error": "empty highlight or page"})

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()

        def line(obj: dict) -> None:
            self.wfile.write(json.dumps(obj).encode() + b"\n")
            self.wfile.flush()

        try:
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
    ThreadingHTTPServer((HOST, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
