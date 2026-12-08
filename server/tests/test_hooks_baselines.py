"""Agents cannot accept screenshot baselines or unlock the locked files themselves."""

from test_hooks import bash


def test_agents_cannot_accept_baselines_or_unlock_themselves():
    assert bash("cd server && uv run python ../browser_test/visual.py --accept") == 2
    assert bash("AHA_UNLOCK=1 python3 something.py") == 2
    assert bash("gh api -X POST repos/o/r/actions/workflows/accept-baselines.yml/dispatches -f ref=main") == 2
    assert bash("cd server && uv run python ../browser_test/visual.py") == 0
