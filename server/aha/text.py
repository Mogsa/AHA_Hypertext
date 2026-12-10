"""Text helpers: normalising, exact-quote checking, and the Page model.

The one rule of AHA lives here: a quote is shown only if it is word for word
in its source (after harmless normalising of spaces, quotes and dashes).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

_TRANSLATE = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "−": "-",
        "­": "",
        " ": " ",
    }
)


def normalise(s: str) -> str:
    """Make two renderings of the same words compare equal. Never changes the words."""
    s = unicodedata.normalize("NFKC", s).translate(_TRANSLATE)
    return re.sub(r"\s+", " ", s).strip()


def contains_quote(quote: str, source: str) -> bool:
    """True if the quote is word for word inside the source."""
    q = normalise(quote)
    return bool(q) and q in normalise(source)


_FORMULA = re.compile(r"\$[^$\n]{1,800}?\$")
_TEX_SIGN = re.compile(r"[\\{}^_]")


def whole_formulas(quote: str, source: str) -> str:
    """The quote without a formula cut in half at either end.

    Pages read with maths carry each formula as one $TeX$ token. A model can start or
    end a quote in the middle of one ("}$ Here the covariance..."), which reads badly and
    cannot be found again on the page. Trimming only ever shortens the quote, so the
    result is still word for word in the source. Returns the quote unchanged when there
    is nothing to trim, or when trimming would leave almost nothing."""
    q, src = normalise(quote), normalise(source)
    i = src.find(q)
    if i < 0 or "$" not in q:
        return quote
    j = i + len(q)
    start, end = i, j
    for m in _FORMULA.finditer(src):
        if not _TEX_SIGN.search(m.group()):
            continue  # "$5 and $10": money, not maths
        if m.start() < start < m.end():
            start = m.end()
        if m.start() < end < m.end():
            end = m.start()
    if (start, end) == (i, j):
        return quote
    trimmed = src[start:end].strip()
    return trimmed if len(trimmed) >= 20 else quote


@dataclass
class Section:
    heading: str
    id: str
    text: str
    start: int = 0  # offset of this section's text inside Page.text
    end: int = 0


@dataclass
class Page:
    """Any text: a web page, a paper, a chat. Sections in reading order."""

    url: str
    title: str
    sections: list[Section] = field(default_factory=list)
    text: str = ""

    @classmethod
    def build(cls, url: str, title: str, sections: list[dict]) -> Page:
        out: list[Section] = []
        parts: list[str] = []
        pos = 0
        for raw in sections:
            body = (raw.get("text") or "").strip()
            if not body:
                continue
            heading = (raw.get("heading") or "").strip()
            head = f"{heading}\n" if heading else ""
            start = pos + len(head)
            chunk = head + body
            out.append(Section(heading, raw.get("id") or "", body, start, start + len(body)))
            parts.append(chunk)
            pos += len(chunk) + 2  # the "\n\n" joiner
        return cls(url=url, title=title, sections=out, text="\n\n".join(parts))

    def section_at(self, offset: int) -> Section | None:
        """The section holding a character offset of Page.text."""
        best = None
        for s in self.sections:
            if s.start - len(s.heading) - 1 <= offset:
                best = s
            else:
                break
        return best

    def section_containing(self, quote: str) -> Section | None:
        for s in self.sections:
            if contains_quote(quote, s.text):
                return s
        return None


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def sentence_around(text: str, needle: str) -> str:
    """The sentence of `text` that holds `needle` ('' if not found)."""
    n_text, n_needle = normalise(text), normalise(needle)
    i = n_text.find(n_needle)
    if i < 0 or not n_needle:
        return ""
    pos = 0
    for sent in _SENTENCE_END.split(n_text):
        if pos <= i < pos + len(sent) + 1:
            return sent
        pos += len(sent) + 1
    return ""
