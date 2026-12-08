"""PreToolUse on Bash: no pushing to main, no force-pushing, no rm -rf outside the checkout,
and no shell writes to locked files.

This is a tripwire for honest mistakes, not a sandbox; CI and branch protection are the real gates.
"""

import re
import shlex
import subprocess
from pathlib import Path

from common import LOCKED_ALWAYS, block, read_input, repo_root, unlocked

data = read_input()
command = (data.get("tool_input") or {}).get("command", "")
cwd = data.get("cwd") or "."
root = repo_root(cwd)

for part in re.split(r"&&|\|\||;|\|", command):
    try:
        words = shlex.split(part)
    except ValueError:
        words = part.split()
    if not words:
        continue
    if words[0] == "git" and "push" in words:
        if any(w in ("--force", "-f", "--force-with-lease", "--mirror", "--delete", "-d") or w.startswith("--force") for w in words):
            block("Blocked by AHA's hooks: no force-pushes or branch deletes. Push new commits instead.")
        targets = [w for w in words[words.index("push") + 1 :] if not w.startswith("-")]
        if any(t == "main" or t.endswith(":main") or t.endswith("/main") or t == "HEAD:main" for t in targets[1:]):
            block("Blocked by AHA's hooks: agents never push to main. Push your branch and open a PR.")
        if len(targets) <= 1:
            branch = subprocess.run(["git", "branch", "--show-current"], cwd=cwd, capture_output=True, text=True, check=False).stdout.strip()
            if branch == "main":
                block("Blocked by AHA's hooks: you are on main. Make a branch from origin/main and push that.")
    if words[0] == "rm" and any(w.startswith("-") and "r" in w for w in words[1:]):
        for target in (w for w in words[1:] if not w.startswith("-")):
            where = (Path(cwd) / Path(target).expanduser()).resolve()
            inside = root is not None and (where == root.resolve() or root.resolve() in where.parents)
            if not inside or where == (root.resolve() if root else None):
                block(f"Blocked by AHA's hooks: rm -r on {target} is outside this checkout (or is the whole checkout).")

if not unlocked() and ("AHA_UNLOCK" in command or re.search(r"visual\.py.*--accept", command) or "accept-baselines" in command):
    block("Blocked by AHA's hooks: only Morgan unlocks tests or accepts screenshot baselines. Put the new shots in the PR for him.")

if not unlocked():
    editors = re.compile(r"^\s*(sed\s+(-\w+\s+)*-i|perl\s+(-\w+\s+)*-i|mv|cp|rm|truncate|git\s+(checkout|restore)\s)")
    for locked in LOCKED_ALWAYS:
        name = re.escape(locked.rstrip("/"))
        redirect = re.search(rf"(>>?|\btee\s+(-a\s+)?)\s*\S*{name}", command)
        edit = any(editors.search(part) and re.search(name, part) for part in re.split(r"&&|\|\||;|\|", command))
        if redirect or edit:
            block(f"Blocked by AHA's hooks: this command looks like it writes to {locked}, which agents may not edit.")
