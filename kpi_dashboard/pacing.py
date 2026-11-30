"""MTD pacing helpers.

Pacing compares progress-to-goal against elapsed fraction of the month.
100% pacing = exactly on track for the monthly goal.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Any

from kpi_dashboard.jobs_capacity import compute_jobs_pace


@dataclass(frozen=True)
class PaceResult:
    actual: float
    goal: float
    as_of: date
    day_of_month: int
    days_in_month: int
    elapsed_fraction: float
    pct_of_goal: float
    expected_to_date: float
    pacing_pct: float
    projected: float
    on_pace: bool
    pace_basis: str = "calendar"

    @property
    def remaining_days(self) -> int:
        return max(self.days_in_month - self.day_of_month, 0)


def month_bounds(as_of: date) -> tuple[int, int]:
    days = calendar.monthrange(as_of.year, as_of.month)[1]
    return as_of.day, days


def compute_pace(actual: float, goal: float, as_of: date | None = None) -> PaceResult:
    as_of = as_of or date.today()
    day, days = month_bounds(as_of)
    elapsed = (day / days) if days else 0.0
    pct_goal = (actual / goal) if goal else 0.0
    expected = goal * elapsed if goal else 0.0
    pacing = (pct_goal / elapsed * 100.0) if elapsed > 0 and goal > 0 else 0.0
    projected = (actual / elapsed) if elapsed > 0 else actual
    on_pace = pct_goal + 1e-12 >= elapsed if goal > 0 else False
    return PaceResult(
        actual=float(actual),
        goal=float(goal),
        as_of=as_of,
        day_of_month=day,
        days_in_month=days,
        elapsed_fraction=elapsed,
        pct_of_goal=pct_goal,
        expected_to_date=expected,
        pacing_pct=pacing,
        projected=projected,
        on_pace=on_pace,
        pace_basis="calendar",
    )


def pace_for_metric(row: dict[str, Any], as_of: date) -> PaceResult:
    """Dispatch pacing: total jobs uses working-day tech capacity."""
    if row.get("key") == "total_jobs" or row.get("pace_basis") == "working_days":
        jobs = compute_jobs_pace(float(row.get("actual") or 0), as_of)
        day, days = month_bounds(as_of)
        return PaceResult(
            actual=float(row.get("actual") or 0),
            goal=float(jobs["goal"]),
            as_of=as_of,
            day_of_month=day,
            days_in_month=days,
            elapsed_fraction=float(jobs["elapsed_fraction"]),
            pct_of_goal=float(jobs["pct_of_goal"]),
            expected_to_date=float(jobs["expected_to_date"]),
            pacing_pct=float(jobs["pacing_pct"]),
            projected=float(jobs["projected"]),
            on_pace=bool(jobs["on_pace"]),
            pace_basis="working_days",
        )
    if row.get("key") == "revenue_per_lead" or row.get("pace_basis") == "ratio":
        return _ratio_pace(float(row.get("actual") or 0), float(row.get("goal") or 0), as_of)
    return compute_pace(float(row.get("actual") or 0), float(row.get("goal") or 0), as_of)


def _ratio_pace(actual: float, goal: float, as_of: date) -> PaceResult:
    """A rate is compared with its target directly. Day-of-month pacing does not apply."""
    day, days = month_bounds(as_of)
    pct_goal = (actual / goal) if goal else 0.0
    return PaceResult(
        actual=float(actual),
        goal=float(goal),
        as_of=as_of,
        day_of_month=day,
        days_in_month=days,
        elapsed_fraction=1.0,
        pct_of_goal=pct_goal,
        expected_to_date=float(goal),
        pacing_pct=pct_goal * 100.0,
        projected=float(actual),
        on_pace=actual + 1e-12 >= goal if goal else False,
        pace_basis="ratio",
    )


def format_money(value: float) -> str:
    return f"${value:,.0f}" if abs(value) >= 100 else f"${value:,.2f}"


def format_count(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}"
    return f"{value:,.1f}"


def format_value(value: float, unit: str) -> str:
    if unit == "money":
        return format_money(value)
    return format_count(value)


def format_pct(ratio_or_pct: float, *, already_pct: bool = False) -> str:
    pct = ratio_or_pct if already_pct else ratio_or_pct * 100.0
    return f"{pct:.0f}%"
