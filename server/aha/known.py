"""Model knowledge first: ask Claude which sources it already knows, then check each one is real.

A model has read most of the papers, textbooks and encyclopedia articles a
reader is likely to need. Asking it to name them costs a fraction of a cent,
where a web search costs about a cent plus the tokens of every result it reads.
But a model also invents references (3 to 13% of model-written URLs never
existed, arXiv 2604.03173), so a name is never trusted as it stands:

  arxiv: 2105.04906           becomes https://arxiv.org/abs/2105.04906
  wikipedia: Covariance matrix becomes https://en.wikipedia.org/wiki/Covariance_matrix
  paper: <title>              is looked up in Semantic Scholar by title (free)
  url: https://...            is kept if it is an https address (web.fetch checks it is public)

AHA then fetches every page itself. A name that leads nowhere gives no text, so
it is dropped, and every quote is still checked word for word against the page
that was fetched. When too few named sources turn into pages, the caller
searches the web as before.
"""

from __future__ import annotations

import ipaddress
import os
import re
import urllib.parse

from . import llm, sources

MAX_NAMED = 4

SYSTEM = (
    "You know the literature. A reader is stuck on some words, or has a question. From memory, name up to "
    f"{MAX_NAMED} sources most likely to explain it accurately: the original paper, a standard textbook chapter "
    "or course notes, or an encyclopedia article. Best first. Only name sources you are confident exist. "
    "One per line, in exactly one of these forms:\n"
    "arxiv: <arXiv id, like 2105.04906>\n"
    "wikipedia: <exact English Wikipedia article title>\n"
    "paper: <exact title of a paper or book chapter>\n"
    "url: <a full https address you are sure of>\n"
    "If you know none, reply exactly NONE. No other text."
)

_LINE = re.compile(r"^\s*[-*\d.)\s]*(arxiv|wikipedia|paper|url)\s*:\s*(.+?)\s*$", re.IGNORECASE)
_ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5}(?:v\d+)?|[a-z\-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?)")


def parse(reply: str) -> list[tuple[str, str]]:
    """Lines like 'arxiv: 2105.04906' as (kind, value), in order, at most MAX_NAMED. Anything else is ignored."""
    out: list[tuple[str, str]] = []
    for line in reply.splitlines():
        match = _LINE.match(line)
        if match:
            out.append((match.group(1).lower(), match.group(2).strip().strip("<>\"'`")))
    return out[:MAX_NAMED]


def paper_by_title(title: str) -> tuple[str, str] | None:
    """The paper Semantic Scholar matches to this exact title, by its most readable address. None if no match."""
    key = os.environ.get("S2_API_KEY", "")
    url = "https://api.semanticscholar.org/graph/v1/paper/search/match?" + urllib.parse.urlencode(
        {"query": title[:300], "fields": "title,url,externalIds,openAccessPdf"}
    )
    found = sources._json(url, {"x-api-key": key} if key else None)  # noqa: SLF001 (the shared fetcher: replay and errors)
    papers = (found or {}).get("data") or []
    if not papers:
        return None
    paper = papers[0]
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
    return (address, paper.get("title") or title) if address else None


def _plausible(url: str) -> bool:
    """An https address with a named host. web.fetch makes the full public-address check before reading it."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if not url.startswith("https://") or "." not in host:
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return host != "localhost" and not host.endswith((".local", ".internal", ".localhost"))


def resolve(kind: str, value: str) -> tuple[str, str] | None:
    """Turn one named source into (url, title), or None when it cannot be made into a real address."""
    if kind == "arxiv":
        match = _ARXIV_ID.search(value)
        return (f"https://arxiv.org/abs/{match.group(1)}", "") if match else None
    if kind == "wikipedia":
        title = value.split("|")[0].strip()
        if not title or len(title) > 200:
            return None
        return f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}", f"Wikipedia: {title}"
    if kind == "paper":
        return paper_by_title(value)
    if kind == "url":
        url = value.split()[0]
        return (url, "") if _plausible(url) else None
    return None


def named_sources(prompt: str) -> list[tuple[str, str]]:
    """(url, title) of the sources the model names for this request, best first, each resolved to a real address.

    Never raises: knowing nothing, or failing, gives [] and the caller searches instead."""
    try:
        reply = llm.say(SYSTEM, prompt, max_tokens=300)
    except Exception:  # noqa: BLE001 (a failure here must only mean "search as before")
        return []
    if not reply or reply.strip().upper() == "NONE":
        return []
    out: list[tuple[str, str]] = []
    for kind, value in parse(reply):
        try:
            found = resolve(kind, value)
        except Exception:  # noqa: BLE001
            found = None
        if found and found[0] not in [u for u, _ in out]:
            out.append(found)
    return out
