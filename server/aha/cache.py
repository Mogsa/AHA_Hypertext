"""Pay once for what has been read: a small local store of fetched pages and finished cards.

A Find reads the same pages again and again: the paper the reader is on, the
Wikipedia article every highlight on it leads to, the paper it cites. Fetching
them is slow, and handing them to Claude again costs money every time. This
store keeps, on the reader's own machine:

  pages  what web.fetch_readable returned for a URL (kept for 7 days)
  cards  the finished cards for one highlight on one page (kept for 30 days)

so the same highlight asked twice costs nothing, and a known page is not fetched
again. Only pages AHA fetched itself and its own cards are kept: no search
engine's results are stored (Brave's terms forbid it, and Google's are never
touched). Nothing is shared or sent anywhere.

The store is off until `open()` is called (the server does this at start), so
tests and scripts never read stale answers by accident. AHA_CACHE=off keeps it off;
AHA_CACHE=<path> moves it from ~/.aha/cache.sqlite.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

PAGE_DAYS = 7
CARD_DAYS = 30

_db: sqlite3.Connection | None = None
_lock = threading.Lock()


def default_path() -> Path:
    return Path.home() / ".aha" / "cache.sqlite"


def open(path: str | Path | None = None) -> bool:  # noqa: A001 (cache.open reads well at the call site)
    """Turn the store on. Returns False (and stays off) when AHA_CACHE=off or the file cannot be opened."""
    global _db
    setting = os.environ.get("AHA_CACHE", "").strip()
    if setting.lower() == "off":
        return False
    where = Path(path or setting or default_path())
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(where, check_same_thread=False)
        db.execute("CREATE TABLE IF NOT EXISTS store (kind TEXT, key TEXT, value TEXT, expires REAL, PRIMARY KEY (kind, key))")
        db.commit()
    except (OSError, sqlite3.Error):
        return False
    with _lock:
        _db = db
    return True


def close() -> None:
    global _db
    with _lock:
        if _db is not None:
            _db.close()
        _db = None


def is_open() -> bool:
    return _db is not None


def key(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:40]


def get(kind: str, k: str) -> Any | None:
    """The stored value, or None when the store is off, the key is unknown or the value has expired."""
    if _db is None:
        return None
    with _lock:
        try:
            row = _db.execute("SELECT value, expires FROM store WHERE kind = ? AND key = ?", (kind, k)).fetchone()
        except sqlite3.Error:
            return None
    if not row or row[1] < time.time():
        return None
    return json.loads(row[0])


def put(kind: str, k: str, value: Any, days: float) -> None:
    """Keep a value for `days`. Does nothing when the store is off; never raises."""
    if _db is None:
        return
    with _lock:
        try:
            _db.execute(
                "INSERT OR REPLACE INTO store (kind, key, value, expires) VALUES (?, ?, ?, ?)",
                (kind, k, json.dumps(value), time.time() + days * 86400),
            )
            _db.commit()
        except (sqlite3.Error, TypeError, ValueError):
            pass


def remembered(kind: str, k: str, days: float, make: Callable[[], Any], keep: Callable[[Any], bool] = bool) -> Any:
    """The stored value for (kind, k), or make() it and store it when keep(value) says it is worth keeping."""
    found = get(kind, k)
    if found is not None:
        return found
    value = make()
    if keep(value):
        put(kind, k, value, days)
    return value


def fetched_page(url: str, fetch: Callable[[str], tuple[str, str, list[dict]]]) -> tuple[str, str, list[dict]]:
    """fetch(url) through the store. Only a page that gave text is kept, so a failed fetch is tried again next time."""
    value = remembered("pages", url, PAGE_DAYS, lambda: list(fetch(url)), keep=lambda v: bool(v[2]))
    return value[0], value[1], value[2]


def card_key(url: str, text: str, prefix: str, suffix: str, question: str, mode: str) -> str:
    """One highlight on one page, as the reader asked it."""
    return key(url.split("#", 1)[0], text, prefix, suffix, question, mode)
