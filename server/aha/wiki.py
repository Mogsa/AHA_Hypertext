"""Wikipedia as the first outside source: search, then page text split into sections."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

API = "https://en.wikipedia.org/w/api.php"
_HEADERS = {"User-Agent": "aha-hypertext/0.1 (local reading tool)"}
_SKIP = {"references", "see also", "external links", "further reading", "notes", "bibliography", "citations", "sources", "footnotes"}
_HEADING = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$", re.M)


def _get(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": "2"})
    with urllib.request.urlopen(urllib.request.Request(url, headers=_HEADERS), timeout=10) as r:
        return json.load(r)


def search(query: str, limit: int = 3) -> list[str]:
    """Page titles for a query, best first."""
    data = _get({"action": "query", "list": "search", "srsearch": query, "srlimit": limit})
    return [hit["title"] for hit in data.get("query", {}).get("search", [])]


def split_sections(extract: str) -> list[dict]:
    """Split a plain-text extract with '== Heading ==' lines into sections."""
    sections: list[dict] = []
    heading, last = "", 0
    for m in list(_HEADING.finditer(extract)) + [None]:
        body = extract[last : m.start() if m else len(extract)].strip()
        if body and heading.lower() not in _SKIP:
            sections.append({"heading": heading, "id": heading.replace(" ", "_"), "text": body})
        if m:
            heading, last = m.group(2), m.end()
    return sections


def page_sections(title: str) -> list[dict]:
    """The sections of one Wikipedia page ([] if it has no text)."""
    data = _get({"action": "query", "prop": "extracts", "explaintext": "1", "exsectionformat": "wiki", "redirects": "1", "titles": title})
    pages = data.get("query", {}).get("pages", [])
    return split_sections(pages[0].get("extract", "")) if pages else []


def page_url(title: str, section_id: str = "") -> str:
    url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
    return f"{url}#{urllib.parse.quote(section_id)}" if section_id else url
