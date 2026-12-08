"""The open web as the outside source: fetch any page and read it as sections.

Pages are fetched by this server, not by the model, so that every quote can be
checked word for word against the text AHA itself read.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; aha-hypertext/0.1; local reading tool)", "Accept": "text/html,text/plain"}
MAX_BYTES = 3_000_000
TIMEOUT = 8

_SKIP = {"script", "style", "noscript", "template", "nav", "footer", "aside", "form", "svg", "button", "select"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCKS = {"p", "li", "blockquote", "pre", "dd", "dt", "td", "th", "figcaption", "div", "section", "article", "br", "tr", "ul", "ol", "table"}
_VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "track"}


class _Reader(HTMLParser):
    """Collects visible text, starting a new section at every heading."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.sections: list[dict] = [{"heading": "", "id": "", "parts": []}]
        self._skip = 0
        self._buf: list[str] = []
        self._heading_id: str | None = None
        self._in_title = False

    def _flush(self) -> None:
        text = " ".join("".join(self._buf).split())
        self._buf = []
        if not text:
            return
        if self._heading_id is not None:
            self.sections.append({"heading": text, "id": self._heading_id, "parts": []})
        else:
            self.sections[-1]["parts"].append(text)

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in _HEADINGS:
            self._flush()
            self._heading_id = dict(attrs).get("id") or ""
        elif tag in _BLOCKS and self._heading_id is None:
            self._flush()

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in _HEADINGS:
            self._flush()
            self._heading_id = None
        elif tag in _BLOCKS and self._heading_id is None:
            self._flush()

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self._buf.append(data)


def read_html(html: str) -> tuple[str, list[dict]]:
    """(title, sections) of an HTML document. Sections are {heading, id, text}."""
    reader = _Reader()
    reader.feed(html)
    reader._flush()
    sections = [
        {"heading": s["heading"], "id": s["id"], "text": "\n\n".join(s["parts"])}
        for s in reader.sections
        if s["parts"]
    ]
    return " ".join(reader.title.split()), sections


def is_public_url(url: str) -> bool:
    """Only http(s) URLs on public hosts: this server must not be steered at the local network."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parts.hostname, None)
    except OSError:
        return False
    return all(ipaddress.ip_address(info[4][0]).is_global for info in infos)


def fetch(url: str) -> tuple[str, list[dict]]:
    """Fetch a page and read it. Returns ('', []) for anything unreadable."""
    if not is_public_url(url):
        return "", []
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=_HEADERS), timeout=TIMEOUT) as r:
            kind = r.headers.get_content_type()
            if kind not in ("text/html", "text/plain", "application/xhtml+xml"):
                return "", []
            raw = r.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return "", []  # too large to read whole, so not read at all
            text = raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace")
    except (OSError, ValueError):
        return "", []
    if kind == "text/plain":
        return "", [{"heading": "", "id": "", "text": text}]
    return read_html(text)


def site(url: str) -> str:
    host = urllib.parse.urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def with_fragment(url: str, section_id: str) -> str:
    base = url.split("#", 1)[0]
    return f"{base}#{urllib.parse.quote(section_id)}" if section_id else base
