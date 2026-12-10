"""Send Claude only the parts of an outside page that match the highlight.

An arXiv paper is about 20,000 tokens and a long Wikipedia article 13,000, and
usually one or two of their sections explain the words the reader is stuck on.
Reading them all with a model is most of what a Find costs. So each outside page
is cut into passages (its sections, split by paragraph when long), the passages
are scored against the highlight, its sentence and any typed question, on this
machine and for free (BM25, the ranking classic search engines use), and only
the best ones are sent, in reading order, up to a budget.

Quotes are still checked against the whole page AHA fetched, never against the
excerpt alone, so cutting can lose a good passage but can never let a wrong
quote through.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from .text import Page

BUDGET_CHARS = 12_000  # about 3,000 tokens per page
PASSAGE_CHARS = 2_500
_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the this to was were which with we our "
    "can not but so if into than then they their there these those what when where who why how also more such".split()
)


def words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1]


def passages(page: Page) -> list[str]:
    """The page's sections in reading order, long ones split at paragraph breaks into pieces of about PASSAGE_CHARS."""
    out: list[str] = []
    for section in page.sections:
        head = f"{section.heading}\n" if section.heading else ""
        piece = head
        for para in section.text.split("\n"):
            if len(piece) + len(para) > PASSAGE_CHARS and piece.strip() not in ("", section.heading):
                out.append(piece.strip())
                piece = head  # each piece keeps its heading, so the model knows where it is
            piece += para + "\n"
        if piece.strip() and piece.strip() != section.heading:
            out.append(piece.strip())
    return out


def scores(chunks: list[str], query: str, k1: float = 1.2, b: float = 0.75) -> list[float]:
    """BM25 score of each chunk for the query's words."""
    docs = [Counter(words(c)) for c in chunks]
    if not docs:
        return []
    avg = sum(sum(d.values()) for d in docs) / len(docs) or 1.0
    wanted = Counter(words(query))
    out = []
    for d in docs:
        length = sum(d.values())
        s = 0.0
        for term, weight in wanted.items():
            tf = d.get(term, 0)
            if not tf:
                continue
            df = sum(1 for other in docs if term in other)
            idf = math.log(1 + (len(docs) - df + 0.5) / (df + 0.5))
            s += weight * idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / avg))
        out.append(s)
    return out


def query_for(text: str, context: str = "", question: str = "", title: str = "") -> str:
    """What to match passages against. The highlighted words and the question count three times."""
    return " ".join([text] * 3 + [question] * 3 + [context, title])


def pick(page: Page, query: str, budget: int = BUDGET_CHARS) -> str:
    """The page's text if it fits the budget, else its best-matching passages in reading order, joined by a marker."""
    if len(page.text) <= budget:
        return page.text
    chunks = passages(page)
    score = scores(chunks, query)
    ranked = sorted(range(len(chunks)), key=lambda i: -score[i])  # a stable sort: ties keep reading order
    chosen: list[int] = []
    used = 0
    for i in ranked:
        if used + len(chunks[i]) > budget and chosen:
            continue
        chosen.append(i)
        used += len(chunks[i])
        if used >= budget:
            break
    return "\n\n[...]\n\n".join(chunks[i][:budget] for i in sorted(chosen))


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\\(\[])|\n+")


def slice_around(text: str, highlight: str, question: str = "", budget: int = BUDGET_CHARS) -> str:
    """The sentences of `text` that share a word with the highlight or question, each with one sentence either side,
    in reading order, up to the budget. Empty when nothing matches or the whole text already fits.

    The first card waits on this read, so it is kept small; the caller reads the whole page when it finds nothing."""
    if len(text) <= budget:
        return ""
    wanted = set(words(highlight)) | set(words(question))
    if not wanted:
        return ""
    sentences = [s for s in _SENTENCE.split(text) if s and s.strip()]
    held = [wanted & set(words(s)) for s in sentences]
    df = Counter(w for h in held for w in h)
    hits = [i for i, h in enumerate(held) if h]
    if not hits:
        return ""
    # rarest words first: a sentence holding the highlight's unusual word matters more than one holding a common one
    hits.sort(key=lambda i: -sum(1 / df[w] for w in held[i]))
    keep: list[int] = []
    used = 0
    for i in hits:
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(sentences) and j not in keep:
                if used + len(sentences[j]) > budget:
                    break
                keep.append(j)
                used += len(sentences[j]) + 1
        if used >= budget:
            break
    out: list[str] = []
    last = -2
    for j in sorted(keep):
        out.append(("" if j == last + 1 or not out else "[...] ") + sentences[j].strip())
        last = j
    return " ".join(out)
