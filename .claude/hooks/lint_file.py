"""PostToolUse on Edit, Write and MultiEdit: format and lint the file that just changed.

Python: Ruff format, then Ruff check with safe fixes. JS: Biome lint. CSS: Stylelint.
Anything left over is sent back to Claude (exit code 2) to fix now, not in CI later.
Missing tools are skipped quietly, so the hook never blocks a machine without them.
"""

import shutil
import subprocess
from pathlib import Path

from common import block, read_input, relative, repo_root

data = read_input()
path = (data.get("tool_input") or {}).get("file_path") or ""
root = repo_root(Path(path).parent) if path else None
rel = relative(path, root) if root else None


def run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return 0, ""
    return out.returncode, (out.stdout + out.stderr).strip()


problems = ""
if rel and root and Path(path).exists():
    if rel.endswith(".py") and shutil.which("uv"):
        server = root / "server"
        run(["uv", "run", "--quiet", "ruff", "format", path], server)
        code, text = run(["uv", "run", "--quiet", "ruff", "check", "--fix", path], server)
        problems = text if code else ""
    elif rel.startswith("extension/") and not rel.startswith("extension/pdfjs/") and (root / "node_modules").exists():
        if rel.endswith(".js"):
            code, text = run(["npx", "--no-install", "biome", "lint", rel], root)
            problems = text if code else ""
        elif rel.endswith(".css"):
            code, text = run(["npx", "--no-install", "stylelint", rel], root)
            problems = text if code else ""

if problems:
    block(f"Lint problems in {rel}; fix them before moving on:\n{problems[-3000:]}")
