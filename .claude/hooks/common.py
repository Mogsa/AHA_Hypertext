"""Shared helpers for AHA's Claude Code hooks. Standard library only."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

# Files that define "passing". Agents may not edit them; new test files are fine.
LOCKED_ALWAYS = (
    "SPEC.md",
    "features.json",
    "tools/verify.py",
    "ruff.toml",
    "biome.json",
    ".stylelintrc.json",
    ".claude/settings.json",
    ".claude/hooks/",
    ".github/workflows/",
    "browser_test/baselines/",
)
# Existing files here are locked; adding a new file is allowed (a reviewer reads it).
LOCKED_EXISTING = ("server/tests/", "browser_test/")


def read_input() -> dict:
    try:
        return json.load(sys.stdin)
    except ValueError:
        return {}


def repo_root(start: str | os.PathLike | None) -> Path | None:
    """The git checkout that holds `start` (a worktree counts as its own checkout)."""
    here = Path(start or os.getcwd())
    if here.is_file() or not here.exists():
        here = here.parent
    while not here.exists() and here != here.parent:
        here = here.parent
    out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=here, capture_output=True, text=True, check=False)
    return Path(out.stdout.strip()) if out.returncode == 0 else None


def relative(path: str, root: Path) -> str | None:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def unlocked() -> bool:
    """Morgan can start a session for a test task with AHA_UNLOCK=1."""
    return os.environ.get("AHA_UNLOCK") == "1"


def lock_reason(rel: str, exists: bool) -> str | None:
    for locked in LOCKED_ALWAYS:
        if rel == locked or (locked.endswith("/") and rel.startswith(locked)):
            return f"{rel} defines what passing means, so agents may not edit it."
    for locked in LOCKED_EXISTING:
        if rel.startswith(locked) and exists:
            return f"{rel} is an existing test. Fix the code, not the test. A new test goes in a new file."
    return None


def block(message: str) -> None:
    """Exit code 2: Claude Code blocks the action and shows Claude this message."""
    print(message, file=sys.stderr)
    sys.exit(2)
