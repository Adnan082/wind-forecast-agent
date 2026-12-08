"""The agent loop with a scripted fake client: no network, no API key (CLAUDE.md §7, §9)."""

import json
from types import SimpleNamespace

import pandas as pd

from test_tools import make_table
from windfc.agent.loop import TOOLS, agent_table, request_params, run_agent
from windfc.agent.tools import Toolbox

CFG = {
    "model_id": "fake-model",
    "temperature": 1,
    "effort": "medium",
    "thinking_display": "summarized",
    "max_tokens": 1000,
    "max_steps": 25,
    "repeat_limit": 3,
}


def tool_use(name: str, args: dict, n: int) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", id=f"tu_{n}", name=name, input=args)


def reply(*blocks, stop: str = "tool_use") -> SimpleNamespace:
    usage = SimpleNamespace(input_tokens=100, output_tokens=10, cache_read_input_tokens=0)
    return SimpleNamespace(content=list(blocks), stop_reason=stop, usage=usage)


class FakeClient:
    """Returns scripted responses in order, and keeps every request it was sent."""

    def __init__(self, responses: list) -> None:
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        if not self.responses:
            raise RuntimeError("script ran out")
        return self.responses.pop(0)


def events(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def run(tmp_path, responses, **cfg):
    box = Toolbox(make_table(), tmp_path, "t")
    client = FakeClient(responses)
    log = tmp_path / "log.jsonl"
    summary = run_agent(client, box, CFG | cfg, log)
    return summary, client, box, log


def test_stops_at_write_report_and_logs_everything(tmp_path) -> None:
    thinking = SimpleNamespace(type="thinking", thinking="check gaps first", signature="s")
    summary, client, box, log = run(
        tmp_path,
        [
            reply(thinking, tool_use("find_gaps", {}, 1)),
            reply(
                tool_use("profile", {"column": "gen_wind_mw"}, 2),
                tool_use("check_range", {"column": "gen_wind_mw", "low": 0, "high": 20000}, 3),
            ),
            reply(tool_use("write_report", {"markdown": "# Done"}, 4)),
            reply(stop="end_turn"),  # must never be requested
        ],
    )
    assert summary["stop_reason"] == "report_written" and summary["steps"] == 3
    assert summary["usage"] == {
        "input_tokens": 300,
        "output_tokens": 30,
        "cache_read_input_tokens": 0,
    }
    assert (tmp_path / "report_t.md").read_text() == "# Done"
    kinds = [e["event"] for e in events(log)]
    assert kinds.count("response") == 3 and kinds.count("tool_call") == 4
    assert kinds[0] == "request_settings" and kinds[-1] == "summary"
    assert "check gaps first" in log.read_text()  # reasoning kept for the README quotes

    # Both parallel results went back in ONE user message, matched by tool_use_id.
    third = client.requests[2]["messages"]
    results = third[-1]["content"]
    assert third[-1]["role"] == "user" and [r["tool_use_id"] for r in results] == ["tu_2", "tu_3"]
    assert third[-2]["content"][0].type == "tool_use"  # assistant turn passed back unchanged


def test_tool_errors_go_back_as_data_and_the_loop_continues(tmp_path) -> None:
    summary, client, _, _ = run(
        tmp_path,
        [
            reply(tool_use("profile", {"column": "nope"}, 1)),
            reply(tool_use("rm_rf", {}, 2)),
            reply(tool_use("write_report", {"markdown": "ok"}, 3)),
        ],
    )
    assert summary["stop_reason"] == "report_written"
    first_result = client.requests[1]["messages"][-1]["content"][0]
    assert first_result["is_error"] and "column not found" in first_result["content"]


def test_stops_after_the_same_call_three_times(tmp_path) -> None:
    same = {"column": "gen_wind_mw"}
    summary, _, _, log = run(tmp_path, [reply(tool_use("profile", same, i)) for i in range(5)])
    assert summary["stop_reason"] == "repeated_call" and summary["steps"] == 3
    assert summary["tool_calls"] == 3
    assert "repeat_limit" in [e["event"] for e in events(log)]


def test_stops_at_the_step_limit(tmp_path) -> None:
    script = [reply(tool_use("profile", {"column": f"c{i}"}, i)) for i in range(10)]
    summary, client, _, _ = run(tmp_path, script, max_steps=4)
    assert summary["stop_reason"] == "max_steps" and len(client.requests) == 4


def test_model_ending_without_a_report_is_recorded(tmp_path) -> None:
    text = SimpleNamespace(type="text", text="all fine")
    summary, _, box, _ = run(tmp_path, [reply(text, stop="end_turn")])
    assert summary["stop_reason"] == "model_stopped" and box.report_path is None


def test_api_error_is_logged_not_raised(tmp_path) -> None:
    summary, _, _, log = run(tmp_path, [])  # FakeClient raises when the script is empty
    assert summary["stop_reason"] == "api_error"
    assert "api_error" in [e["event"] for e in events(log)]


def test_fix_proposals_are_recorded_not_applied(tmp_path) -> None:
    t = make_table()
    t.loc[5, "gen_wind_mw"] = 60000.0
    box = Toolbox(t, tmp_path, "t")
    client = FakeClient(
        [
            reply(tool_use("check_range", {"column": "gen_wind_mw", "low": 0, "high": 20000}, 1)),
            reply(tool_use("propose_fix", {"issue_id": "range-1", "method": "drop"}, 2)),
            reply(tool_use("write_report", {"markdown": "spike"}, 3)),
        ]
    )
    run_agent(client, box, CFG, tmp_path / "log.jsonl")
    assert [p.method for p in box.proposals.values()] == ["drop"]
    assert box.table.loc[5, "gen_wind_mw"] == 60000.0  # the agent never edits data


def test_request_settings_are_fixed_and_tools_match_the_toolbox(tmp_path) -> None:
    p = request_params(CFG)
    assert p["model"] == "fake-model" and "temperature" not in p
    names = {t["name"] for t in TOOLS}
    box = Toolbox(make_table(), tmp_path)
    assert all("unknown tool" not in str(box.call(n, {})) for n in names)
    assert len(names) == 7


def test_agent_table_is_one_month_with_time_as_a_column() -> None:
    idx = pd.date_range("2025-01-31", periods=72, freq="h", tz="UTC", name="time_utc")
    a = pd.DataFrame(
        {"gen_wind_mw": 1.0, "capacity_mw": 2.0, "wx_ws100_a": 3.0, "obs_ws100_a": 4.0},
        index=idx,
    )
    t = agent_table(a, "2025-02")
    assert list(t.columns) == ["time_utc", "gen_wind_mw", "capacity_mw", "wx_ws100_a"]
    assert len(t) == 48 and t["time_utc"].min() == pd.Timestamp("2025-02-01", tz="UTC")
