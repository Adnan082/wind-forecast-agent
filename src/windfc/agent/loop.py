"""Tool-calling loop for the data-cleaning agent (CLAUDE.md §7).

    python -m windfc.agent.loop --month 2025-02 --run-name dev1

The model only sees summaries returned by the seven tools, never the raw table. It can propose
fixes but cannot change data: apply_proposals (tools.py) does that later, from the allowed list.
Every request, response, tool call, tool result and token count goes to a JSONL log.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from windfc.agent.tools import ALLOWED_METHODS, MAX_INTERPOLATE_HOURS, Toolbox
from windfc.data import ALIGNED_PATH, ROOT

OUT = ROOT / "results" / "agent"
CONFIG = ROOT / "configs" / "agent.yaml"

SYSTEM = f"""You are a data-quality analyst checking an hourly table of Great Britain wind power \
data before it is used to train a forecast model. Your job is to find problems in the data, \
explain them, and propose safe fixes.

You cannot see or edit the table directly. Use the tools: they return short summaries. Each \
finding gets an issue_id. For every problem you believe is real, call propose_fix on its \
issue_id: only proposed issues count as your findings, and tool flags you do not propose are \
treated as dismissed. Allowed \
methods: {", ".join(ALLOWED_METHODS)}. interpolate_linear is only for gaps of at most \
{MAX_INTERPOLATE_HOURS} hours. Prefer flag_only when you are not sure a value is wrong: real data \
contains calm spells, storms, outages and curtailment, and dropping correct data is a mistake.

Work step by step and stop calling tools once you have checked what matters. Finish by calling \
write_report exactly once with a Markdown summary: what you checked, each problem found (with \
issue_id, times and evidence), the fix you proposed and why, and anything you were unsure about."""

TOOLS: list[dict[str, Any]] = [
    {
        "name": "profile",
        "description": "Summary statistics for one column: min, max, mean, percent missing, count.",
        "input_schema": {
            "type": "object",
            "properties": {"column": {"type": "string", "description": "Column name."}},
            "required": ["column"],
            "additionalProperties": False,
        },
    },
    {
        "name": "find_gaps",
        "description": (
            "Find missing or duplicated hourly timestamps, timestamps not on the hour, days "
            "without 24 hours, and runs of missing values in any column."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "check_range",
        "description": (
            "Find rows where a column is outside [low, high]. Consecutive rows are grouped into "
            "one issue each. Returns the issues (truncated if many)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "column": {"type": "string"},
                "low": {"type": "number", "description": "Lowest physically plausible value."},
                "high": {"type": "number", "description": "Highest physically plausible value."},
            },
            "required": ["column", "low", "high"],
            "additionalProperties": False,
        },
    },
    {
        "name": "find_flatlines",
        "description": "Find runs where a column repeats exactly the same value for at least "
        "min_hours consecutive hours (a stuck meter or a copied value).",
        "input_schema": {
            "type": "object",
            "properties": {
                "column": {"type": "string"},
                "min_hours": {"type": "integer", "minimum": 2},
            },
            "required": ["column", "min_hours"],
            "additionalProperties": False,
        },
    },
    {
        "name": "check_relationship",
        "description": (
            "Compare generation with forecast wind speed day by day: daily correlation, best "
            "hourly lag, level of generation relative to what the wind usually gives, and large "
            "unexplained jumps. Flags days where the usual relationship breaks. Use "
            "feature='wx_ws100_mean' for the mean across all weather points."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Generation column."},
                "feature": {"type": "string", "description": "Wind speed column."},
            },
            "required": ["target", "feature"],
            "additionalProperties": False,
        },
    },
    {
        "name": "propose_fix",
        "description": "Record a proposed fix for an issue found by another tool. It does not "
        "change data. Returns a proposal_id, or a rejection reason.",
        "input_schema": {
            "type": "object",
            "properties": {
                "issue_id": {"type": "string"},
                "method": {"type": "string", "enum": list(ALLOWED_METHODS)},
            },
            "required": ["issue_id", "method"],
            "additionalProperties": False,
        },
    },
    {
        "name": "write_report",
        "description": "Save your final Markdown report. This ends the run.",
        "input_schema": {
            "type": "object",
            "properties": {"markdown": {"type": "string"}},
            "required": ["markdown"],
            "additionalProperties": False,
        },
    },
]


# ---- what the agent is given ------------------------------------------------------------------


def agent_table(aligned: pd.DataFrame, month: str) -> pd.DataFrame:
    """One month, with only the columns the agent checks: generation, capacity and the 100 m
    forecast wind speed at each point. time_utc becomes a column so faults can break it."""
    m = pd.Period(month, freq="M")
    start = m.start_time.tz_localize("UTC")
    end = (m + 1).start_time.tz_localize("UTC")
    rows = aligned[(aligned.index >= start) & (aligned.index < end)]
    cols = ["gen_wind_mw", "capacity_mw"] + [c for c in rows.columns if c.startswith("wx_ws100_")]
    return rows[cols].reset_index()


def task_message(table: pd.DataFrame) -> str:
    """A description of the table (never its values) to start the run."""
    t = pd.to_datetime(table["time_utc"], utc=True)
    cols = [c for c in table.columns if c != "time_utc"]
    return (
        f"Check this table: {len(table)} rows, time_utc from {t.min():%Y-%m-%d %H:%M} to "
        f"{t.max():%Y-%m-%d %H:%M} UTC, expected one row per hour.\n"
        f"Columns: {', '.join(cols)}.\n"
        "gen_wind_mw: metered GB wind generation (MW, hourly mean). capacity_mw: wind capacity "
        "(MW) used to scale generation. wx_ws100_<point>: day-ahead forecast wind speed at 100 m "
        "(m/s) at one location near a major wind area."
    )


# ---- the loop ---------------------------------------------------------------------------------


def _dump(obj: Any) -> Any:
    """SDK objects to plain JSON-able data for the log."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json", exclude_none=True)
    if isinstance(obj, list):
        return [_dump(o) for o in obj]
    return obj


class Logger:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = path.open("w", encoding="utf-8")

    def __call__(self, event: str, **data: Any) -> None:
        stamp = pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")
        self.file.write(json.dumps({"event": event, "time_utc": stamp, **data}, default=str))
        self.file.write("\n")
        self.file.flush()

    def close(self) -> None:
        self.file.close()


def request_params(cfg: dict) -> dict[str, Any]:
    """Fixed request settings from agent.yaml. Temperature is not sent: the model only accepts
    its default (see agent.yaml)."""
    return {
        "model": cfg["model_id"],
        "max_tokens": cfg["max_tokens"],
        "system": SYSTEM,
        "tools": TOOLS,
        "thinking": {"type": "adaptive", "display": cfg["thinking_display"]},
        "output_config": {"effort": cfg["effort"]},
    }


def run_agent(client: Any, toolbox: Toolbox, cfg: dict, log_path: Path) -> dict[str, Any]:
    """Run the agent until write_report, the step limit, a repeated call, or the model stops.

    `client` is an anthropic.Anthropic, or a fake with the same messages.create in tests.
    Returns a summary with the stop reason and token totals.
    """
    log = Logger(log_path)
    params = request_params(cfg)
    messages: list[dict[str, Any]] = [{"role": "user", "content": task_message(toolbox.table)}]
    log("request_settings", **{k: v for k, v in params.items()})
    log("user_message", content=messages[0]["content"])

    calls: Counter[str] = Counter()
    usage = Counter()
    stop, steps = "max_steps", 0
    try:
        while steps < cfg["max_steps"]:
            steps += 1
            try:
                response = client.messages.create(messages=messages, **params)
            except Exception as e:  # noqa: BLE001 - logged and reported, never hidden
                log("api_error", step=steps, error=f"{type(e).__name__}: {e}")
                stop = "api_error"
                break
            u = response.usage
            for k in ("input_tokens", "output_tokens", "cache_read_input_tokens"):
                usage[k] += getattr(u, k, None) or 0
            log(
                "response",
                step=steps,
                stop_reason=response.stop_reason,
                content=_dump(response.content),
                usage=_dump(u),
            )
            # Thinking blocks must go back unchanged, so the whole content is appended.
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                stop = (
                    "model_stopped"
                    if response.stop_reason == "end_turn"
                    else str(response.stop_reason)
                )
                break

            results, finished = [], False
            for block in response.content:
                if block.type != "tool_use":
                    continue
                key = f"{block.name}:{json.dumps(block.input, sort_keys=True)}"
                calls[key] += 1
                if calls[key] >= cfg["repeat_limit"]:
                    log("repeat_limit", step=steps, call=key, times=calls[key])
                    stop = "repeated_call"
                    break
                result = toolbox.call(block.name, dict(block.input))
                log("tool_call", step=steps, name=block.name, input=block.input, result=result)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result, default=str),
                        "is_error": "error" in result,
                    }
                )
                if block.name == "write_report" and result.get("done"):
                    finished = True
            if stop == "repeated_call":
                break
            # All results of one turn go back in a single user message.
            messages.append({"role": "user", "content": results})
            log("tool_results_sent", step=steps, count=len(results))
            if finished:
                stop = "report_written"
                break
    finally:
        summary = {
            "stop_reason": stop,
            "steps": steps,
            "tool_calls": sum(calls.values()),
            "issues": len(toolbox.issues),
            "proposals": len(toolbox.proposals),
            "report_path": toolbox.report_path,
            "usage": dict(usage),
        }
        log("summary", **summary)
        log.close()
    return summary


# ---- command line -----------------------------------------------------------------------------


def load_config() -> dict:
    return yaml.safe_load(CONFIG.read_text())


def record_agent_env(cfg: dict) -> None:
    """Add the agent model settings to results/env.json without dropping the back-test entries."""
    path = ROOT / "results" / "env.json"
    env = json.loads(path.read_text()) if path.exists() else {}
    env["agent"] = {
        k: cfg[k] for k in ("model_id", "temperature", "effort", "max_steps", "repeat_limit")
    }
    path.write_text(json.dumps(env, indent=2))


def make_client() -> Any:
    import anthropic

    # Strip stray whitespace: a key saved with a trailing newline breaks the HTTP header.
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    return anthropic.Anthropic(api_key=key or None)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, help="month to check, e.g. 2025-02")
    parser.add_argument("--run-name", required=True, help="e.g. run1 -> agent_log_run1.jsonl")
    parser.add_argument("--table", help="Parquet with a time_utc column (default: aligned data)")
    args = parser.parse_args()

    cfg = load_config()
    if args.table:
        table = pd.read_parquet(args.table)
    else:
        table = agent_table(pd.read_parquet(ALIGNED_PATH), args.month)
    box = Toolbox(table, OUT / "reports", args.run_name)
    summary = run_agent(make_client(), box, cfg, OUT / f"agent_log_{args.run_name}.jsonl")
    (OUT / f"findings_{args.run_name}.json").write_text(json.dumps(box.findings(), indent=2))
    record_agent_env(cfg)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
