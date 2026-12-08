"""The only place that talks to Claude.

Two calls: `cite` (answers by pointing at exact quotes in documents you pass,
using the API's citations feature) and `say` (plain short text).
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


def say(system: str, prompt: str, max_tokens: int = 400) -> str:
    """Plain short text, no documents."""
    response = _create(system, prompt, max_tokens=max_tokens)
    if response.stop_reason == "refusal":
        return ""
    return "".join(b.text for b in response.content if getattr(b, "type", None) == "text").strip()
