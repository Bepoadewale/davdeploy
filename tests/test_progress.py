"""A slow request shows that it is still running, to a person and to an agent."""

from __future__ import annotations

import io
import json
import time

import pytest
from davdeploy import cli, mcp, progress


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_the_estimate_moves_forward_and_never_claims_to_be_done():
    values = [progress.estimate(seconds) for seconds in (-1, 0, 5, 20, 60, 600, 60_000)]
    assert values == [0, 0, 50, 80, 92, 99, 99]


def test_a_terminal_shows_a_bar_that_ends_at_100_percent():
    out = Terminal()
    with progress.terminal_progress("Working", out):
        time.sleep(0.6)
    frames = out.getvalue().split("\r")
    assert len(frames) >= 3 and frames[1].startswith("Working [")
    assert frames[-1].endswith("100%\n")


def test_a_failed_wait_does_not_show_100_percent():
    out = Terminal()
    with pytest.raises(RuntimeError), progress.terminal_progress("Working", out):
        time.sleep(0.4)
        raise RuntimeError("no")
    assert "100%" not in out.getvalue() and out.getvalue().endswith("\n")


def test_a_fast_wait_prints_nothing():
    for out in (Terminal(), io.StringIO()):
        with progress.terminal_progress("Working", out):
            pass
        assert out.getvalue() == ""


def test_the_cli_keeps_its_json_result_alone_on_stdout(monkeypatch, capsys):
    real = progress.ticking
    monkeypatch.setattr(progress, "ticking", lambda report, _interval: real(report, 0.05))
    monkeypatch.setattr(cli, "run", lambda *_args: time.sleep(0.3) or {"ok": True})
    assert cli.main(["--token", "token", "connections"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"ok": True}
    assert "davdeploy: Working, about" in captured.err


class SlowServer:
    def call_tool(self, _name, _arguments):
        time.sleep(0.5)
        return {"ok": True}


def _call(meta: dict | None) -> tuple[dict, list[dict]]:
    sent: list[dict] = []
    params = {"name": "get_plan", "arguments": {}, **({"_meta": meta} if meta else {})}
    response = mcp.handle_request(
        SlowServer(), {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}, sent.append)
    return response, sent


def test_mcp_sends_rising_progress_only_to_a_client_that_asked(monkeypatch):
    monkeypatch.setattr(mcp, "PROGRESS_INTERVAL_SECONDS", 0.05)
    response, sent = _call({"progressToken": 0})
    assert json.loads(response["result"]["content"][0]["text"]) == {"ok": True}
    values = [item["params"]["progress"] for item in sent]
    assert values and values == sorted(set(values)) and values[-1] < 100
    assert {item["method"] for item in sent} == {"notifications/progress"}
    assert {item["params"]["progressToken"] for item in sent} == {0}
    assert _call(None)[1] == []
