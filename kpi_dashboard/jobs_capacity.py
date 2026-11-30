"""Tech job-capacity goals based on weekday roster (minus holidays).

Fleet (Integrity Services) — weekdays only (Mon–Fri):
- Jacob @ 3/day
- Bo @ 3/day
- Austin @ 4/day
- JT @ 4/day
- Tony @ 4/day
- RJ @ 4/day
- Eddie @ 4/day

Every Wednesday one service tech is off (whoever worked the weekend),
so Wednesday capacity is 4 lower than other weekdays.

Mon/Tue/Thu/Fri = 26. Wednesday = 22. Weekends = 0.
Holidays (e.g. Thanksgiving) = 0.
"""

from __future__ import annotations

import calendar
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
HOLIDAYS_PATH = ROOT / "config" / "holidays.json"

# Mon=0 … Sun=6
# Jacob 3 + Bo 3 + Austin 4 + JT 4 + Tony 4 + RJ 4 + Eddie 4
CAP_WEEKDAY = 3 + 3 + 4 + 4 + 4 + 4 + 4  # 26 — full roster
CAP_SERVICE_TECH = 4  # one service tech off Wednesday after weekend
CAP_WEDNESDAY = CAP_WEEKDAY - CAP_SERVICE_TECH  # 22
CAP_WEEKEND = 0

# Kept for callers/UI that still read mon-wed / thu-fri fields.
CAP_MON_WED = CAP_WEEKDAY  # label only; Wed uses CAP_WEDNESDAY in daily_capacity
CAP_THU_FRI = CAP_WEEKDAY


@lru_cache(maxsize=1)
def load_holidays() -> frozenset[date]:
    if not HOLIDAYS_PATH.exists():
        return frozenset()
    raw = json.loads(HOLIDAYS_PATH.read_text(encoding="utf-8"))
    dates = raw.get("dates") if isinstance(raw, dict) else raw
    out: set[date] = set()
    for item in dates or []:
        try:
            out.add(date.fromisoformat(str(item)[:10]))
        except ValueError:
            continue
    return frozenset(out)


def daily_capacity(day: date) -> int:
    if day in load_holidays():
        return 0
    weekday = day.weekday()
    if weekday == 2:  # Wednesday — weekend tech off
        return CAP_WEDNESDAY
    if weekday <= 4:  # Mon–Tue, Thu–Fri
        return CAP_WEEKDAY
    return CAP_WEEKEND


def iter_month_days(year: int, month: int) -> list[date]:
    days = calendar.monthrange(year, month)[1]
    return [date(year, month, d) for d in range(1, days + 1)]


def capacity_through(as_of: date, *, month_start: date | None = None) -> dict[str, Any]:
    """Capacity from month start through as_of (inclusive)."""
    start = month_start or as_of.replace(day=1)
    end = as_of
    total = 0
    working_days = 0
    day = start
    while day <= end:
        cap = daily_capacity(day)
        if cap:
            working_days += 1
            total += cap
        day += timedelta(days=1)
    return {
        "capacity": total,
        "working_days": working_days,
        "from": start.isoformat(),
        "to": end.isoformat(),
    }


def month_capacity(year: int, month: int) -> dict[str, Any]:
    days = iter_month_days(year, month)
    working = [d for d in days if daily_capacity(d)]
    holidays = sorted(d for d in days if d in load_holidays())
    wed_days = sum(1 for d in working if d.weekday() == 2)
    other_weekdays = sum(1 for d in working if d.weekday() != 2)
    mon_wed = sum(1 for d in working if d.weekday() <= 2)
    thu_fri = sum(1 for d in working if d.weekday() in (3, 4))
    weekend = sum(1 for d in working if d.weekday() >= 5)
    capacity = sum(daily_capacity(d) for d in days)
    return {
        "year": year,
        "month": month,
        "capacity": capacity,
        "working_days": len(working),
        "mon_wed_days": mon_wed,
        "thu_fri_days": thu_fri,
        "weekend_days": weekend,
        "wednesday_days": wed_days,
        "other_weekday_days": other_weekdays,
        "cap_mon_wed": CAP_WEEKDAY,
        "cap_thu_fri": CAP_THU_FRI,
        "cap_weekend": CAP_WEEKEND,
        "cap_weekday": CAP_WEEKDAY,
        "cap_wednesday": CAP_WEDNESDAY,
        "holidays": [d.isoformat() for d in holidays],
        "rules": (
            "Weekdays only: Jacob + Bo @3/day; Austin, JT, Tony, RJ, Eddie @4/day. "
            f"Mon/Tue/Thu/Fri={CAP_WEEKDAY}/day; Wed={CAP_WEDNESDAY}/day "
            "(one service tech off after weekend). Weekends=0. Holidays excluded."
        ),
    }


def compute_jobs_pace(actual: float, as_of: date) -> dict[str, Any]:
    month = month_capacity(as_of.year, as_of.month)
    to_date = capacity_through(as_of)
    goal = float(month["capacity"])
    expected = float(to_date["capacity"])
    elapsed = (expected / goal) if goal else 0.0
    pct_goal = (actual / goal) if goal else 0.0
    pacing = (actual / expected * 100.0) if expected > 0 else 0.0
    projected = (actual / expected * goal) if expected > 0 else actual
    return {
        "goal": goal,
        "expected_to_date": expected,
        "elapsed_fraction": elapsed,
        "pct_of_goal": pct_goal,
        "pacing_pct": pacing,
        "projected": projected,
        "on_pace": actual + 1e-12 >= expected if expected > 0 else False,
        "working_days_elapsed": to_date["working_days"],
        "working_days_in_month": month["working_days"],
        "detail": {**month, "to_date": to_date},
    }
