"""The reader's own hypertext: passages (anchors) and the links between them (edges).

One SQLite file, ~/.aha/graph.sqlite by default (set AHA_DB to move it).
An anchor is a passage on a page, saved as its words plus a little text around
them, so it can be found again even if the page shifts. An edge joins two
anchors and can be walked in both directions.
"""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS anchors (
  id INTEGER PRIMARY KEY,
  url TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', section TEXT NOT NULL DEFAULT '',
  quote TEXT NOT NULL, prefix TEXT NOT NULL DEFAULT '', suffix TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'highlight',          -- 'highlight' (reader's) or 'quote' (a card's)
  created_at REAL NOT NULL,
  UNIQUE (url, quote, prefix)
);
CREATE TABLE IF NOT EXISTS edges (
  id INTEGER PRIMARY KEY,
  from_id INTEGER NOT NULL REFERENCES anchors(id),
  to_id INTEGER NOT NULL REFERENCES anchors(id),
  kind TEXT NOT NULL,                              -- 'page', 'elsewhere' or 'manual'
  pointer TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  UNIQUE (from_id, to_id)
);
"""


def db_path() -> Path:
    return Path(os.environ.get("AHA_DB", Path.home() / ".aha" / "graph.sqlite"))


def _connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(_SCHEMA)
    return con


def clean_url(url: str) -> str:
    return url.split("#", 1)[0]


def save_anchor(url: str, quote: str, title: str = "", section: str = "", prefix: str = "", suffix: str = "", kind: str = "highlight") -> int:
    """Save a passage (or return the id it already has)."""
    url = clean_url(url)
    with _connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO anchors (url, title, section, quote, prefix, suffix, kind, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (url, title, section, quote, prefix, suffix, kind, time.time()),
        )
        row = con.execute("SELECT id FROM anchors WHERE url=? AND quote=? AND prefix=?", (url, quote, prefix)).fetchone()
        return row["id"]


def save_edge(from_id: int, to_id: int, kind: str, pointer: str = "") -> int | None:
    """Join two passages. Returns None if either does not exist or they are the same."""
    if from_id == to_id:
        return None
    with _connect() as con:
        known = con.execute("SELECT COUNT(*) AS n FROM anchors WHERE id IN (?,?)", (from_id, to_id)).fetchone()["n"]
        if known != 2:
            return None
        con.execute(
            "INSERT OR IGNORE INTO edges (from_id, to_id, kind, pointer, created_at) VALUES (?,?,?,?,?)",
            (from_id, to_id, kind, pointer, time.time()),
        )
        return con.execute("SELECT id FROM edges WHERE from_id=? AND to_id=?", (from_id, to_id)).fetchone()["id"]


def everything() -> dict:
    """The whole graph, for the map: pages with their anchors, and all edges."""
    with _connect() as con:
        anchors = [dict(r) for r in con.execute("SELECT * FROM anchors ORDER BY created_at, id")]
        edges = [dict(r) for r in con.execute("SELECT * FROM edges ORDER BY created_at, id")]
    pages: dict[str, dict] = {}
    for a in anchors:
        page = pages.setdefault(a["url"], {"url": a["url"], "title": "", "anchors": []})
        page["title"] = page["title"] or a["title"]
        page["anchors"].append(a)
    return {"pages": list(pages.values()), "edges": edges}


def for_page(url: str) -> dict:
    """What is saved on one page: its anchors, and links that arrive from other pages."""
    url = clean_url(url)
    with _connect() as con:
        anchors = [dict(r) for r in con.execute("SELECT * FROM anchors WHERE url=? ORDER BY created_at, id", (url,))]
        backlinks = [
            dict(r)
            for r in con.execute(
                "SELECT f.url AS from_url, f.title AS from_title, f.quote AS from_quote, t.quote AS to_quote, e.pointer "
                "FROM edges e JOIN anchors f ON f.id=e.from_id JOIN anchors t ON t.id=e.to_id "
                "WHERE t.url=? AND f.url<>? ORDER BY e.created_at",
                (url, url),
            )
        ]
    return {"anchors": anchors, "backlinks": backlinks}
