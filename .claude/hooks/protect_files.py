"""PreToolUse on Edit, Write, MultiEdit and NotebookEdit: keep agents out of the files that define passing.

Locked: SPEC.md, features.json, tools/verify.py, lint configs, hooks, CI workflows,
screenshot baselines, and every existing file under server/tests/ and browser_test/.
A new test file is allowed. Start a session with AHA_UNLOCK=1 for a task that is
about the tests themselves.
"""

from pathlib import Path

from common import block, lock_reason, read_input, relative, repo_root, unlocked

data = read_input()
tool_input = data.get("tool_input") or {}
path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
if path and not unlocked():
    root = repo_root(Path(path).parent) or repo_root(data.get("cwd"))
    rel = relative(path, root) if root else None
    reason = lock_reason(rel, Path(path).exists()) if rel else None
    if reason:
        block(f"Blocked by AHA's hooks: {reason} If you believe the file is wrong, say so in the PR and ask Morgan.")
