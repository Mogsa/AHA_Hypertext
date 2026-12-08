"""Stop and SubagentStop: an agent may not finish while the tests it can run are failing.

Runs T0 (pytest) whenever the checkout has changes against origin/main, and T1
(the browser checks) when the extension, server code or browser tests changed.
On failure, exit code 2 sends the output back and Claude keeps working.

It gives up after two blocks in a row in the same session, so a broken machine
cannot loop forever (Claude Code sets stop_hook_active once a Stop hook has
already sent it back). A green result is remembered for the exact state of the
files, so stopping again without changes costs nothing.

Turn it off for an interactive session with AHA_STOP_GATE=off.
"""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

from common import block, read_input, repo_root

MAX_BLOCKS = 2

data = read_input()
root = repo_root(data.get("cwd"))
if os.environ.get("AHA_STOP_GATE") == "off" or root is None or not (root / "server" / "pyproject.toml").exists():
    raise SystemExit(0)

state = Path(tempfile.gettempdir()) / f"aha-stop-{data.get('session_id', 'none')}"
blocks = int(state.read_text()) if state.exists() and data.get("stop_hook_active") else 0
if blocks >= MAX_BLOCKS:
    state.unlink(missing_ok=True)
    print(f"AHA stop gate: gave up after {MAX_BLOCKS} blocks in a row. Say in the PR what is still failing.")
    raise SystemExit(0)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False).stdout


base = git("merge-base", "HEAD", "origin/main").strip() or "HEAD"
changed = set(git("diff", "--name-only", base).split()) | set(git("ls-files", "--others", "--exclude-standard").split())
if not changed:
    raise SystemExit(0)

fingerprint = hashlib.sha256((git("rev-parse", "HEAD") + git("diff", "HEAD") + "".join(sorted(changed))).encode()).hexdigest()[:16]
green = Path(tempfile.gettempdir()) / f"aha-green-{fingerprint}"
if green.exists():
    raise SystemExit(0)


def run(cmd: list[str], timeout: int) -> tuple[bool, str]:
    try:
        out = subprocess.run(cmd, cwd=root / "server", capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return False, f"{' '.join(cmd)} took longer than {timeout} s"
    return out.returncode == 0, (out.stdout + out.stderr)[-4000:]


ok, text = run(["uv", "run", "--quiet", "pytest", "-q", "-x", "-p", "no:cacheprovider"], 300)
failures = [] if ok else [f"T0 (pytest) failed:\n{text}"]
if ok and any(c.startswith(("extension/", "server/aha/", "browser_test/")) for c in changed):
    ok, text = run(["uv", "run", "--quiet", "--with", "playwright", "python", "../browser_test/run.py"], 600)
    if not ok:
        failing = "\n".join(line for line in text.splitlines() if line.startswith("FAIL") or "Error" in line)
        failures.append(f"T1 (browser checks) failed:\n{failing or text}")

if failures:
    state.write_text(str(blocks + 1))
    block("You can't stop yet: these checks fail. Fix the code (never the tests), then finish.\n\n" + "\n\n".join(failures))
state.unlink(missing_ok=True)
green.touch()
