"""The extension's JS, read by the TypeScript checker (jsconfig.json at the root; nothing is compiled).

It catches what a linter cannot: a misspelt Chrome call, a helper that does not exist, a property an element
does not have. The check needs the root `npm ci`, so on a machine without node_modules it is skipped, and says so.
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TSC = ROOT / "node_modules" / ".bin" / "tsc"


@pytest.mark.skipif(not TSC.exists(), reason="run `npm ci` at the repo root to type-check the extension")
def test_the_extension_type_checks():
    out = subprocess.run([str(TSC), "-p", "jsconfig.json"], cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
    assert out.returncode == 0, out.stdout + out.stderr
