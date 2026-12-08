"""Given a page and a highlight, find the cards to show.

A card is a real quote plus one line saying why to look. Two groups:
  "page"      quotes from the page itself (what this text says)
  "elsewhere" quotes from outside sources (what backs it up)
and one fallback, "own": a short answer in AHA's own words, clearly labelled,
used only when no quote was found anywhere.

Every quote is checked word for word against its source before it is returned.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from typing import Iterator

from . import llm, wiki
from .text import Page, contains_quote, normalise, sentence_around

MAX_CARDS = 3  # per group
MAX_OUTSIDE_PAGES = 4

_SYSTEM = (
    "You help a reader who is stuck on some words in a text. You point at real passages; "
    "you never explain in your own words. For each place worth reading, write ONE line of at most "
    "15 words saying what the reader will find there, and cite the sentence or two that explain. "
    "Fewer places is better than padding. If nothing explains the words, reply exactly NONE."
)


@dataclass
class Highlight:
    text: str
    prefix: str = ""
    suffix: str = ""

    @property
    def in_context(self) -> str:
        return f"{self.prefix}[[{self.text}]]{self.suffix}".strip()


@dataclass
class Card:
    group: str  # "page" | "elsewhere" | "own"
    quote: str  # exact words from the source ("" for group "own")
    pointer: str  # one line by the model
    source_title: str = ""
    section: str = ""
    section_text: str = ""  # for Stretch: the full section, already in hand
    url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _question(h: Highlight, where: str) -> str:
    return (
        f"The reader highlighted: {h.text!r}\n"
        f"It appears here (highlight in double brackets): {h.in_context!r}\n\n"
        f"Find up to {MAX_CARDS} places in {where} that explain what the highlighted words mean "
        "as used in that passage: a definition, how it works, or an example."
    )


def in_page(page: Page, h: Highlight) -> list[Card]:
    """Quotes from the page itself that explain the highlight."""
    question = _question(h, "the document") + " Do not cite the sentence that contains the highlight."
    own_sentence = sentence_around(page.text, f"{h.prefix}{h.text}{h.suffix}") or sentence_around(page.text, h.text)
    cards: list[Card] = []
    for p in llm.cite(_SYSTEM, [(page.title or "This page", page.text)], question):
        if not contains_quote(p.quote, page.text):
            continue  # not word for word in the page: never shown
        if own_sentence and normalise(p.quote) in own_sentence:
            continue  # the reader is already looking at it
        section = page.section_containing(p.quote) or page.section_at(p.start)
        cards.append(
            Card("page", p.quote, p.note, page.title, section.heading if section else "", section.text if section else "", page.url)
        )
    return cards[:MAX_CARDS]


def _queries(page: Page, h: Highlight) -> list[str]:
    reply = llm.say(
        "You write encyclopedia search queries. Reply with one or two queries, one per line, "
        "2 to 5 words each, in textbook terms. No other text.",
        f"Text title: {page.title!r}\nHighlighted words: {h.text!r}\nPassage: {h.in_context!r}\n\n"
        "What should the reader look up to understand the highlighted words as used here?",
        max_tokens=100,
    )
    return [q.strip(" -*\"'") for q in reply.splitlines() if q.strip()][:2]


def elsewhere(page: Page, h: Highlight) -> list[Card]:
    """Quotes from outside sources (Wikipedia, for now) that explain the highlight."""
    titles: list[str] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for found in pool.map(wiki.search, _queries(page, h)):
            for t in found:
                if t not in titles:
                    titles.append(t)
        titles = titles[:MAX_OUTSIDE_PAGES]
        fetched = list(pool.map(wiki.page_sections, titles))
    outside = [Page.build(wiki.page_url(t), t, s) for t, s in zip(titles, fetched) if s]
    if not outside:
        return []
    pointers = llm.cite(_SYSTEM, [(p.title, p.text) for p in outside], _question(h, "these documents"))
    cards: list[Card] = []
    seen: set[str] = set()
    for p in pointers:
        if not 0 <= p.doc_index < len(outside):
            continue
        src = outside[p.doc_index]
        if not contains_quote(p.quote, src.text) or src.title in seen:
            continue
        seen.add(src.title)
        section = src.section_containing(p.quote) or src.section_at(p.start)
        cards.append(
            Card(
                "elsewhere", p.quote, p.note, f"Wikipedia: {src.title}",
                section.heading if section else "", section.text if section else "",
                wiki.page_url(src.title, section.id if section else ""),
            )
        )
    return cards[:MAX_CARDS]


def own_words(page: Page, h: Highlight) -> Card | None:
    """Last resort so a highlight never ends with nothing. Labelled as unsourced in the panel."""
    answer = llm.say(
        "Explain in two or three plain sentences what the highlighted words mean as used in the passage. "
        "No preamble.",
        f"Text title: {page.title!r}\nHighlighted words: {h.text!r}\nPassage: {h.in_context!r}",
    )
    return Card("own", "", answer) if answer else None


def find(page: Page, h: Highlight) -> Iterator[Card]:
    """Yield cards as they are ready: the page's own first, then outside ones."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        inside = pool.submit(in_page, page, h)
        outside = pool.submit(elsewhere, page, h)
        any_card = False
        errors: list[Exception] = []
        for job in (inside, outside):
            try:
                for card in job.result():
                    any_card = True
                    yield card
            except Exception as e:  # one group failing must not hide the other
                errors.append(e)
        if len(errors) == 2:
            raise errors[0]
    if not any_card:
        card = own_words(page, h)
        if card:
            yield card
