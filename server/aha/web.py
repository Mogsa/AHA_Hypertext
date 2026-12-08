"""The open web as the outside source: fetch any page and read it as sections.

Pages are fetched by this server, not by the model, so that every quote can be
checked word for word against the text AHA itself read.
"""

from __future__ import annotations

import io
import ipaddress
import json
import re
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from . import replay

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; aha-hypertext/0.1; local reading tool)", "Accept": "text/html,text/plain,application/pdf"}
MAX_BYTES = 3_000_000
MAX_PDF_BYTES = 25_000_000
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
        self.paper_title = ""  # <meta name="citation_title">: on arXiv the <title> can be a figure caption
        self.sections: list[dict] = [{"heading": "", "id": "", "parts": []}]
        self._skip = 0
        self._buf: list[str] = []
        self._heading_id: str | None = None
        self._in_title = False
        # A formula is read as one token, $TeX$, the same way the extension reads it
        # (content.js mathTeX), so a quote with maths in it matches on both sides.
        self._math: dict | None = None  # {"tex": str, "annotation": bool, "glyphs": [str]} while inside <math>
        self._mw_tex = ""  # Wikipedia keeps the TeX in a data-mw attribute on or around <math>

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
        if self._math is not None:
            if tag == "annotation" and dict(attrs).get("encoding") == "application/x-tex":
                self._math["annotation"] = True
            return
        if not self._skip:
            found = dict(attrs)
            if tag == "meta" and found.get("name") == "citation_title" and found.get("content"):
                self.paper_title = found["content"]
            if "data-mw" in found:
                self._mw_tex = _mw_tex(found["data-mw"] or "") or self._mw_tex
            if tag == "math":
                self._math = {"tex": found.get("alttext") or "", "annotation": False, "glyphs": [], "from_annotation": []}
                return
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
        if self._math is not None:
            if tag == "annotation":
                self._math["annotation"] = False
            elif tag == "math":
                m, self._math = self._math, None
                tex = m["tex"] or "".join(m["from_annotation"]) or self._mw_tex or "".join(m["glyphs"])
                self._mw_tex = ""
                tex = " ".join(tex.split())
                if tex:
                    self._buf.append(f"${tex}$")
            return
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
        if self._math is not None:
            self._math["from_annotation" if self._math["annotation"] else "glyphs"].append(data)
            return
        if self._in_title:
            self.title += data
        elif not self._skip:
            self._buf.append(data)


def _mw_tex(data_mw: str) -> str:
    """The TeX inside a Wikipedia data-mw attribute ('' if it is about something else)."""
    try:
        body = json.loads(data_mw).get("body") or {}
        return str(body.get("extsrc") or "")
    except (ValueError, AttributeError):
        return ""


def read_html(html: str) -> tuple[str, list[dict]]:
    """(title, sections) of an HTML document. Sections are {heading, id, text}."""
    reader = _Reader()
    reader.feed(html)
    reader._flush()
    sections = [{"heading": s["heading"], "id": s["id"], "text": "\n\n".join(s["parts"])} for s in reader.sections if s["parts"]]
    return " ".join((reader.paper_title or reader.title).split()), sections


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


def read_pdf(raw: bytes) -> tuple[str, list[dict]]:
    """(title, sections) of a PDF: one section per page, so a quote can be found again by page."""
    from pypdf import PdfReader  # imported here so the rest of AHA runs without it

    try:
        reader = PdfReader(io.BytesIO(raw))
        title = " ".join(str((reader.metadata or {}).get("/Title") or "").split())
        sections = []
        for number, page in enumerate(reader.pages, start=1):
            text = " ".join((page.extract_text() or "").split())
            if text:
                sections.append({"heading": f"Page {number}", "id": f"page={number}", "text": text})
    except Exception:  # a broken or locked PDF is simply unreadable
        return "", []
    return title, sections


_ARXIV = re.compile(r"^https?://(?:www\.|export\.)?arxiv\.org/(?:pdf|abs)/([^?#]+?)(?:\.pdf)?(?:[?#].*)?$")


def arxiv_html(url: str) -> list[str]:
    """Where an arXiv paper may also exist as a web page (easier to read and to land on than its PDF)."""
    match = _ARXIV.match(url)
    if not match:
        return []
    paper = match.group(1)
    return [f"https://arxiv.org/html/{paper}", f"https://ar5iv.labs.arxiv.org/html/{paper}"]


def fetch(url: str) -> tuple[str, list[dict]]:
    """Fetch a page or a PDF and read it. Returns ('', []) for anything unreadable.

    With AHA_REPLAY set, pages come from (or go into) the recording; see replay.py."""
    try:
        title, sections = replay.through("web", url, lambda: _fetch_live(url))
    except replay.NotRecorded:
        return "", []  # a page the recording never read is unreadable, as offline
    return title, sections


def _fetch_live(url: str) -> tuple[str, list[dict]]:
    if not is_public_url(url):
        return "", []
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=_HEADERS), timeout=TIMEOUT) as r:
            if r.url != url and not is_public_url(r.url):  # a redirect must not lead inside either
                return "", []
            kind = r.headers.get_content_type()
            if kind not in ("text/html", "text/plain", "application/xhtml+xml", "application/pdf"):
                return "", []
            limit = MAX_PDF_BYTES if kind == "application/pdf" else MAX_BYTES
            raw = r.read(limit + 1)
            if len(raw) > limit:
                return "", []  # too large to read whole, so not read at all
            if kind == "application/pdf":
                return read_pdf(raw)
            text = raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace")
    except (OSError, ValueError):
        return "", []
    if kind == "text/plain":
        return "", [{"heading": "", "id": "", "text": text}]
    return read_html(text)


def fetch_readable(url: str) -> tuple[str, str, list[dict]]:
    """(url actually read, title, sections). An arXiv PDF is read as its web page when one exists."""
    for candidate in arxiv_html(url):
        title, sections = fetch(candidate)
        # ar5iv answers a paper it could not convert with a short stub or a redirect to the abstract
        if sum(len(s["text"]) for s in sections) > 2000:
            return candidate, title, sections
    title, sections = fetch(url)
    return url, title, sections


def site(url: str) -> str:
    host = urllib.parse.urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def with_fragment(url: str, section_id: str) -> str:
    base = url.split("#", 1)[0]
    return f"{base}#{urllib.parse.quote(section_id)}" if section_id else base


# ---- what kind of source a page is ---------------------------------------
# Used to label a card and to order cards. Nothing is ever blocked: a page of
# an unknown kind is shown last, with its site named.
_KINDS = [
    (
        "paper",
        1,
        (
            "arxiv.org",
            "doi.org",
            "openreview.net",
            "aclanthology.org",
            "mlr.press",
            "neurips.cc",
            "jmlr.org",
            "acm.org",
            "ieee.org",
            "springer.com",
            "nature.com",
            "science.org",
            "sciencedirect.com",
            "wiley.com",
            "semanticscholar.org",
            "ncbi.nlm.nih.gov",
            "biorxiv.org",
            "ssrn.com",
            "jstor.org",
        ),
    ),
    ("encyclopedia", 1, ("wikipedia.org", "britannica.com", "plato.stanford.edu", "scholarpedia.org", "encyclopediaofmath.org")),
    ("documentation", 1, ("readthedocs.io", "developer.mozilla.org", "docs.python.org", "pytorch.org", "numpy.org", "scipy.org")),
    ("question and answer site", 2, ("stackexchange.com", "stackoverflow.com", "mathoverflow.net")),
]


def kind(url: str) -> tuple[str, int]:
    """(label, rank) for a page's address. Lower rank is shown earlier."""
    host = site(url)
    for label, rank, hosts in _KINDS:
        if any(host == h or host.endswith("." + h) for h in hosts):
            return label, rank
    if host.endswith(".edu") or ".edu." in host or ".ac." in host or host.endswith(".ac"):
        return "university page", 1
    if host.endswith(".gov") or ".gov." in host:
        return "government page", 1
    if host.startswith("docs."):
        return "documentation", 1
    return "web page", 3
