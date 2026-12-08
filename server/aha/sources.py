"""Other places to look for pages, besides Claude's own web search.

Each function returns [(url, title)], best first, and returns [] on any
problem (no key, no network, rate limit): a search engine that fails must never
stop the others. AHA still fetches every page itself and checks every quote
word for word, whoever suggested the page.

  semantic_scholar  papers; free, works without a key (S2_API_KEY raises the limit)
  exa               the web, ranked by meaning rather than popularity; needs EXA_API_KEY
  brave             the web, Brave's own index; needs BRAVE_API_KEY

`google` is different, and deliberately kept apart. It asks Gemini with Google
Search for an answer (needs GEMINI_API_KEY and a Google billing account).
Google's terms allow showing that answer and its links to the reader, unchanged,
with Google's search chip, and forbid fetching the linked pages by program,
mixing the result with other content, storing it or tracking clicks on it. So
AHA shows it as one card of its own and does nothing else with it: its links
are never fetched, ranked, saved in the map or written to a log.
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

from . import replay

TIMEOUT = 6
GEMINI_MODEL = os.environ.get("AHA_GEMINI_MODEL", "gemini-3.8-flash")


def _json(url: str, headers: dict | None = None, body: dict | None = None, timeout: float = TIMEOUT):
    """GET (or POST when `body` is given) and parse JSON. None on any failure.

    With AHA_REPLAY set, answers come from (or go into) the recording; keys are never part of it."""
    try:
        return replay.through("engines", {"url": url, "body": body}, lambda: _json_live(url, headers, body, timeout))
    except replay.NotRecorded:
        return None


def _json_live(url: str, headers: dict | None, body: dict | None, timeout: float):
    data = json.dumps(body).encode() if body is not None else None
    head = {"Accept": "application/json", "User-Agent": "aha-hypertext/0.1 (local reading tool)"}
    if data is not None:
        head["Content-Type"] = "application/json"
    head.update(headers or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=head), timeout=timeout) as r:
            return json.loads(r.read(4_000_000).decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return None


def semantic_scholar(query: str, limit: int = 4) -> list[tuple[str, str]]:
    """Papers about `query`. Each is given by the most readable address it has: arXiv, then an open PDF, then its DOI."""
    key = os.environ.get("S2_API_KEY", "")
    url = "https://api.semanticscholar.org/graph/v1/paper/search?" + urllib.parse.urlencode(
        {"query": query[:300], "limit": limit, "fields": "title,url,externalIds,openAccessPdf"}
    )
    found = _json(url, {"x-api-key": key} if key else None)
    out: list[tuple[str, str]] = []
    for paper in (found or {}).get("data") or []:
        ids = paper.get("externalIds") or {}
        pdf = (paper.get("openAccessPdf") or {}).get("url") or ""
        if ids.get("ArXiv"):
            address = f"https://arxiv.org/abs/{ids['ArXiv']}"
        elif pdf:
            address = pdf
        elif ids.get("DOI"):
            address = f"https://doi.org/{ids['DOI']}"
        else:
            address = paper.get("url") or ""
        if address:
            out.append((address, paper.get("title") or ""))
    return out


def exa(query: str, limit: int = 5) -> list[tuple[str, str]]:
    key = os.environ.get("EXA_API_KEY", "")
    if not key:
        return []
    found = _json("https://api.exa.ai/search", {"x-api-key": key}, {"query": query[:1000], "type": "auto", "numResults": limit})
    return [(r["url"], r.get("title") or "") for r in (found or {}).get("results") or [] if r.get("url")]


def brave(query: str, limit: int = 5) -> list[tuple[str, str]]:
    key = os.environ.get("BRAVE_API_KEY", "")
    if not key:
        return []
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query[:400], "count": limit})
    found = _json(url, {"X-Subscription-Token": key})
    results = ((found or {}).get("web") or {}).get("results") or []
    return [(r["url"], r.get("title") or "") for r in results if r.get("url")]


def web(query: str, limit: int = 5) -> list[tuple[str, str]]:
    """The extra web search the reader has a key for, if any (Exa first, then Brave)."""
    return exa(query, limit) or brave(query, limit)


def google_enabled() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def google(prompt: str) -> dict | None:
    """Gemini's answer with Google Search, exactly as returned: {"text", "chip", "links": [{"uri","title"}]}.

    The caller shows it and does nothing else with it (see the top of this file).
    """
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        return None
    found = _json(
        f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(GEMINI_MODEL)}:generateContent",
        {"x-goog-api-key": key},
        {"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]},
        timeout=25,
    )
    if not found:
        return None
    try:
        candidate = found["candidates"][0]
        text = "".join(part.get("text", "") for part in candidate["content"]["parts"])
    except (KeyError, IndexError, TypeError):
        return None
    meta = candidate.get("groundingMetadata") or {}
    links = [
        {"uri": chunk["web"]["uri"], "title": chunk["web"].get("title") or ""}
        for chunk in meta.get("groundingChunks") or []
        if isinstance(chunk.get("web"), dict) and chunk["web"].get("uri")
    ]
    if not text.strip():
        return None
    return {"text": text, "chip": (meta.get("searchEntryPoint") or {}).get("renderedContent") or "", "links": links}
