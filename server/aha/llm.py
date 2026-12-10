"""The only place that talks to Claude.

Four calls: `cite` (answers by pointing at exact quotes in documents you pass,
using the API's citations feature), `search_web` (the model searches the web and
we keep the pages it found), `say` (plain short text) and `judge` (a second,
small model checks whether each quote really explains the highlight).
"""

# pyright: reportAttributeAccessIssue=false, reportArgumentType=false
# Response blocks from the SDK are wide unions; this file reads them by duck typing
# (getattr and type checks), which pyright cannot follow. Types are checked everywhere else.

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

import anthropic
from anthropic.types import Message
from anthropic.types.beta import BetaMessage

from . import replay, usage

# Sonnet 5.5 at low effort: the choice recorded in the old project (D15, D22).
# Override with AHA_MODEL / AHA_EFFORT.
MODEL = os.environ.get("AHA_MODEL", "claude-sonnet-5-5")
EFFORT = os.environ.get("AHA_EFFORT", "low")
# The checker is a different, small model, so the finder does not mark its own work.
JUDGE_MODEL = os.environ.get("AHA_JUDGE_MODEL", "claude-haiku-5-5")  # set to "off" to skip the check
TITLE_CHARS = 200  # a page "title" can be a long figure caption (arXiv HTML); the API allows 500
# Picking quotes is close to extraction, so a small model does it first (a twentieth of Sonnet's input price);
# MODEL reads again only when it finds nothing. AHA_QUOTE_MODEL=claude-sonnet-5-5 restores Sonnet-only quoting.
QUOTE_MODEL = os.environ.get("AHA_QUOTE_MODEL", "claude-haiku-5-5")
SEARCH_MODEL = os.environ.get("AHA_SEARCH_MODEL", "claude-haiku-5-5")  # drives Claude's web search
PICK_MODEL = os.environ.get("AHA_PICK_MODEL", MODEL)  # chooses the best few quotes; "off" keeps the small model's order
# If the model declines a request, let the API retry on its default fallback.
_BETAS = ["server-side-fallback-2026-07-01"]

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # ANTHROPIC_API_KEY or `ant auth login`
    return _client


@dataclass
class Pointer:
    """One place the model pointed at: its one-line note and the exact quote."""

    note: str
    quote: str
    doc_index: int
    start: int  # character offset of the quote in that document


def _send(call: str, beta: bool = True, **request):
    """Every Claude call goes through here: the daily ceiling, record/replay, and one usage line."""
    usage.check_budget()
    kind = BetaMessage if beta else Message
    response = replay.through(
        "claude",
        {"beta": beta, **request},
        lambda: (client().beta.messages if beta else client().messages).create(**request),
        dump=lambda r: r.model_dump(mode="json"),
        load=kind.model_validate,
    )
    if replay.mode() != "replay":  # a replayed answer cost nothing
        usage.record(call, response)
    return response


def _create(system: str, content: list | str, max_tokens: int, call: str = "say"):
    return _send(
        call,
        model=MODEL,
        max_tokens=max_tokens,
        betas=_BETAS,
        fallbacks="default",
        output_config={"effort": EFFORT},
        system=system,
        messages=[{"role": "user", "content": content}],
    )


def cite(system: str, documents: list[tuple[str, str]], question: str) -> list[Pointer]:
    """Ask a question over (title, text) documents; return what the model cited.

    QUOTE_MODEL answers first; if it cites nothing, MODEL tries once. The documents are marked for prompt
    caching, so asking again about the same page within a few minutes reads it at a fraction of the price."""
    content: list = [
        {
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain", "data": text},
            "title": " ".join(title.split())[:TITLE_CHARS],  # the API refuses a title over 500 characters
            "citations": {"enabled": True},
        }
        for title, text in documents
    ]
    if content:
        content[-1]["cache_control"] = {"type": "ephemeral"}  # system + documents are the cached prefix; the question follows
    content.append({"type": "text", "text": question})
    if QUOTE_MODEL and QUOTE_MODEL != MODEL:
        response = _send(
            "cite",
            beta=False,
            model=QUOTE_MODEL,
            max_tokens=2000,
            output_config={"effort": EFFORT},
            system=system,
            messages=[{"role": "user", "content": content}],
        )
        found = [] if response.stop_reason == "refusal" else pointers_from_blocks(response.content)
        if found:
            return found
    response = _create(system, content, max_tokens=2000, call="cite")
    if response.stop_reason == "refusal":
        return []
    return pointers_from_blocks(response.content)


def _words(s: str) -> str:
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in s).split())


def pointers_from_blocks(blocks) -> list[Pointer]:
    """Turn response blocks into pointers: each cited text block is one place.

    The note is the cited block's own text, unless that text only repeats the quote (models often write the
    cited sentence itself there). Then the note is the uncited line the model wrote just before it."""
    out: list[Pointer] = []
    before = ""  # the last uncited text since the previous citation
    for block in blocks:
        if getattr(block, "type", None) != "text":
            continue
        citations = getattr(block, "citations", None) or []
        if not citations:
            before += block.text
            continue
        first = citations[0]
        quote = " ".join(c.cited_text.strip() for c in citations if c.document_index == first.document_index)
        note = block.text.strip()
        if _words(note) and _words(note) in _words(quote):
            note = before.strip().strip(":-–— ").strip()
        out.append(
            Pointer(
                note=note,
                quote=quote.strip(),
                doc_index=first.document_index,
                start=getattr(first, "start_char_index", 0) or 0,
            )
        )
        before = ""
    return out


def search_web(system: str, prompt: str, max_searches: int = 2) -> list[tuple[str, str]]:
    """Let the model search the web. Returns (url, title) of the pages found, best first:
    pages the model names in its reply come first, then the rest in search order."""
    messages: list = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": max_searches}]
    found: dict[str, str] = {}
    reply = ""
    small = bool(SEARCH_MODEL) and SEARCH_MODEL != MODEL
    for _ in range(4):  # a long search turn can pause; resume it a few times at most
        request = dict(max_tokens=2000, output_config={"effort": EFFORT}, system=system, messages=messages, tools=tools)
        if small:
            try:
                response = _send("search", beta=False, model=SEARCH_MODEL, **request)
            except anthropic.APIError as problem:  # the small model cannot search here: the large one does
                print(f"AHA: search with {SEARCH_MODEL} failed ({problem}); using {MODEL}.", file=sys.stderr)
                small = False
        if not small:
            response = _send("search", model=MODEL, betas=_BETAS, fallbacks="default", **request)
        for block in response.content:
            kind = getattr(block, "type", None)
            if kind == "web_search_tool_result" and isinstance(block.content, list):
                for result in block.content:
                    url = getattr(result, "url", None)
                    if url:
                        found.setdefault(url, getattr(result, "title", "") or "")
            elif kind == "text":
                reply += block.text
        if response.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": response.content})
    named = [u for u in found if u in reply]
    return [(u, found[u]) for u in named + [u for u in found if u not in named]]


def say(system: str, prompt: str, max_tokens: int = 400) -> str:
    """Plain short text, no documents."""
    response = _create(system, prompt, max_tokens=max_tokens)
    if response.stop_reason == "refusal":
        return ""
    return "".join(b.text for b in response.content if getattr(b, "type", None) == "text").strip()


def name_sources(system: str, prompt: str) -> str:
    """The sources the model already knows for a request, as short lines (see known.py). MODEL, because naming
    real papers and articles from memory is where a larger model is most reliable."""
    response = _create(system, prompt, max_tokens=300, call="name")
    if response.stop_reason == "refusal":
        return ""
    return "".join(b.text for b in response.content if getattr(b, "type", None) == "text").strip()


FITS = ("answers", "partial", "no")


def pick(highlight: str, passage: str, question: str, candidates: list[tuple[str, str, str]], keep: int = 3) -> list[tuple[int, str]]:
    """The second look: from (source, note, quote) candidates the small model pointed at, choose at most `keep`
    that best explain the highlight (or answer the question), best first, each with a fresh one-line note.

    Returns (candidate index, note). Any failure keeps the first `keep` candidates with their own notes."""
    fallback = [(i, note) for i, (_, note, _) in enumerate(candidates[:keep])]
    if len(candidates) <= 1 or PICK_MODEL == "off":
        return fallback
    listing = "\n".join(f"{i}. [{src}] {quote}" for i, (src, _, quote) in enumerate(candidates, start=1))
    try:
        response = _send(
            "pick",
            beta=False,
            model=PICK_MODEL,
            max_tokens=400,
            output_config={"effort": EFFORT},
            system=(
                f"A reader is stuck on some highlighted words, or has asked a question. Choose at most {keep} of the numbered "
                "quotes that would best explain the words as used in the passage (or answer the question), best first. "
                "Prefer a quote that explains over one that only mentions the words, and do not choose two that say the same. "
                "For each, write one line: the number, a colon, then at most 15 words telling the reader what they will "
                "learn there (do not repeat the quote). If none explains, reply NONE. No other text."
            ),
            messages=[
                {
                    "role": "user",
                    "content": (
                        (f"Highlighted words: {highlight!r}\nPassage: {passage!r}\n" if highlight else "")
                        + (f"Reader's question: {question!r}\n" if question else "")
                        + f"\nQuotes:\n{listing}"
                    ),
                }
            ],
        )
        reply = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
    except Exception as problem:
        print(f"AHA: the pick step did not run ({type(problem).__name__}: {problem}); keeping the first quotes.", file=sys.stderr)
        return fallback
    return parse_picks(reply, len(candidates), keep, fallback)


def parse_picks(reply: str, count: int, keep: int, fallback: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Read lines like '3: how the covariance term spreads embeddings'. NONE means none; an unreadable reply keeps `fallback`."""
    if reply.strip().upper().startswith("NONE"):
        return []
    picked: list[tuple[int, str]] = []
    for line in reply.splitlines():
        number, colon, note = line.partition(":")
        number = number.strip().lstrip("#").rstrip(".").strip()
        if not colon or not number.isdigit():
            continue
        i = int(number) - 1
        if 0 <= i < count and i not in [j for j, _ in picked]:
            picked.append((i, note.strip()))
    return picked[:keep] or fallback


def judge(highlight: str, passage: str, quotes: list[str], question: str = "") -> list[str]:
    """For each quote: does it explain the highlighted words (or answer the typed question)? "answers", "partial" or "no".

    Any failure (no reply, odd reply, API error) counts as "answers": the check
    may remove a card, so when the check itself breaks, nothing is removed.
    """
    kept = ["answers"] * len(quotes)
    if not quotes or JUDGE_MODEL == "off":
        return kept
    listing = "\n".join(f"{i}. {q}" for i, q in enumerate(quotes, start=1))
    try:
        response = _send(
            "judge",
            beta=False,
            model=JUDGE_MODEL,
            max_tokens=200,
            system=(
                "A reader is stuck on some highlighted words, or has asked a question. For each numbered quote, decide "
                "whether reading it would answer the reader's question if there is one, and otherwise whether it would "
                "tell the reader what the highlighted words mean as used in the passage.\n"
                "answers: it answers or explains.\npartial: it is on the subject but does not answer or explain.\n"
                "no: it is about something else, or only mentions the words.\n"
                "Reply with one line per quote, like '1: answers'. No other text."
            ),
            messages=[
                {
                    "role": "user",
                    "content": (
                        (f"Highlighted words: {highlight!r}\nPassage: {passage!r}\n" if highlight else "")
                        + (f"Reader's question: {question!r}\n" if question else "")
                        + f"\nQuotes:\n{listing}"
                    ),
                }
            ],
        )
        reply = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
    except Exception as problem:  # say so in the server's window, so a check that never runs is noticed
        print(f"AHA: the explains-check did not run ({type(problem).__name__}: {problem}); showing all quotes.", file=sys.stderr)
        return kept
    return parse_fits(reply, len(quotes))


def parse_fits(reply: str, count: int) -> list[str]:
    """Read lines like '2: partial'. A quote with no clear line keeps "answers"."""
    fits = ["answers"] * count
    for line in reply.splitlines():
        number, _, word = line.partition(":")
        number = number.strip().rstrip(".")
        word = word.strip().lower().strip(".*' \"")
        if number.isdigit() and 1 <= int(number) <= count and word in FITS:
            fits[int(number) - 1] = word
    return fits
