"""Compare two versions of AHA's Find on the same highlights: cost, time to the first card, and the cards.

Fair by construction: both versions get the same page text (fetched once and saved),
the same highlights, cold (no stored answers), one Find at a time, and their Claude
calls are counted the same way, by a small proxy that sits between the server and
the Claude API and reads the token counts from every response. So it measures any
branch, whatever cost log that branch keeps itself.

    # terminal 1: the version to measure, with its Claude calls going through the proxy
    cd server
    AHA_CACHE=off ANTHROPIC_BASE_URL=http://127.0.0.1:8799 uv run --env-file .env python -m aha.server

    # terminal 2: the bench (it runs the proxy on 8799 itself)
    cd server
    uv run --env-file .env python ../browser_test/bench.py ../browser_test/bench/lejepa.json --label mine

Then stop the server, check out the other branch, start it the same way and run
the bench again with --label theirs. Each run writes runs/bench-<label>.json, in
the shape judge.py reads, so the cards can be scored the same way:

    uv run --env-file .env python ../browser_test/judge.py runs/bench-mine.json

and `bench.py --compare runs/bench-mine.json runs/bench-theirs.json` prints both side by side.

A highlights file is {"highlights": [{"url", "phrase", "question"?, "mode"?}]}. The phrase
must appear in the page; the bench takes 60 characters either side as context.
This spends real money: about the cost of one Find per highlight per version.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "server"))

from aha import usage, web  # noqa: E402
from aha.text import Page  # noqa: E402

UPSTREAM = os.environ.get("BENCH_UPSTREAM", "https://api.anthropic.com")  # changed only to test the bench itself
CALLS: list[dict] = []  # one entry per Claude response the proxy saw
_lock = threading.Lock()


# ---- the counting proxy ------------------------------------------------------


def _count(model: str, use: dict, searches: int) -> None:
    line = {
        "time": time.time(),
        "model": model,
        "input_tokens": int(use.get("input_tokens") or 0),
        "output_tokens": int(use.get("output_tokens") or 0),
        "cache_read": int(use.get("cache_read_input_tokens") or 0),
        "cache_write": int(use.get("cache_creation_input_tokens") or 0),
        "searches": searches,
    }
    line["usd"] = usage.cost(model, line["input_tokens"], line["output_tokens"], line["cache_read"], line["cache_write"], searches)
    with _lock:
        CALLS.append(line)


def _read_usage(body: bytes, streamed: bool) -> None:
    """Find the model, token counts and web searches in a JSON response or an event stream."""
    try:
        if not streamed:
            msg = json.loads(body)
            use = msg.get("usage") or {}
            _count(msg.get("model", ""), use, int((use.get("server_tool_use") or {}).get("web_search_requests") or 0))
            return
        model, use = "", {}
        for raw in body.decode("utf-8", "replace").splitlines():
            if not raw.startswith("data:"):
                continue
            event = json.loads(raw[5:].strip() or "{}")
            if event.get("type") == "message_start":
                model = event["message"].get("model", "")
                use.update(event["message"].get("usage") or {})
            elif event.get("type") == "message_delta":
                use.update({k: v for k, v in (event.get("usage") or {}).items() if v is not None})
        _count(model, use, int((use.get("server_tool_use") or {}).get("web_search_requests") or 0))
    except (ValueError, KeyError, TypeError):
        pass


class Proxy(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        headers = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "accept-encoding", "connection")}
        up = urllib.parse.urlsplit(UPSTREAM)
        kind = http.client.HTTPSConnection if up.scheme == "https" else http.client.HTTPConnection
        conn = kind(up.netloc, timeout=600)
        conn.request("POST", self.path, body=body, headers=headers)
        r = conn.getresponse()
        self.send_response(r.status)
        streamed = "event-stream" in (r.getheader("Content-Type") or "")
        for k, v in r.getheaders():
            if k.lower() not in ("transfer-encoding", "connection", "content-length", "content-encoding"):
                self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        seen = b""
        while chunk := r.read1(65536) if hasattr(r, "read1") else r.read(65536):
            seen += chunk
            self.wfile.write(chunk)
            self.wfile.flush()
        conn.close()
        if r.status == 200 and "/messages" in self.path and "count_tokens" not in self.path:
            _read_usage(seen, streamed)

    def log_message(self, fmt, *args):  # quiet
        pass


def start_proxy(port: int) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Proxy)
    threading.Thread(target=server.serve_forever, daemon=True).start()


# ---- one Find through the server's own API ------------------------------------


def page_for(url: str, store: Path) -> dict:
    """The page as both versions will see it: fetched once, then read from runs/bench-pages."""
    path = store / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".json")
    if path.exists():
        return json.loads(path.read_text())
    read_url, title, sections = web.fetch_readable(url)
    if not sections:
        raise SystemExit(f"Could not read {url}")
    data = {"url": read_url, "title": title, "sections": sections}
    store.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return data


def one_find(server: str, page: dict, item: dict) -> dict:
    text = Page.build(page["url"], page["title"], page["sections"]).text
    phrase = item["phrase"]
    at = text.find(phrase)
    if at < 0:
        return {"error": f"phrase not on the page: {phrase!r}"}
    highlight = {"text": phrase, "prefix": text[max(0, at - 60) : at], "suffix": text[at + len(phrase) : at + len(phrase) + 60], "cited": []}
    mode = item.get("mode") or ("paper" if "arxiv.org" in page["url"] else "web")
    body = json.dumps({**page, "highlight": highlight, "question": item.get("question", ""), "mode": mode}).encode()
    request = urllib.request.Request(f"{server}/api/find", data=body, headers={"Content-Type": "application/json"})
    start = time.time()
    with _lock:
        before = len(CALLS)
    first = None
    cards: list[dict] = []
    error = ""
    with urllib.request.urlopen(request, timeout=600) as r:
        for raw in r:
            line = json.loads(raw)
            if "card" in line:
                first = first if first is not None else time.time() - start
                cards.append({"source": line["card"].get("source_title", ""), **line["card"]})  # judge.py reads "source"
            if "error" in line:
                error = str(line["error"])
    total = time.time() - start
    time.sleep(0.5)  # let the proxy finish counting the last response
    with _lock:
        calls = CALLS[before:]
    return {
        "page": page["url"],
        "highlight": phrase,
        "question": item.get("question", ""),
        "mode": mode,
        "first_card_s": round(first, 2) if first is not None else None,
        "total_s": round(total, 2),
        "usd": round(sum(c["usd"] for c in calls), 5),
        "claude_calls": calls,
        "cards": cards,
        "quote_cards": sum(1 for c in cards if c.get("quote")),
        "error": error,
    }


def summary(report: dict) -> dict:
    finds = [f for f in report["finds"] if "usd" in f]
    n = len(finds) or 1
    firsts = sorted(f["first_card_s"] for f in finds if f["first_card_s"] is not None)
    return {
        "finds": len(finds),
        "usd_per_find": round(sum(f["usd"] for f in finds) / n, 4),
        "median_first_card_s": firsts[len(firsts) // 2] if firsts else None,
        "quote_cards_per_find": round(sum(f["quote_cards"] for f in finds) / n, 2),
        "finds_with_no_quote": sum(1 for f in finds if not f["quote_cards"]),
    }


def compare(paths: list[Path]) -> None:
    rows = [(p.stem, json.loads(p.read_text())) for p in paths]
    print("version".ljust(24), "finds", "$/find", "1st card s", "quotes/find", "no quote")
    for name, report in rows:
        s = summary(report)
        print(
            name.ljust(24),
            str(s["finds"]).rjust(5),
            f"{s['usd_per_find']:.4f}".rjust(6),
            str(s["median_first_card_s"]).rjust(10),
            str(s["quote_cards_per_find"]).rjust(11),
            str(s["finds_with_no_quote"]).rjust(8),
        )
    print()
    for i, find in enumerate(rows[0][1]["finds"]):
        cells = [
            f"{r['finds'][i].get('usd', 0):.4f}$ {r['finds'][i].get('first_card_s')}s {r['finds'][i].get('quote_cards')}q"
            for _, r in rows
            if i < len(r["finds"])
        ]
        print(f"{find['highlight'][:30]:30}", " | ".join(cells))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("highlights", type=Path, nargs="?")
    ap.add_argument("--label", default="run")
    ap.add_argument("--server", default="http://127.0.0.1:8765")
    ap.add_argument("--proxy-port", type=int, default=8799)
    ap.add_argument("--out", type=Path, default=Path("runs"))
    ap.add_argument("--compare", type=Path, nargs="+")
    args = ap.parse_args()
    if args.compare:
        return compare(args.compare)
    if not args.highlights:
        ap.error("give a highlights file, or --compare")
    start_proxy(args.proxy_port)
    items = json.loads(args.highlights.read_text())["highlights"]
    report: dict = {"label": args.label, "highlights": str(args.highlights), "finds": []}
    for item in items:
        page = page_for(item["url"], args.out / "bench-pages")
        result = one_find(args.server, page, item)
        report["finds"].append(result)
        print(
            f"{item['phrase'][:40]:40} ${result.get('usd', 0):.4f}  first card {result.get('first_card_s')} s  {result.get('quote_cards', 0)} quotes {result.get('error', '')}"
        )
    report["summary"] = summary(report)
    out = args.out / f"bench-{args.label}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps(report["summary"]), "->", out)
    if not any(f.get("claude_calls") for f in report["finds"]):
        print("No Claude call went through the proxy: start the server with ANTHROPIC_BASE_URL=http://127.0.0.1:" + str(args.proxy_port))


if __name__ == "__main__":
    main()
