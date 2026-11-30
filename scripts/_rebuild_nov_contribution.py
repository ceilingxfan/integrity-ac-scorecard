"""Rebuild Nov board with lead-turnover contribution, Nov goals, email amblin1."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from copy import deepcopy
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from email_scorecard import graph_token, load_email_config, log, send_pdf  # noqa: E402
from kpi_dashboard.config_io import (  # noqa: E402
    ACTUALS_PATH,
    GOALS_PATH,
    _write_json,
    load_actuals,
    load_goals,
    metric_rows,
    parse_as_of,
)
from kpi_dashboard.fetch_live import (  # noqa: E402
    STClient,
    build_department_summary,
    fetch_business_unit_performance,
    fetch_jgm,
)
from kpi_dashboard.pacing import format_pct, format_value, pace_for_metric  # noqa: E402

TO = "amblin1@hotmail.com"
AS_OF = date(2026, 11, 30)
NOV_GOALS = ROOT / "config" / "goals_2026-11.json"
NOV_ACTUALS = ROOT / "config" / "actuals_2026-11.json"
DEC_GOALS_BACKUP = ROOT / "config" / "_tmp_goals_dec_backup.json"


def scorecard_body_nov(as_of: date) -> str:
    goals = load_goals()
    actuals = load_actuals()
    lines = [
        f"Integrity Services scorecard for {as_of:%B %d, %Y}.",
        "",
        "Update: cross-department contribution now credits LeadGeneratedFromSourceTech "
        "(turnover) for Replacement/IAQ landings — Service→Replacement was understated "
        "when Sold By was Brian/Justin.",
        "",
    ]
    for row in metric_rows(goals, actuals):
        pace = pace_for_metric(row, as_of)
        actual_s = format_value(row["actual"], row["unit"])
        goal_s = format_value(pace.goal, row["unit"]) if pace.goal else "-"
        if row["key"] == "revenue_per_lead":
            lines.append(
                f"{row['label']}: {actual_s} vs {goal_s} ({format_pct(pace.pct_of_goal)} of target)"
            )
        else:
            lines.append(
                f"{row['label']}: {actual_s} / {goal_s} "
                f"({format_pct(pace.pacing_pct, already_pct=True)} pacing)"
            )
    depts = ((actuals.get("detail") or {}).get("departments") or {})
    svc = next(
        (d for d in (depts.get("departments") or []) if d.get("name") == "Service"),
        None,
    )
    if svc:
        for item in svc.get("generated_for_others") or []:
            if item.get("department") == "Replacement":
                lines.extend(
                    [
                        "",
                        f"Service → Replacement contribution: "
                        f"{format_value(float(item.get('revenue') or 0), 'money')} "
                        f"(lead/turnover credit).",
                    ]
                )
                break
    lines.extend(["", "The scorecard PDF is attached."])
    return "\n".join(lines)


def main() -> None:
    # Preserve Dec goals so we can restore after the Nov board send.
    current_goals = load_goals()
    if int(current_goals.get("month") or 0) == 12:
        _write_json(DEC_GOALS_BACKUP, current_goals)
        print(f"Backed up Dec goals to {DEC_GOALS_BACKUP.name}")

    nov_goals = json.loads(NOV_GOALS.read_text(encoding="utf-8"))
    _write_json(GOALS_PATH, nov_goals)
    print(f"Loaded Nov goals (revenue goal={nov_goals['metrics']['revenue_mtd']['goal']})")

    prior = load_actuals()
    if NOV_ACTUALS.exists():
        prior = json.loads(NOV_ACTUALS.read_text(encoding="utf-8"))
    prior_reviews = (prior.get("detail") or {}).get("reviews") or {}
    prior_metrics = prior.get("metrics") or {}

    print(f"Pulling JGM + BUP for {AS_OF} to re-enrich departments...")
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

    # Keep existing Nov metrics/reviews; only refresh department contribution.
    actuals = deepcopy(prior)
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
    print("Wrote actuals.json + actuals_2026-11.json")

    # Print new contribution flows
    print("\n=== Cross-dept contribution (new) ===")
    for dept in departments.get("departments") or []:
        name = dept.get("name")
        others = dept.get("generated_for_others") or []
        if not others:
            continue
        for item in others:
            print(
                f"  {name} -> {item.get('department')}: "
                f"${float(item.get('revenue') or 0):,.2f}"
            )
    print(f"note: {departments.get('contribution_note')}")

    for script in ("write_meeting_pdf.py", "write_meeting_html.py"):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script)],
            cwd=str(ROOT),
            check=False,
        )
        if result.returncode != 0:
            raise SystemExit(f"{script} failed with exit {result.returncode}")

    pdf = ROOT / "exports" / f"mtd_meeting_{AS_OF.isoformat()}.pdf"
    if not pdf.exists():
        raise SystemExit(f"Missing PDF: {pdf}")
    print(f"PDF: {pdf} ({pdf.stat().st_size} bytes)")

    print("\n=== Board (Nov goals + Nov actuals) ===")
    for row in metric_rows(load_goals(), load_actuals()):
        pace = pace_for_metric(row, AS_OF)
        actual_s = format_value(row["actual"], row["unit"])
        goal_s = format_value(pace.goal, row["unit"]) if pace.goal else "-"
        print(f"  {row['label']}: {actual_s} / {goal_s}")

    config = load_email_config()
    token = graph_token(config)
    subject = f"Integrity Services scorecard — {AS_OF:%b %d, %Y} (contribution fix)"
    body = scorecard_body_nov(AS_OF)
    print(f"\nTo: {TO}\nSubject: {subject}\n--- body ---\n{body}\n--- sending ---")
    send_pdf(token, TO, pdf, subject, body)
    log(f"Contribution-fix Nov board sent to {TO}: {pdf.name}")
    print("SENT OK")

    # Restore Dec goals if we backed them up (leave Nov actuals in place).
    if DEC_GOALS_BACKUP.exists():
        dec = json.loads(DEC_GOALS_BACKUP.read_text(encoding="utf-8"))
        _write_json(GOALS_PATH, dec)
        DEC_GOALS_BACKUP.unlink(missing_ok=True)
        print("Restored Dec goals.json (actuals remain Nov for continuity).")


if __name__ == "__main__":
    main()
