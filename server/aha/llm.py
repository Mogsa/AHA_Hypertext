"""The only place that talks to Claude.

Three calls: `cite` (answers by pointing at exact quotes in documents you pass,
using the API's citations feature), `search_web` (the model searches the web and
we keep the pages it found) and `say` (plain short text).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import anthropic

# Sonnet 5.5 at low effort: the choice recorded in the old project (D15, D22).
# Override with AHA_MODEL / AHA_EFFORT.
MODEL = os.environ.get("AHA_MODEL", "claude-sonnet-5-5")
EFFORT = os.environ.get("AHA_EFFORT", "low")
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


def _create(system: str, content: list | str, max_tokens: int):
    return client().beta.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        betas=_BETAS,
        fallbacks="default",
        output_config={"effort": EFFORT},
        system=system,
        messages=[{"role": "user", "content": content}],
    )


def cite(system: str, documents: list[tuple[str, str]], question: str) -> list[Pointer]:
    """Ask a question over (title, text) documents; return what the model cited."""
    content: list = [
        {
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain", "data": text},
            "title": title,
            "citations": {"enabled": True},
        }
        for title, text in documents
    ]
    content.append({"type": "text", "text": question})
    response = _create(system, content, max_tokens=2000)
    if response.stop_reason == "refusal":
        return []
    return pointers_from_blocks(response.content)


def pointers_from_blocks(blocks) -> list[Pointer]:
    """Turn response blocks into pointers: each cited text block is one place."""
    out: list[Pointer] = []
    for block in blocks:
        if getattr(block, "type", None) != "text":
            continue
        citations = getattr(block, "citations", None) or []
        if not citations:
            continue
        first = citations[0]
        quote = " ".join(c.cited_text.strip() for c in citations if c.document_index == first.document_index)
        out.append(
            Pointer(
                note=block.text.strip(),
                quote=quote.strip(),
                doc_index=first.document_index,
                start=getattr(first, "start_char_index", 0) or 0,
            )
        )
    return out


def search_web(system: str, prompt: str, max_searches: int = 2) -> list[tuple[str, str]]:
    """Let the model search the web. Returns (url, title) of the pages found, best first:
    pages the model names in its reply come first, then the rest in search order."""
    messages: list = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": max_searches}]
    found: dict[str, str] = {}
    reply = ""
    for _ in range(4):  # a long search turn can pause; resume it a few times at most
        response = client().beta.messages.create(
            model=MODEL, max_tokens=2000, betas=_BETAS, fallbacks="default",
            output_config={"effort": EFFORT}, system=system, messages=messages, tools=tools,
        )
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
