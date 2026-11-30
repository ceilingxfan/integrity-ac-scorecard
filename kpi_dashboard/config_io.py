"""Load / save goals and actuals from config JSON."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from typing import Any

from kpi_dashboard.jobs_capacity import month_capacity

ROOT = Path(__file__).resolve().parents[1]
GOALS_PATH = ROOT / "config" / "goals.json"
ACTUALS_PATH = ROOT / "config" / "actuals.json"

METRIC_ORDER = (
    "revenue_mtd",
    "memberships_sold",
    "reviews",
    "replacement_volume",
    "total_jobs",
    "revenue_per_lead",
)


def _read_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def load_goals() -> dict[str, Any]:
    return _read_json(GOALS_PATH)


def load_actuals() -> dict[str, Any]:
    return _read_json(ACTUALS_PATH)


def parse_as_of(value: str | date | None) -> date:
    if value is None or value == "":
        return date.today()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def _resolved_goal(key: str, meta: dict[str, Any], goals: dict[str, Any], override: float | None) -> float:
    if override is not None:
        return float(override)
    if key == "total_jobs" or meta.get("goal_source") == "tech_capacity":
        year = int(goals.get("year") or date.today().year)
        month = int(goals.get("month") or date.today().month)
        return float(month_capacity(year, month)["capacity"])
    return float(meta.get("goal") or 0)


def metric_rows(
    goals: dict[str, Any],
    actuals: dict[str, Any],
    *,
    goal_overrides: dict[str, float] | None = None,
    actual_overrides: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    goal_overrides = goal_overrides or {}
    actual_overrides = actual_overrides or {}
    actual_map = actuals.get("metrics") or {}
    metrics = goals.get("metrics") or {}
    rows: list[dict[str, Any]] = []
    for key in METRIC_ORDER:
        meta = metrics.get(key) or {}
        override = goal_overrides[key] if key in goal_overrides else None
        actual = float(actual_overrides.get(key, actual_map.get(key) or 0))
        goal = _resolved_goal(key, meta, goals, override)
        if key == "revenue_per_lead":
            revenue = float(actual_overrides.get("revenue_mtd", actual_map.get("revenue_mtd") or 0))
            detail = actuals.get("detail") or {}
            jobs = float(
                actual_overrides.get(
                    "lead_jobs",
                    actual_map.get("lead_jobs") or detail.get("lead_jobs") or 0,
                )
            )
            actual = (revenue / jobs) if jobs else 0.0
            if override is not None:
                goal = float(override)
            else:
                goal = float(meta.get("goal") or 0)
        rows.append(
            {
                "key": key,
                "label": meta.get("label") or key,
                "unit": meta.get("unit") or "count",
                "notes": meta.get("notes") or "",
                "snapshot": bool(meta.get("snapshot")),
                "pace_basis": meta.get("pace_basis") or ("working_days" if key == "total_jobs" else "calendar"),
                "goal_source": meta.get("goal_source") or "",
                "goal": goal,
                "actual": actual,
            }
        )
    return rows


def save_sidebar_state(
    *,
    as_of: date,
    goals_by_key: dict[str, float],
    actuals_by_key: dict[str, float],
) -> None:
    goals = load_goals()
    goals = deepcopy(goals)
    goals["year"] = as_of.year
    goals["month"] = as_of.month
    for key, value in goals_by_key.items():
        if key in goals.get("metrics", {}) and key != "total_jobs":
            goals["metrics"][key]["goal"] = value
    # Keep total_jobs goal synced to capacity for the selected month
    if "total_jobs" in goals.get("metrics", {}):
        goals["metrics"]["total_jobs"]["goal"] = month_capacity(as_of.year, as_of.month)["capacity"]
    _write_json(GOALS_PATH, goals)

    actuals = {
        "as_of": as_of.isoformat(),
        "metrics": {key: actuals_by_key.get(key, 0) for key in METRIC_ORDER},
        "notes": "Updated from the dashboard sidebar.",
    }
    _write_json(ACTUALS_PATH, actuals)
