"""Text helpers: normalising, exact-quote checking, and the Page model.

The one rule of AHA lives here: a quote is shown only if it is word for word
in its source (after harmless normalising of spaces, quotes and dashes).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import NewType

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


# Scripts written with no spaces between words (by the start of each character's Unicode name). Where a word
# ends cannot be told there without a dictionary, so a quote in one of them may begin and end at any character.
_UNSPACED_SCRIPTS = (
    "CJK",
    "HIRAGANA",
    "KATAKANA",
    "THAI",
    "LAO",
    "KHMER",
    "MYANMAR",
    "TIBETAN",
    "YI ",
    "TAI ",
    "NEW TAI LUE",
    "JAVANESE",
    "BALINESE",
    "TANGUT",
)


def _word_part(ch: str) -> str:
    """What kind of word this character is part of: "letters" (accent marks count), "digits", or "" for none,
    in a script that puts spaces between its words. Letters and digits make separate words, so the footnote
    number that a page glues to a word ("result1") does not make "result" a piece of something longer."""
    if unicodedata.name(ch, "").startswith(_UNSPACED_SCRIPTS):
        return ""
    if ch.isdecimal():
        return "digits"
    return "letters" if ch.isalnum() or unicodedata.category(ch).startswith("M") else ""


def _one_word(a: str, b: str) -> bool:
    """True if these two neighbouring characters belong to the same word."""
    return _word_part(a) != "" and _word_part(a) == _word_part(b)


def _cuts_a_word(text: str, start: int, end: int) -> bool:
    """True if text[start:end] begins or ends part-way through a word."""
    begins_inside = start > 0 and _one_word(text[start - 1], text[start])
    ends_inside = end < len(text) and _one_word(text[end - 1], text[end])
    return begins_inside or ends_inside


def contains_quote(quote: str, source: str) -> bool:
    """True if the quote is word for word inside the source: the same words, whole, in the same order.
    "he cat" is not in "the cat sat"; "the cat" is."""
    q, text = normalise(quote), normalise(source)
    at = text.find(q) if q else -1
    while at >= 0:
        if not _cuts_a_word(text, at, at + len(q)):
            return True
        at = text.find(q, at + 1)
    return False


# Words that passed the check against their source. To the type checker a plain string is not one, so a card
# cannot be given a quote that skipped `checked_quote`; tests/test_boundaries.py keeps this the only place one is made.
CheckedQuote = NewType("CheckedQuote", str)


def checked_quote(quote: str, source: str) -> CheckedQuote | None:
    """The quote, marked as checked, if it is word for word inside the source; otherwise None."""
    return CheckedQuote(quote) if contains_quote(quote, source) else None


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
        """The first section these characters are in. This only finds a place, so half a word will do
        (a reader may highlight one); whether a quote may be shown is `contains_quote`'s question."""
        needle = normalise(quote)
        for s in self.sections:
            if needle and needle in normalise(s.text):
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
