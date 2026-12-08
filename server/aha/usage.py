"""What AHA's own Claude calls cost: one JSON line per call, and an optional daily ceiling.

Each line in ~/.aha/usage.jsonl (AHA_USAGE_LOG moves it) holds the time, the
call ("cite", "search", "say", "judge"), the model that answered, the token
counts, web searches and an estimated cost in dollars. AHA_DAILY_USD=2 makes
every call refuse once today's estimated spend reaches $2; unset, there is no
ceiling. Prices are the list prices per million tokens and may change; the
estimate ignores fallback-credit repricing, so treat it as close, not exact.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

# $ per million tokens: input, output, cache read, cache write (5 min). Web search is per call.
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-sonnet-5": (2.00, 10.00, 0.20, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-opus-4-8": (5.00, 25.00, 0.50, 6.25),
}
WEB_SEARCH_USD = 10.00 / 1000
UNKNOWN = (5.00, 25.00, 0.50, 6.25)  # a model not listed is priced high rather than free


class BudgetExceeded(RuntimeError):
    """Today's spend reached AHA_DAILY_USD."""


def log_path() -> Path:
    return Path(os.environ.get("AHA_USAGE_LOG", Path.home() / ".aha" / "usage.jsonl"))


def cost(model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0, searches: int = 0) -> float:
    p_in, p_out, p_read, p_write = PRICES.get(model, UNKNOWN)
    tokens = input_tokens * p_in + output_tokens * p_out + cache_read * p_read + cache_write * p_write
    return round(tokens / 1_000_000 + searches * WEB_SEARCH_USD, 6)


def record(call: str, response) -> dict:
    """Append one line for an API response; returns the line. Never raises: logging must not break a Find."""
    use = getattr(response, "usage", None)
    model = str(getattr(response, "model", "") or "")
    tool = getattr(use, "server_tool_use", None)
    line = {
        "time": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "call": call,
        "model": model,
        "input_tokens": int(getattr(use, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(use, "output_tokens", 0) or 0),
        "cache_read": int(getattr(use, "cache_read_input_tokens", 0) or 0),
        "cache_write": int(getattr(use, "cache_creation_input_tokens", 0) or 0),
        "searches": int(getattr(tool, "web_search_requests", 0) or 0),
    }
    line["usd"] = cost(model, line["input_tokens"], line["output_tokens"], line["cache_read"], line["cache_write"], line["searches"])
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(line) + "\n")
    except OSError:
        pass
    return line


def read(since: str = "") -> list[dict]:
    """Lines logged at or after the ISO time `since` (all lines when empty)."""
    path = log_path()
    if not path.exists():
        return []
    out = []
    for raw in path.read_text().splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if line.get("time", "") >= since:
            out.append(line)
    return out


def spent_today() -> float:
    today = dt.datetime.now(dt.UTC).date().isoformat()
    return round(sum(line.get("usd", 0.0) for line in read(today)), 6)


def check_budget() -> None:
    ceiling = os.environ.get("AHA_DAILY_USD", "").strip()
    if not ceiling:
        return
    spent = spent_today()
    if spent >= float(ceiling):
        raise BudgetExceeded(f"AHA has spent ${spent:.2f} on Claude today, which reaches the ${float(ceiling):.2f} ceiling (AHA_DAILY_USD).")
