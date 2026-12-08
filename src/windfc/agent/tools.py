"""The agent's seven tools (CLAUDE.md §7). Plain Python, no LLM.

Principle: the agent proposes, code decides. Tools only inspect the table and record findings as
issues; propose_fix records a proposal; apply_proposals (deterministic, allowed methods only) is
the only code that changes data. Every tool returns a small JSON-able dict, never the raw table,
and returns errors as data instead of raising into the loop.

The table has a `time_utc` column rather than an index, because faulty data can have duplicated,
missing or shifted timestamps.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ALLOWED_METHODS = ("drop", "interpolate_linear", "flag_only")
MAX_INTERPOLATE_HOURS = 3
MAX_ITEMS = 20  # truncate long lists so the model sees summaries, not the table
HOUR = pd.Timedelta(hours=1)

# check_relationship thresholds. Set from flag rates on the full real table (2026-12-08), not on
# the evaluation month: forecast weather often mistimes fronts by 1-2 h, so the lag rule needs a
# large gain before a day counts as "lagged".
REL_MIN_CORR = 0.3
REL_LAG_GAIN = 0.3
REL_LEVEL_LOW, REL_LEVEL_HIGH = 0.5, 2.0
REL_MAX_JUMP = 0.6


@dataclass
class Issue:
    id: str
    tool: str
    column: str | None
    start: str
    end: str
    hours: int
    detail: str


@dataclass
class Proposal:
    id: str
    issue_id: str
    method: str


def _ts(t: pd.Timestamp) -> str:
    return t.strftime("%Y-%m-%d %H:%M")


def _runs(times: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp, int]]:
    """Group sorted timestamps into runs of consecutive hours: (start, end, length)."""
    times = times.sort_values().reset_index(drop=True)
    if times.empty:
        return []
    new_run = times.diff() != HOUR
    run_id = new_run.cumsum()
    return [(g.iloc[0], g.iloc[-1], len(g)) for _, g in times.groupby(run_id)]


@dataclass
class Toolbox:
    table: pd.DataFrame
    report_dir: Path
    run_name: str = "run"
    issues: dict[str, Issue] = field(default_factory=dict)
    proposals: dict[str, Proposal] = field(default_factory=dict)
    report_path: str | None = None

    # ---- bookkeeping -----------------------------------------------------------------------

    def _issue(self, tool: str, column: str | None, start, end, hours: int, detail: str) -> str:
        issue_id = f"{tool}-{len(self.issues) + 1}"
        self.issues[issue_id] = Issue(issue_id, tool, column, _ts(start), _ts(end), hours, detail)
        return issue_id

    def _column(self, column: str) -> pd.Series | dict:
        if column not in self.table.columns or column == "time_utc":
            numeric = [c for c in self.table.columns if c != "time_utc"]
            return {"error": f"column not found: {column!r}", "available_columns": numeric}
        return self.table[column]

    def _times(self) -> pd.Series:
        return pd.to_datetime(self.table["time_utc"], utc=True)

    # ---- the seven tools -------------------------------------------------------------------

    def profile(self, column: str) -> dict:
        s = self._column(column)
        if isinstance(s, dict):
            return s
        return {
            "column": column,
            "count": int(s.notna().sum()),
            "rows": len(s),
            "pct_missing": round(100 * float(s.isna().mean()), 2),
            "min": None if s.isna().all() else round(float(s.min()), 3),
            "max": None if s.isna().all() else round(float(s.max()), 3),
            "mean": None if s.isna().all() else round(float(s.mean()), 3),
        }

    def find_gaps(self) -> dict:
        """Missing or duplicated hourly timestamps, days without 24 rows, and runs of nulls."""
        t = self._times()
        found = []
        expected = pd.date_range(t.min().floor("h"), t.max().floor("h"), freq="h")
        missing = pd.Series(expected.difference(pd.DatetimeIndex(t)))
        for start, end, n in _runs(missing):
            iid = self._issue("gap", None, start, end, n, f"{n} hourly timestamps missing")
            found.append(
                {
                    "issue_id": iid,
                    "kind": "missing_timestamps",
                    "start": _ts(start),
                    "end": _ts(end),
                    "hours": n,
                }
            )
        dup = t[t.duplicated(keep=False)].drop_duplicates()
        for start, end, n in _runs(dup):
            iid = self._issue("gap", None, start, end, n, f"{n} timestamps appear more than once")
            found.append(
                {
                    "issue_id": iid,
                    "kind": "duplicated_timestamps",
                    "start": _ts(start),
                    "end": _ts(end),
                    "hours": n,
                }
            )
        off_hour = t[(t != t.dt.floor("h"))]
        for start, end, n in _runs(off_hour):
            iid = self._issue("gap", None, start, end, n, "timestamps not on the hour")
            found.append(
                {
                    "issue_id": iid,
                    "kind": "off_hour_timestamps",
                    "start": _ts(start),
                    "end": _ts(end),
                    "hours": n,
                }
            )
        per_day = t.dt.floor("D").value_counts().sort_index()
        irregular = per_day[per_day != 24]
        first, last = per_day.index.min(), per_day.index.max()
        for day, n in irregular.items():
            if day in (first, last):
                continue  # a partial first or last day is the edge of the table, not a fault
            iid = self._issue(
                "gap",
                None,
                day,
                day + pd.Timedelta(hours=23),
                24,
                f"day has {n} rows instead of 24",
            )
            found.append(
                {"issue_id": iid, "kind": "irregular_day", "start": _ts(day), "rows": int(n)}
            )
        for col in [c for c in self.table.columns if c != "time_utc"]:
            null_times = t[self.table[col].isna().to_numpy()]
            for start, end, n in _runs(null_times):
                iid = self._issue("gap", col, start, end, n, f"{n} hours of nulls in {col}")
                found.append(
                    {
                        "issue_id": iid,
                        "kind": "null_values",
                        "column": col,
                        "start": _ts(start),
                        "end": _ts(end),
                        "hours": n,
                    }
                )
        return {
            "found": len(found),
            "items": found[:MAX_ITEMS],
            "truncated": len(found) > MAX_ITEMS,
        }

    def check_range(self, column: str, low: float, high: float) -> dict:
        s = self._column(column)
        if isinstance(s, dict):
            return s
        if low > high:
            return {"error": f"low ({low}) is greater than high ({high})"}
        t = self._times()
        bad = (s < low) | (s > high)
        items = []
        for start, end, n in _runs(t[bad.to_numpy()]):
            in_run = bad.to_numpy() & (t >= start).to_numpy() & (t <= end).to_numpy()
            vals = s[in_run]
            iid = self._issue(
                "range", column, start, end, n, f"{n} values outside [{low}, {high}] in {column}"
            )
            items.append(
                {
                    "issue_id": iid,
                    "start": _ts(start),
                    "end": _ts(end),
                    "hours": n,
                    "min": round(float(vals.min()), 3),
                    "max": round(float(vals.max()), 3),
                }
            )
        return {
            "column": column,
            "rows_outside": int(bad.sum()),
            "items": items[:MAX_ITEMS],
            "truncated": len(items) > MAX_ITEMS,
        }

    def find_flatlines(self, column: str, min_hours: int) -> dict:
        s = self._column(column)
        if isinstance(s, dict):
            return s
        if min_hours < 2:
            return {"error": "min_hours must be at least 2"}
        t = self._times().reset_index(drop=True)
        v = s.reset_index(drop=True)
        new_run = (v != v.shift()) | v.isna()
        run_id = new_run.cumsum()
        items = []
        for _, idx in v.groupby(run_id).groups.items():
            if len(idx) >= min_hours and pd.notna(v[idx[0]]):
                start, end = t[idx[0]], t[idx[-1]]
                iid = self._issue(
                    "flatline",
                    column,
                    start,
                    end,
                    len(idx),
                    f"{column} stuck at {v[idx[0]]} for {len(idx)} rows",
                )
                items.append(
                    {
                        "issue_id": iid,
                        "start": _ts(start),
                        "end": _ts(end),
                        "hours": len(idx),
                        "value": round(float(v[idx[0]]), 3),
                    }
                )
        return {
            "column": column,
            "found": len(items),
            "items": items[:MAX_ITEMS],
            "truncated": len(items) > MAX_ITEMS,
        }

    def check_relationship(self, target: str, feature: str) -> dict:
        """Daily check that `target` (generation) still follows `feature` (wind speed).

        For each UTC day: the correlation of the two hourly series; the hourly lag (-3..+3) that
        best aligns them; the level ratio = actual / expected, where expected comes from the
        table's own typical generation for each 1 m/s wind-speed bin; and the largest one-hour
        jump in the target that the feature does not explain. Days that break the usual pattern
        are flagged with the statistics, so the agent can judge them.
        """
        y = self._column(target)
        if isinstance(y, dict):
            return y
        if feature == "wx_ws100_mean" and feature not in self.table.columns:
            cols = [c for c in self.table.columns if c.startswith("wx_ws100_")]
            if not cols:
                return {"error": "no wx_ws100_* columns to average"}
            x = self.table[cols].mean(axis=1)
        else:
            x = self._column(feature)
            if isinstance(x, dict):
                return x
        df = pd.DataFrame({"t": self._times(), "y": y.to_numpy(), "x": x.to_numpy()})
        df = df.dropna().drop_duplicates("t").sort_values("t").set_index("t")
        if len(df) < 48:
            return {"error": "not enough complete rows to judge the relationship"}
        curve = df.groupby(df["x"].round())["y"].median()
        df["expected"] = df["x"].round().map(curve)

        items = []
        for day, d in df.groupby(df.index.floor("D")):
            if len(d) < 12 or d["x"].std() < 0.5:
                continue  # too few hours, or wind too steady for a correlation to mean anything
            corr0 = d["y"].corr(d["x"])
            lags = {k: d["y"].corr(d["x"].shift(k)) for k in range(-3, 4)}
            best_lag = max(lags, key=lambda k: -1 if np.isnan(lags[k]) else lags[k])
            level = d["y"].sum() / max(d["expected"].sum(), 1e-9)
            rel_jump = d["y"].diff().abs() / d["y"].abs().rolling(2).mean().clip(lower=500)
            x_change = d["x"].diff().abs() / d["x"].abs().rolling(2).mean().clip(lower=1)
            unexplained = rel_jump.where(x_change < 0.15).max()
            reasons = []
            if corr0 < REL_MIN_CORR:
                reasons.append("weak_correlation")
            if best_lag != 0 and lags[best_lag] - corr0 > REL_LAG_GAIN:
                reasons.append("lagged")
            if level < REL_LEVEL_LOW or level > REL_LEVEL_HIGH:
                reasons.append("level")
            if unexplained > REL_MAX_JUMP:
                reasons.append("unexplained_jump")
            if reasons:
                iid = self._issue(
                    "relationship",
                    target,
                    day,
                    d.index.max(),
                    len(d),
                    f"{target} vs {feature} breaks on {day:%Y-%m-%d}: " + ", ".join(reasons),
                )
                items.append(
                    {
                        "issue_id": iid,
                        "day": f"{day:%Y-%m-%d}",
                        "reasons": reasons,
                        "corr": round(float(corr0), 3),
                        "best_lag_h": int(best_lag),
                        "level_ratio": round(float(level), 3),
                        "max_unexplained_jump": round(float(unexplained), 3),
                    }
                )
        return {
            "target": target,
            "feature": feature,
            "days_checked": int(df.index.floor("D").nunique()),
            "flagged": len(items),
            "items": items[:MAX_ITEMS],
            "truncated": len(items) > MAX_ITEMS,
        }

    def propose_fix(self, issue_id: str, method: str) -> dict:
        if issue_id not in self.issues:
            return {"rejected": f"unknown issue_id {issue_id!r}"}
        if method not in ALLOWED_METHODS:
            return {"rejected": f"method must be one of {list(ALLOWED_METHODS)}"}
        issue = self.issues[issue_id]
        if method == "interpolate_linear":
            if issue.column is None:
                return {"rejected": "interpolate_linear needs an issue tied to one column"}
            if issue.hours > MAX_INTERPOLATE_HOURS:
                return {
                    "rejected": f"interpolate_linear only for gaps of at most "
                    f"{MAX_INTERPOLATE_HOURS} h; this issue spans {issue.hours} h"
                }
        pid = f"fix-{len(self.proposals) + 1}"
        self.proposals[pid] = Proposal(pid, issue_id, method)
        return {"proposal_id": pid, "issue_id": issue_id, "method": method}

    def write_report(self, markdown: str) -> dict:
        if not markdown.strip():
            return {"error": "report is empty"}
        self.report_dir.mkdir(parents=True, exist_ok=True)
        path = self.report_dir / f"report_{self.run_name}.md"
        path.write_text(markdown, encoding="utf-8")
        self.report_path = str(path)
        return {"path": self.report_path, "done": True}

    # ---- dispatch --------------------------------------------------------------------------

    def call(self, name: str, args: dict[str, Any]) -> dict:
        """Run a tool by name. Any problem comes back as {"error": ...}, never an exception."""
        tools = {
            "profile": self.profile,
            "find_gaps": self.find_gaps,
            "check_range": self.check_range,
            "find_flatlines": self.find_flatlines,
            "check_relationship": self.check_relationship,
            "propose_fix": self.propose_fix,
            "write_report": self.write_report,
        }
        if name not in tools:
            return {"error": f"unknown tool {name!r}", "tools": list(tools)}
        try:
            return tools[name](**args)
        except TypeError as e:  # wrong or missing arguments
            return {"error": f"bad arguments for {name}: {e}"}
        except Exception as e:  # noqa: BLE001 - a tool bug must not crash the agent loop
            return {"error": f"{name} failed: {type(e).__name__}: {e}"}

    def findings(self) -> dict:
        return {
            "issues": [asdict(i) for i in self.issues.values()],
            "proposals": [asdict(p) for p in self.proposals.values()],
        }


def apply_proposals(table: pd.DataFrame, toolbox: Toolbox) -> pd.DataFrame:
    """Deterministic fixes from the allowed list. The only code that changes data (§3.5)."""
    out = table.copy()
    t = pd.to_datetime(out["time_utc"], utc=True)
    drop = pd.Series(False, index=out.index)
    for p in toolbox.proposals.values():
        issue = toolbox.issues[p.issue_id]
        start = pd.Timestamp(issue.start, tz="UTC")
        end = pd.Timestamp(issue.end, tz="UTC")
        rows = (t >= start) & (t <= end)
        if p.method == "drop":
            drop |= rows
        elif p.method == "interpolate_linear" and issue.column is not None:
            out.loc[rows, issue.column] = np.nan
            series = out.set_index(t)[issue.column]
            filled = series.interpolate(method="time", limit_area="inside").to_numpy()
            # Write back ONLY this issue's rows: other gaps were not approved for filling.
            out.loc[rows, issue.column] = filled[rows.to_numpy()]
        # flag_only: recorded in the proposal log, data left unchanged
    return out[~drop].reset_index(drop=True)
