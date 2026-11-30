"""Rebuild Nov department contribution under setter-job BU rule. NO EMAIL."""

from __future__ import annotations

import json
import shutil
import sys
from copy import deepcopy
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kpi_dashboard.config_io import ACTUALS_PATH, GOALS_PATH, _write_json, load_goals  # noqa: E402
from kpi_dashboard.fetch_live import (  # noqa: E402
    STClient,
    build_department_summary,
    fetch_business_unit_performance,
    fetch_jgm,
)

AS_OF = date(2026, 11, 30)
NOV_ACTUALS = ROOT / "config" / "actuals_2026-11.json"
DEC_GOALS = ROOT / "config" / "goals_2026-12.json"
LAST_PULL = ROOT / "config" / "last_pull.json"


def main() -> None:
    # Ensure December goals stay in place (do not overwrite with Nov).
    if DEC_GOALS.exists():
        dec = json.loads(DEC_GOALS.read_text(encoding="utf-8"))
        _write_json(GOALS_PATH, dec)
        print(
            "goals.json set to December: "
            f"rev={dec['metrics']['revenue_mtd']['goal']} "
            f"memb={dec['metrics']['memberships_sold']['goal']} "
            f"reviews={dec['metrics']['reviews']['goal']} "
            f"repl={dec['metrics']['replacement_volume']['goal']} "
            f"jobs={dec['metrics']['total_jobs']['goal']} "
            f"rpl={dec['metrics']['revenue_per_lead']['goal']}"
        )

    prior = json.loads(NOV_ACTUALS.read_text(encoding="utf-8")) if NOV_ACTUALS.exists() else {}
    prior_reviews = (prior.get("detail") or {}).get("reviews") or {}
    prior_metrics = prior.get("metrics") or {}

    print(f"Pulling JGM + BUP + setter BUs for {AS_OF} (no email)...")
    client = STClient()
    client.authenticate()
    start = AS_OF.replace(day=1)
    columns, rows = fetch_jgm(client, start, AS_OF)
    try:
        bup_cols, bup_rows = fetch_business_unit_performance(client, start, AS_OF)
        departments = build_department_summary(
            columns, rows, bup_cols, bup_rows, client=client
        )
    except Exception as exc:  # noqa: BLE001
        departments = build_department_summary(columns, rows, client=client)
        departments["bup_error"] = str(exc)[:240]

    actuals = deepcopy(prior) if prior else {"as_of": AS_OF.isoformat(), "metrics": {}, "detail": {}}
    actuals["as_of"] = AS_OF.isoformat()
    actuals.setdefault("detail", {})
    actuals["detail"]["departments"] = departments
    actuals["detail"]["jgm_columns"] = columns
    if prior_reviews:
        actuals["detail"]["reviews"] = prior_reviews
        if prior_metrics.get("reviews") is not None:
            actuals.setdefault("metrics", {})["reviews"] = prior_metrics["reviews"]

    _write_json(ACTUALS_PATH, actuals)
    shutil.copy2(ACTUALS_PATH, NOV_ACTUALS)
    if LAST_PULL.parent.exists():
        shutil.copy2(ACTUALS_PATH, LAST_PULL)
    print("Wrote actuals.json + actuals_2026-11.json (+ last_pull.json)")

    print("\n=== Cross-dept contribution (setter-job BU rule) ===")
    for dept in departments.get("departments") or []:
        name = dept.get("name")
        for item in dept.get("generated_for_others") or []:
            print(
                f"  {name} -> {item.get('department')}: "
                f"${float(item.get('revenue') or 0):,.2f}"
            )
    marketed = float(departments.get("marketed_lead_revenue") or 0)
    print(f"\nMarketed Lead (Repl/IAQ, no cross credit): ${marketed:,.2f}")
    marketed_by = departments.get("marketed_lead_by_landing") or {}
    for landing, amt in sorted(marketed_by.items()):
        print(f"  {landing}: ${float(amt):,.2f}")
    unresolved = departments.get("unresolved_lead_setter_bu") or {}
    print(
        f"Unresolved lead-setter BU: {unresolved.get('jobs', 0)} jobs / "
        f"${float(unresolved.get('revenue') or 0):,.2f}"
    )
    for row in unresolved.get("detail") or []:
        print(
            f"  #{row.get('job_number')} {row.get('landing_department')} "
            f"${float(row.get('revenue') or 0):,.2f} lead={row.get('lead')!r} "
            f"({row.get('reason')})"
        )
    unresolved_sold = departments.get("unresolved_sold_by_setter_bu") or {}
    print(
        f"Unresolved Sold-By selling-job BU: {unresolved_sold.get('jobs', 0)} jobs / "
        f"${float(unresolved_sold.get('revenue') or 0):,.2f}"
    )
    for row in unresolved_sold.get("detail") or []:
        print(
            f"  #{row.get('job_number')} {row.get('landing_department')} "
            f"${float(row.get('revenue') or 0):,.2f} sold_by={row.get('sold_by')!r} "
            f"({row.get('reason')})"
        )
    print(f"\nnote: {departments.get('contribution_note')}")

    goals = load_goals()
    assert int(goals.get("month") or 0) == 12, goals
    assert float(goals["metrics"]["revenue_mtd"]["goal"]) == 524678
    assert int(goals["metrics"]["memberships_sold"]["goal"]) == 32
    assert int(goals["metrics"]["reviews"]["goal"]) == 18
    assert int(goals["metrics"]["replacement_volume"]["goal"]) == 33
    assert int(goals["metrics"]["total_jobs"]["goal"]) == 552
    assert float(goals["metrics"]["revenue_per_lead"]["goal"]) == 1000
    print("\nDecember goals.json verified (524678 / 32 / 18 / 33 / 552 / 1000).")
    print("NO EMAIL SENT.")


if __name__ == "__main__":
    main()
