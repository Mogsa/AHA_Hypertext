"""The extension's permissions are a decision for Morgan, not for an agent.

Any change to these lists must come with Morgan's yes in the PR that makes it.
"""

import json
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[2] / "extension" / "manifest.json"

APPROVED_PERMISSIONS = ["favicon", "sidePanel", "storage", "tabs"]
APPROVED_HOSTS = ["<all_urls>", "http://127.0.0.1:8765/*"]


def test_permissions_are_the_approved_ones():
    manifest = json.loads(MANIFEST.read_text())
    assert sorted(manifest.get("permissions", [])) == APPROVED_PERMISSIONS
    assert sorted(manifest.get("host_permissions", [])) == APPROVED_HOSTS
    assert "optional_permissions" not in manifest
    assert "optional_host_permissions" not in manifest
