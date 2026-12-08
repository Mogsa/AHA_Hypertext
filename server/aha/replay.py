"""Record and replay outside calls, so a test run can be repeated for free and exactly.

    AHA_REPLAY=record   AHA_REPLAY_DIR=runs/cassette   call Claude and the web, and save every answer
    AHA_REPLAY=replay   AHA_REPLAY_DIR=runs/cassette   answer from the saved files only; nothing leaves the machine

Unset (the default), nothing is saved and nothing is read: AHA behaves as usual.
Each answer is a JSON file named by a hash of the request, under one folder per
kind of call ("claude", "web", "engines"). A request that was never recorded
raises `NotRecorded` in replay mode, so a replay run cannot quietly go live.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any


class NotRecorded(LookupError):
    """Replay mode met a request that the recording does not have."""


def mode() -> str:
    return os.environ.get("AHA_REPLAY", "").strip().lower()


def _path(kind: str, request: Any) -> Path:
    key = hashlib.sha256(json.dumps(request, sort_keys=True, default=str).encode()).hexdigest()[:32]
    return Path(os.environ.get("AHA_REPLAY_DIR", "aha-cassette")) / kind / f"{key}.json"


def through(kind: str, request: Any, live: Callable[[], Any], dump: Callable[[Any], Any] = lambda x: x, load: Callable[[Any], Any] = lambda x: x) -> Any:
    """Answer `request` from the recording, or call `live()` (and save its answer when recording)."""
    current = mode()
    if current not in ("record", "replay"):
        return live()
    path = _path(kind, request)
    if current == "replay":
        if not path.exists():
            raise NotRecorded(f"no recorded {kind} answer for this request ({path.name}); record the run again")
        return load(json.loads(path.read_text())["answer"])
    answer = live()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"request": request, "answer": dump(answer)}, default=str))
    return answer
