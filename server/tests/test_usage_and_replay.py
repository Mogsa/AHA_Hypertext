"""The usage log, the daily ceiling, and record/replay of outside calls."""

import json
from types import SimpleNamespace

import pytest
from aha import llm, replay, usage, web


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setenv("AHA_USAGE_LOG", str(tmp_path / "usage.jsonl"))
    monkeypatch.delenv("AHA_DAILY_USD", raising=False)
    monkeypatch.delenv("AHA_REPLAY", raising=False)
    return tmp_path / "usage.jsonl"


def fake_response(text="ok", model="claude-sonnet-5-5"):
    use = SimpleNamespace(
        input_tokens=1000, output_tokens=200, cache_read_input_tokens=0, cache_creation_input_tokens=0, server_tool_use=SimpleNamespace(web_search_requests=1)
    )
    return SimpleNamespace(model=model, usage=use, stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


def test_cost_uses_list_prices_and_counts_searches():
    assert usage.cost("claude-sonnet-5-5", 1_000_000, 0) == 2.0
    assert usage.cost("claude-sonnet-5-5", 0, 1_000_000) == 10.0
    assert usage.cost("claude-haiku-5-5", 0, 0, searches=3) == 0.03
    assert usage.cost("a-model-nobody-listed", 1_000_000, 0) == 5.0  # priced high, never free


def test_each_call_writes_one_line(log):
    line = usage.record("cite", fake_response())
    assert line["usd"] == pytest.approx(0.002 + 0.002 + 0.01)
    saved = [json.loads(x) for x in log.read_text().splitlines()]
    assert saved == [line] and saved[0]["call"] == "cite" and saved[0]["searches"] == 1


def test_the_daily_ceiling_stops_calls(log, monkeypatch):
    usage.record("cite", fake_response())
    monkeypatch.setenv("AHA_DAILY_USD", "0.01")
    with pytest.raises(usage.BudgetExceeded):
        usage.check_budget()
    monkeypatch.setenv("AHA_DAILY_USD", "5")
    usage.check_budget()


def test_send_records_then_replays_without_the_network(log, tmp_path, monkeypatch):
    calls = []

    class FakeAPI:
        def create(self, **request):
            calls.append(request)
            from anthropic.types.beta import BetaMessage

            return BetaMessage.model_validate(
                {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-sonnet-5-5",
                    "content": [{"type": "text", "text": "a recorded answer"}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 10, "output_tokens": 5},
                }
            )

    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=FakeAPI())))
    monkeypatch.setenv("AHA_REPLAY_DIR", str(tmp_path / "cassette"))
    monkeypatch.setenv("AHA_REPLAY", "record")
    assert llm.say("system", "prompt") == "a recorded answer"
    assert len(calls) == 1 and len(log.read_text().splitlines()) == 1

    monkeypatch.setenv("AHA_REPLAY", "replay")
    monkeypatch.setattr(llm, "client", lambda: pytest.fail("replay must not reach the API"))
    assert llm.say("system", "prompt") == "a recorded answer"
    assert len(log.read_text().splitlines()) == 1  # a replayed answer costs nothing
    with pytest.raises(replay.NotRecorded):
        llm.say("system", "a prompt that was never recorded")


def test_pages_replay_and_unrecorded_pages_read_as_unreadable(tmp_path, monkeypatch):
    monkeypatch.setenv("AHA_REPLAY_DIR", str(tmp_path / "cassette"))
    monkeypatch.setattr(web, "_fetch_live", lambda url: ("A page", [{"heading": "", "id": "", "text": "words"}]))
    monkeypatch.setenv("AHA_REPLAY", "record")
    assert web.fetch("https://example.org/a")[0] == "A page"
    monkeypatch.setattr(web, "_fetch_live", lambda url: pytest.fail("replay must not fetch"))
    monkeypatch.setenv("AHA_REPLAY", "replay")
    assert web.fetch("https://example.org/a")[0] == "A page"
    assert web.fetch("https://example.org/never-read") == ("", [])
