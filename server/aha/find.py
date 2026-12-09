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

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Iterator, Literal, get_args

from . import cache, excerpt, known, llm, sources, web
from .text import CheckedQuote, Page, checked_quote, contains_quote, normalise, sentence_around

MAX_CARDS = 3  # per group
MAX_OUTSIDE_PAGES = 5  # found by searching
MAX_CITED_PAGES = 3  # linked or cited by the author next to the highlight
ENOUGH_KNOWN = 2  # pages from the author's citations and the model's own knowledge that make a web search unnecessary

Group = Literal["page", "elsewhere", "own", "answer", "google"]
QUOTE_GROUPS: tuple[Group, ...] = ("page", "elsewhere")  # cards in the other groups are in AHA's or Google's own words
Mode = Literal["paper", "web"]


class RuleBroken(AssertionError):
    """A card that breaks one of AHA's rules was about to be shown. Always a bug in this server, never the reader's doing."""

_SYSTEM = (
    "You help a reader who is stuck on some words in a text, or has a question about it. You point at real passages; "
    "you never explain in your own words. For each place worth reading, write ONE line of at most "
    "15 words saying what to look for there (in your own words: do not repeat the quote), and cite the sentence or two that explain. "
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
    mode: Mode = "web"  # "paper": the reader is in a paper, so papers are looked for first; "web": the open web first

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
    group: Group
    quote: CheckedQuote | Literal[""]  # exact words from the source, checked; "" outside QUOTE_GROUPS
    pointer: str  # one line by the model
    source_title: str = ""
    section: str = ""
    section_text: str = ""  # for Stretch: the full section, already in hand
    url: str = ""
    extra: dict = field(default_factory=dict)  # group "google" only: {"chip": html, "links": [{"uri","title"}]}
    source_kind: str = ""  # outside cards: "paper", "encyclopedia", "web page", ...
    cited: bool = False  # the author of the page being read linked or cited this source
    fit: llm.Fit = "answers"  # the check's verdict: "answers" or "partial" ("no" is never shown)

    def __post_init__(self) -> None:
        if self.group not in get_args(Group):
            raise ValueError(f"no such card group: {self.group!r}")
        if self.group in QUOTE_GROUPS and not self.quote:
            raise ValueError(f"a {self.group!r} card needs a quote")
        if self.group not in QUOTE_GROUPS and self.quote:
            raise ValueError(f"a {self.group!r} card is in own words and cannot carry a quote")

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
        quote = checked_quote(p.quote, page.text)
        if quote is None:
            continue  # not word for word in the page: never shown
        if own_sentence and normalise(quote) in own_sentence:
            continue  # the reader is already looking at it
        section = page.section_containing(quote) or page.section_at(p.start)
        cards.append(
            Card("page", quote, p.note, _short(page.title), section.heading if section else "", section.text if section else "", page.url)
        )
    return checked(h, cards)[:MAX_CARDS]


def checked(h: Highlight, cards: list[Card]) -> list[Card]:
    """Drop quotes the check says do not explain the highlight; put half-answers last."""
    fits = llm.judge(h.text, h.in_context if h.text else "", [c.quote for c in cards], h.question)
    for card, fit in zip(cards, fits):
        card.fit = fit
    kept = [c for c in cards if c.fit != "no"]
    return sorted(kept, key=lambda c: c.fit != "answers")


_ARXIV_ID = re.compile(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})", re.IGNORECASE)


def _short(title: str, limit: int = 120) -> str:
    """A title fit for a card: some pages' titles are whole figure captions (arXiv HTML)."""
    title = " ".join(title.split())
    return title if len(title) <= limit else title[: limit - 1].rsplit(" ", 1)[0] + "…"


def _same_paper(url: str) -> str:
    """One name for every address of an arXiv paper (abs, pdf, html, any version), so the paper being read
    is never offered back to the reader as an outside source. Other URLs are returned unchanged."""
    match = _ARXIV_ID.search(url)
    return f"arxiv:{match.group(1)}" if match else url


def _outside_pages(page: Page, h: Highlight) -> list[tuple[Page, bool]]:
    """(page, cited) for outside pages, best first. See `_outside_pages_searched`."""
    return _outside_pages_searched(page, h)[0]


def _outside_pages_searched(page: Page, h: Highlight, force_search: bool = False) -> tuple[list[tuple[Page, bool]], bool]:
    """(pages, whether the web was searched). Each page is (page, cited), best first. We fetch every page ourselves
    so quotes can be checked.

    Who suggests pages, cheapest first: the author (links and references next to the highlight), the model's own
    knowledge of the literature (known.py: named sources turned into real addresses), and, in a paper, Semantic
    Scholar (free). Only when the author and the model's knowledge give fewer than ENOUGH_KNOWN readable pages (or
    `force_search`) does AHA pay for a web search: Claude's, plus Exa or Brave if the reader has a key.
    Order: the author's sources, then by kind of source. Accuracy before popularity: a paper, textbook or
    encyclopedia goes ahead of a blog whichever engine found it. Nothing is blocked; pages past the limit are
    simply not read this time."""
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
    subject = h.question or h.text
    ask = h.question or f"What does {h.text!r} mean? (in: {page.title})"

    def quietly(search, *args) -> list[tuple[str, str]]:
        try:
            return search(*args)
        except Exception:  # one engine failing must not lose the others
            return []

    def fresh(found: list[tuple[str, str]], taken: list[str]) -> list[tuple[str, str]]:
        out = []
        for u, t in found:
            bare = _same_paper(u.split("#", 1)[0])
            if bare not in (_same_paper(here), *map(_same_paper, cited_urls), *taken):
                taken.append(bare)
                out.append((u, t))
        return out

    def read(urls: list[tuple[str, str, bool]]) -> list[tuple[Page, bool]]:
        if not urls:
            return []
        with ThreadPoolExecutor(max_workers=max(1, len(urls))) as pool:
            fetched = list(pool.map(lambda u: cache.fetched_page(u, web.fetch_readable), [u for u, _, _ in urls]))
        out: list[tuple[Page, bool]] = []
        for (_, found_title, was_cited), (url, title, sections) in zip(urls, fetched):
            if sections and url not in [p.url for p, _ in out]:
                out.append((Page.build(url, title or found_title or web.site(url), sections), was_cited))
        return out

    # 1. free or nearly free: the author's sources, what the model already knows, and (in a paper) Semantic Scholar
    with ThreadPoolExecutor(max_workers=2) as pool:
        by_knowledge = pool.submit(quietly, known.named_sources, prompt)
        by_scholar = pool.submit(quietly, sources.semantic_scholar, subject) if h.mode == "paper" else None
        named = by_knowledge.result()
        papers = by_scholar.result() if by_scholar else []
    taken: list[str] = []
    named = fresh(named, taken)
    papers = fresh(papers, taken)[:2]  # Semantic Scholar matches on keywords, so only its top results
    known_pages = read([(u, "", True) for u in cited_urls] + [(u, t, False) for u, t in named])
    pages = known_pages + read([(u, t, False) for u, t in papers])

    # 2. paid: a web search, only when the cheap sources were not enough
    searched = force_search or len(known_pages) < ENOUGH_KNOWN
    if searched:
        with ThreadPoolExecutor(max_workers=2) as pool:
            by_claude = pool.submit(
                quietly, llm.search_web,
                "You find web pages that explain a term or answer a question for a reader. Always use the web_search tool first, even for terms you know. Then reply with the URLs of up to "
                f"{MAX_OUTSIDE_PAGES} pages most likely to explain it accurately, one per line, best first. Prefer the original "
                "paper, a textbook, course notes or an encyclopedia over blogs, summaries and popular pages. No other text.",
                prompt,
            )
            by_engine = pool.submit(quietly, sources.web, ask)
            others = by_engine.result() + by_claude.result()
        others = sorted(fresh(others, taken), key=lambda ut: web.kind(ut[0])[1])  # better kinds first; a stable sort
        room = max(0, MAX_OUTSIDE_PAGES - sum(1 for _, c in pages if not c))
        pages += read([(u, t, False) for u, t in others[:room]])
    found: list[tuple[Page, bool]] = []
    for p, c in pages:
        if p.url not in [q.url for q, _ in found]:
            found.append((p, c))
    kept = [pc for pc in found if pc[1]] + [pc for pc in found if not pc[1]][:MAX_OUTSIDE_PAGES]
    # cited by the author first, then by kind of source; the order found breaks ties
    return sorted(kept, key=lambda pc: (not pc[1], web.kind(pc[0].url)[1])), searched


def elsewhere(page: Page, h: Highlight) -> list[Card]:
    """Quotes from other pages on the web that explain the highlight.

    First from the cheap sources only; if they give no quote that explains, once more with a web search."""
    outside, searched = _outside_pages_searched(page, h)
    cards = _quotes_from(outside, h)
    if not cards and not searched:
        tried = {p.url for p, _ in outside}
        more, _ = _outside_pages_searched(page, h, force_search=True)
        cards = _quotes_from([pc for pc in more if pc[0].url not in tried], h)  # pages already read are not paid for twice
    return cards


def _quotes_from(outside: list[tuple[Page, bool]], h: Highlight) -> list[Card]:
    """Checked cards from these pages. Claude reads only each page's passages that match the highlight
    (excerpt.py); every quote is still checked against the whole page."""
    if not outside:
        return []
    query = excerpt.query_for(h.text, h.in_context if h.text else "", h.question)
    pointers = llm.cite(_SYSTEM, [(p.title, excerpt.pick(p, query)) for p, _ in outside], _question(h, "these documents"))
    cards: list[tuple[int, Card]] = []
    seen: set[str] = set()
    for p in pointers:
        if not 0 <= p.doc_index < len(outside):
            continue
        src, was_cited = outside[p.doc_index]
        quote = checked_quote(p.quote, src.text)
        if quote is None or src.url in seen:
            continue  # not word for word in the page we fetched: never shown
        seen.add(src.url)
        section = src.section_containing(quote) or src.section_at(p.start)
        cards.append((
            p.doc_index,  # the documents are already in best-first order
            Card(
                "elsewhere", quote, p.note, f"{web.site(src.url)}: {_short(src.title)}",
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


def google_answer(page: Page, h: Highlight) -> Card | None:
    """Gemini's answer with Google Search, passed through untouched. See sources.py for why it is kept apart."""
    prompt = h.question or f"What does {h.text!r} mean here?"
    if h.text:
        prompt += f"\n\nContext, from {page.title!r}: {h.in_context}"
    else:
        prompt += f"\n\n(Asked while reading {page.title!r}.)"
    found = sources.google(prompt)
    return Card("google", "", found["text"], extra={"chip": found["chip"], "links": found["links"]}) if found else None


def _still_true(page: Page, stored: list[dict]) -> list[dict]:
    """The stored cards without any quote the page no longer says (the page may have changed since they were stored).
    Empty when no quote card is left, so the caller finds afresh instead of showing an answer with nothing to check it."""
    kept = [d for d in stored if d["group"] != "page" or contains_quote(d["quote"], page.text)]
    return kept if any(d["group"] in QUOTE_GROUPS for d in kept) else []


def _shown(card: Card, page: Page) -> Card:
    """The last look before a card leaves. A card that breaks a rule here is a bug upstream, so it stops the Find
    (the panel shows the error) instead of reaching the reader as if it were checked."""
    if card.group == "page" and not contains_quote(card.quote, page.text):
        raise RuleBroken(f"a quote said to be from this page is not on the page: {card.quote[:80]!r}")
    if card.fit == "no":
        raise RuleBroken(f"a quote the explains-check rejected was about to be shown: {card.quote[:80]!r}")
    return card


def find(page: Page, h: Highlight) -> Iterator[Card]:
    """Yield cards as they are ready. The same highlight asked again on the same page comes from the local store
    (cache.py) and costs nothing. A stored quote the page no longer says is left out; if that leaves no quote at
    all, the highlight is found afresh. Google's card is never stored (its terms forbid it)."""
    k = cache.card_key(page.url, h.text, h.prefix, h.suffix, h.question, h.mode)
    stored = _still_true(page, cache.get("cards", k) or [])
    if stored:
        for d in stored:
            yield _shown(Card(**d), page)
        return
    made: list[Card] = []
    for card in _find(page, h):
        made.append(_shown(card, page))
        yield card
    keep = [c.to_dict() for c in made if c.group != "google"]
    if any(c["group"] in ("page", "elsewhere") for c in keep):  # only a Find that found quotes is worth keeping
        cache.put("cards", k, keep, cache.CARD_DAYS)


def _find(page: Page, h: Highlight) -> Iterator[Card]:
    """Yield cards as they are ready: the quick answer to a typed question, the page's own quotes, then outside ones."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        by_google = pool.submit(google_answer, page, h) if sources.google_enabled() else None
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
        if by_google:  # last, and on a card of its own: Google's result is not mixed with AHA's
            try:
                card = by_google.result()
                if card:
                    any_card = True
                    yield card
            except Exception:
                pass
        if len(errors) == 2:
            raise errors[0]
    if not any_card:
        card = own_words(page, h)
        if card:
            yield card
