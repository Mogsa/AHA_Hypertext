"""AHA's Claude Code hooks (.claude/hooks) block what CLAUDE.md forbids, and nothing else."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude" / "hooks"


def hook(name, payload, env=None):
    out = subprocess.run([sys.executable, str(HOOKS / name)], input=json.dumps(payload), capture_output=True, text=True, env=env, check=False)
    return out.returncode, out.stderr


def bash(command):
    return hook("guard_bash.py", {"tool_input": {"command": command}, "cwd": str(ROOT)})[0]


def edit(rel):
    return hook("protect_files.py", {"tool_input": {"file_path": str(ROOT / rel)}, "cwd": str(ROOT)})[0]


def test_locked_files_cannot_be_edited():
    for rel in [
        "SPEC.md",
        "features.json",
        "tools/verify.py",
        "server/tests/test_text.py",
        "browser_test/run.py",
        ".github/workflows/checks.yml",
        ".claude/settings.json",
    ]:
        assert edit(rel) == 2, rel


def test_code_and_new_test_files_can_be_edited():
    for rel in ["server/aha/text.py", "extension/sidepanel.js", "server/tests/test_something_new.py", "PROGRESS.md"]:
        assert edit(rel) == 0, rel


def test_baselines_are_locked_even_when_new():
    assert edit("browser_test/baselines/new-state.png") == 2


def test_unlock_lets_a_test_task_through():
    env = {"AHA_UNLOCK": "1", "PATH": "/usr/bin:/bin"}
    assert hook("protect_files.py", {"tool_input": {"file_path": str(ROOT / "server/tests/test_text.py")}}, env)[0] == 0


def test_pushing_to_main_and_force_pushing_are_blocked():
    assert bash("git push origin main") == 2
    assert bash("git push origin HEAD:main") == 2
    assert bash("git push --force origin claude/x") == 2
    assert bash("git push -u origin claude/x") == 0


def test_rm_r_only_inside_the_checkout():
    assert bash("rm -rf /tmp/somewhere") == 2
    assert bash("rm -rf .") == 2
    assert bash("rm -rf server/.pytest_cache") == 0


def test_shell_writes_to_locked_files_are_blocked_but_reads_are_not():
    assert bash("sed -i 's/false/true/' features.json") == 2
    assert bash("echo x > SPEC.md") == 2
    assert bash("cat features.json") == 0
    assert bash("python3 tools/verify.py 2>&1 | tail -20") == 0
