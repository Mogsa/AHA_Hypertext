"""Given a page and a highlight, find the cards to show.

A card is a real quote plus one line saying why to look. Two groups:
  "page"      quotes from the page itself (what this text says)
  "elsewhere" quotes from any other page on the web (what backs it up)
and one fallback, "own": a short answer in AHA's own words, clearly labelled,
used only when no quote was found anywhere.

The reader may also type a question, with or without a highlight. The question
narrows everything (what is cited, what is searched for, what the check asks),
and one more card comes first: "answer", a quick reply in AHA's own words,
labelled as such. The quote cards that follow are how the reader checks it.
One question, one set of cards: there is no conversation.

Every quote is checked word for word against its source before it is returned.

Trust comes from four things, in this order:
  1. the quote is really on the page it names (checked here, in code);
  2. pages the author linked or cited next to the highlight are read first;
  3. every outside card says what kind of source it is, and better kinds come
     first (nothing is blocked: unknown sites are shown last);
  4. a second, small model checks that each quote explains the highlight;
     quotes that do not are dropped, quotes that only half do are marked.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Iterator

from . import llm, web
from .text import Page, contains_quote, normalise, sentence_around

MAX_CARDS = 3  # per group
MAX_OUTSIDE_PAGES = 4  # found by searching
MAX_CITED_PAGES = 3  # linked or cited by the author next to the highlight

_SYSTEM = (
    "You help a reader who is stuck on some words in a text, or has a question about it. You point at real passages; "
    "you never explain in your own words. For each place worth reading, write ONE line of at most "
    "15 words saying what to look for there, and cite the sentence or two that explain. "
    "Fewer places is better than padding. If nothing explains the words or answers the question, reply exactly NONE."
)


@dataclass
class Highlight:
    text: str
    prefix: str = ""
    suffix: str = ""
    # What the author linked or cited in the same paragraph: [{"url": ..., "text": ...}].
    # "text" is the link's words or the reference-list entry; "url" may be empty.
    cited: list[dict] = field(default_factory=list)
    question: str = ""  # typed by the reader; "text" may then be empty

    def describe(self) -> str:
        """The reader's request, for a prompt."""
        lines = []
        if self.text:
            lines += [f"The reader highlighted: {self.text!r}", f"It appears here (highlight in double brackets): {self.in_context!r}"]
        if self.question:
            lines.append(f"The reader's question: {self.question!r}")
        return "\n".join(lines)

    @property
    def in_context(self) -> str:
        return f"{self.prefix}[[{self.text}]]{self.suffix}".strip()


@dataclass
class Card:
    group: str  # "page" | "elsewhere" | "own" | "answer"
    quote: str  # exact words from the source ("" for group "own")
    pointer: str  # one line by the model
    source_title: str = ""
    section: str = ""
    section_text: str = ""  # for Stretch: the full section, already in hand
    url: str = ""
    source_kind: str = ""  # outside cards: "paper", "encyclopedia", "web page", ...
    cited: bool = False  # the author of the page being read linked or cited this source
    fit: str = "answers"  # the check's verdict: "answers" or "partial" ("no" is never shown)

    def to_dict(self) -> dict:
        return asdict(self)


def _question(h: Highlight, where: str) -> str:
    if h.question:
        goal = "help answer the reader's question" + (" about the highlighted words." if h.text else ".")
    else:
        goal = "explain what the highlighted words mean as used in that passage: a definition, how it works, or an example."
    return f"{h.describe()}\n\nFind up to {MAX_CARDS} places in {where} that {goal}"


def in_page(page: Page, h: Highlight) -> list[Card]:
    """Quotes from the page itself that explain the highlight."""
    question = _question(h, "the document")
    own_sentence = ""
    if h.text:
        question += " Do not cite the sentence that contains the highlight."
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
    return checked(h, cards)[:MAX_CARDS]


def checked(h: Highlight, cards: list[Card]) -> list[Card]:
    """Drop quotes the check says do not explain the highlight; put half-answers last."""
    fits = llm.judge(h.text, h.in_context if h.text else "", [c.quote for c in cards], h.question)
    for card, fit in zip(cards, fits):
        card.fit = fit
    kept = [c for c in cards if c.fit != "no"]
    return sorted(kept, key=lambda c: c.fit != "answers")


def _outside_pages(page: Page, h: Highlight) -> list[tuple[Page, bool]]:
    """(page, cited) for outside pages, best kind first. Pages the author cited are read first;
    then the open web is searched. We fetch every page ourselves so quotes can be checked."""
    here = page.url.split("#", 1)[0]
    cited_urls: list[str] = []
    for c in h.cited:
        url = (c.get("url") or "").split("#", 1)[0]
        if url and url != here and url not in cited_urls:
            cited_urls.append(url)
    cited_urls = cited_urls[:MAX_CITED_PAGES]
    works = [" ".join(c.get("text", "").split())[:300] for c in h.cited if c.get("text")][:6]

    prompt = (
        f"Text title: {page.title!r}\n{h.describe()}\n\n"
        + ("Find pages that answer the reader's question." if h.question else "Find pages that explain the highlighted words as used in this passage.")
    )
    if works:
        prompt += "\n\nThe author cites these next to the passage. Prefer them, or pages about them, when they explain the words:\n" + "\n".join(f"- {w}" for w in works)
    found = llm.search_web(
        "You find web pages that explain a term or answer a question for a reader. Search, then reply with the URLs of up to "
        f"{MAX_OUTSIDE_PAGES} pages most likely to explain it clearly, one per line, best first. Prefer the original "
        "paper, a textbook, course notes or an encyclopedia over blogs and summaries. No other text.",
        prompt,
    )
    searched = [(u, t) for u, t in found if u.split("#", 1)[0] not in (here, *cited_urls)][:MAX_OUTSIDE_PAGES]
    urls = [(u, "", True) for u in cited_urls] + [(u, t, False) for u, t in searched]
    with ThreadPoolExecutor(max_workers=max(1, len(urls))) as pool:
        fetched = list(pool.map(web.fetch_readable, [u for u, _, _ in urls]))
    pages: list[tuple[Page, bool]] = []
    for (_, found_title, was_cited), (url, title, sections) in zip(urls, fetched):
        if sections and url not in [p.url for p, _ in pages]:
            pages.append((Page.build(url, title or found_title or web.site(url), sections), was_cited))
    # cited by the author first, then by kind of source; the order found breaks ties
    return sorted(pages, key=lambda pc: (not pc[1], web.kind(pc[0].url)[1]))


def elsewhere(page: Page, h: Highlight) -> list[Card]:
    """Quotes from other pages on the web that explain the highlight."""
    outside = _outside_pages(page, h)
    if not outside:
        return []
    pointers = llm.cite(_SYSTEM, [(p.title, p.text) for p, _ in outside], _question(h, "these documents"))
    cards: list[tuple[int, Card]] = []
    seen: set[str] = set()
    for p in pointers:
        if not 0 <= p.doc_index < len(outside):
            continue
        src, was_cited = outside[p.doc_index]
        if not contains_quote(p.quote, src.text) or src.url in seen:
            continue  # not word for word in the page we fetched: never shown
        seen.add(src.url)
        section = src.section_containing(p.quote) or src.section_at(p.start)
        cards.append((
            p.doc_index,  # the documents are already in best-first order
            Card(
                "elsewhere", p.quote, p.note, f"{web.site(src.url)}: {src.title}",
                section.heading if section else "", section.text if section else "",
                web.with_fragment(src.url, section.id if section else ""),
                source_kind=web.kind(src.url)[0], cited=was_cited,
            ),
        ))
    ordered = [card for _, card in sorted(cards, key=lambda ic: ic[0])]
    return checked(h, ordered)[:MAX_CARDS]


def own_words(page: Page, h: Highlight) -> Card | None:
    """Last resort so a highlight never ends with nothing. Labelled as unsourced in the panel."""
    answer = llm.say(
        "Explain in two or three plain sentences what the highlighted words mean as used in the passage. "
        "No preamble.",
        f"Text title: {page.title!r}\n{h.describe()}",
    )
    return Card("own", "", answer) if answer else None


def quick_answer(page: Page, h: Highlight) -> Card | None:
    """A short reply to a typed question, in AHA's own words. Shown first and labelled; the quotes are the check."""
    context = f"Text title: {page.title!r}\n{h.describe()}"
    if not h.text:  # no highlight to anchor the question, so give the start of the page
        context += f"\n\nThe page begins:\n{page.text[:6000]}"
    answer = llm.say(
        "Answer the reader's question in at most three plain sentences, as it applies to the text they are reading. "
        "If you are not sure, say so in a few words. No preamble.",
        context,
    )
    return Card("answer", "", answer) if answer else None


def find(page: Page, h: Highlight) -> Iterator[Card]:
    """Yield cards as they are ready: the quick answer to a typed question, the page's own quotes, then outside ones."""
    with ThreadPoolExecutor(max_workers=3) as pool:
        quick = pool.submit(quick_answer, page, h) if h.question else None
        inside = pool.submit(in_page, page, h)
        outside = pool.submit(elsewhere, page, h)
        any_card = False
        errors: list[Exception] = []
        if quick:
            try:
                card = quick.result()
                if card:
                    any_card = True  # the reader already has own-words text, so no second fallback
                    yield card
            except Exception:
                pass  # the quotes can still come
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
