"""Write a branded Integrity Services HTML snapshot for meetings."""

from __future__ import annotations

import base64
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kpi_dashboard.config_io import load_actuals, load_goals, metric_rows, parse_as_of  # noqa: E402
from kpi_dashboard.jobs_capacity import capacity_through, month_capacity  # noqa: E402
from kpi_dashboard.pacing import compute_pace, format_pct, format_value, pace_for_metric  # noqa: E402

LOGO = ROOT / "assets" / "integrity-logo.png"


def _logo_data_uri() -> str:
    if not LOGO.exists():
        return ""
    raw = base64.b64encode(LOGO.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{raw}"


def main() -> None:
    goals = load_goals()
    actuals = load_actuals()
    as_of = parse_as_of(actuals.get("as_of"))
    rows = metric_rows(goals, actuals)
    sample = compute_pace(0, 1, as_of)
    elapsed = sample.elapsed_fraction * 100
    review_detail = ((actuals.get("detail") or {}).get("reviews") or {})
    stars = review_detail.get("stars") or {}
    jobs_cap = month_capacity(as_of.year, as_of.month)
    jobs_to_date = capacity_through(as_of)
    logo_uri = _logo_data_uri()

    cards: list[str] = []
    table: list[str] = []
    for row in rows:
        pace = pace_for_metric(row, as_of)
        actual_s = format_value(row["actual"], row["unit"])
        extra = ""
        if row["key"] == "reviews" and stars:
            avg = review_detail.get("average")
            avg_s = f"{avg:.2f}" if isinstance(avg, (int, float)) else "—"
            extra = (
                f'<div class="extra">{int(stars.get("5") or 0)} five · '
                f'{int(stars.get("3") or 0)} three · {int(stars.get("1") or 0)} one · avg {avg_s}</div>'
            )
        elif row["key"] == "total_jobs":
            extra = (
                f'<div class="extra">Work days {jobs_to_date["working_days"]}/{jobs_cap["working_days"]} · '
                f'need {format_value(pace.expected_to_date, "count")} to date · '
                f'Mon/Tue/Thu/Fri {jobs_cap.get("cap_weekday", jobs_cap["cap_mon_wed"])}/day · '
                f'Wed {jobs_cap.get("cap_wednesday", 22)}/day · weekends 0</div>'
            )
        elif row["key"] == "revenue_per_lead":
            extra = '<div class="extra">All jobs except Sales</div>'
        if pace.goal <= 0:
            color = "#b4b4b4"
            status = "Goal TBD"
            cards.append(
                f"""
<div class="card" style="border-left-color:{color}">
  <div class="label">{row['label']}</div>
  <div class="value">{actual_s}</div>
  <div class="goal">Waiting on goal</div>
  <div class="bar"><span style="width:0;background:{color}"></span></div>
  <div class="meta"><span>{status}</span><span style="color:{color}">—</span></div>
  {extra}
</div>"""
            )
            table.append(
                "<tr>"
                f"<td>{row['label']}</td><td>{actual_s}</td><td>—</td>"
                f"<td>—</td><td>—</td><td>—</td><td>—</td><td>{status}</td></tr>"
            )
            continue
        status = "On pace" if pace.on_pace else "Behind"
        color = "#22c55e" if pace.on_pace else ("#f59e0b" if pace.pacing_pct >= 75 else "#dc2626")
        ratio = row.get("pace_basis") == "ratio" or row["key"] == "revenue_per_lead"
        if ratio:
            status = "At target" if pace.on_pace else "Below"
            color = "#22c55e" if pace.on_pace else "#dc2626"
        fill = min(100.0, pace.pct_of_goal * 100.0)
        marker = min(100.0, pace.elapsed_fraction * 100.0)
        goal_s = format_value(pace.goal, row["unit"])
        of_goal = format_pct(pace.pct_of_goal)
        pace_s = "vs goal" if ratio else format_pct(pace.pacing_pct, already_pct=True)
        finish_line = "" if ratio else f'<div class="finish" style="color:{color}">On this pace <b>{format_value(pace.projected, row["unit"])}</b></div>'
        cards.append(
            f"""
<div class="card" style="border-left-color:{color}">
  <div class="label">{row['label']}</div>
  <div class="value">{actual_s}</div>
  <div class="goal">Goal <b>{goal_s}</b> · {of_goal} of goal</div>
  <div class="bar"><span style="width:{fill:.1f}%;background:{color}"></span>
    <i style="left:{marker:.1f}%"></i></div>
  <div class="meta"><span>{status}</span><span style="color:{color}">{pace_s}</span></div>
  {finish_line}
  {extra}
</div>"""
        )
        table.append(
            "<tr>"
            f"<td>{row['label']}</td><td>{actual_s}</td><td>{goal_s}</td>"
            f"<td>{of_goal}</td><td>{pace_s}</td>"
            f"<td>{format_value(pace.expected_to_date, row['unit'])}</td>"
            f"<td>{format_value(pace.projected, row['unit'])}</td>"
            f"<td>{status}</td></tr>"
        )

    logo_html = (
        f'<img class="logo" src="{logo_uri}" alt="Integrity Services">'
        if logo_uri
        else '<div class="brand-fallback"><div class="brand-name">Integrity Services</div>'
        '<div class="brand-tag">Heating, Cooling &amp; Air Quality</div></div>'
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Integrity Services Scoreboards — {as_of:%b %d, %Y}</title>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Libre+Baskerville:wght@700&family=DM+Sans:wght@400;500;600;700&display=swap');
    body {{ margin: 0; background: #000; color: #fff; font-family: "DM Sans", Segoe UI, sans-serif; padding: 28px 32px; }}
    .header {{ display: flex; align-items: center; gap: 28px; margin-bottom: 10px; }}
    .logo {{ height: 64px; width: auto; display: block; }}
    .brand-fallback .brand-name {{ font-family: "Libre Baskerville", Georgia, serif; font-size: 28px; }}
    .brand-fallback .brand-tag {{ color: #d4a832; font-size: 11px; letter-spacing: .08em; text-transform: uppercase; font-weight: 700; }}
    .header-text h1 {{ margin: 0; font-size: 22px; font-weight: 700; }}
    .sub {{ color: #b4b4b4; margin: 4px 0 0; font-size: 14px; }}
    .accent {{ height: 3px; width: 180px; background: linear-gradient(90deg, #dc2626 0 70%, #d4a832 70% 100%); margin: 14px 0 22px; border: 0; }}
    .grid {{ display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; }}
    .card {{ background: #121212; border: 1px solid #303030; border-left: 3px solid #dc2626; border-radius: 10px; padding: 16px; }}
    .label {{ color: #b4b4b4; font-size: 11px; letter-spacing: .06em; text-transform: uppercase; font-weight: 600; }}
    .value {{ font-size: 28px; font-weight: 700; margin: 8px 0 6px; }}
    .goal {{ color: #b4b4b4; font-size: 15px; margin-bottom: 10px; }}
    .bar {{ position: relative; height: 8px; background: #2a2a2a; border-radius: 99px; overflow: hidden; margin-bottom: 8px; }}
    .bar span {{ display: block; height: 100%; }}
    .bar i {{ position: absolute; top: -2px; width: 2px; height: 12px; background: #fff; }}
    .meta {{ display: flex; justify-content: space-between; font-size: 13px; color: #b4b4b4; }}
    .finish {{ text-align: right; font-size: 12px; margin-top: 4px; font-weight: 600; }}
    .extra {{ margin-top: 8px; color: #d4a832; font-size: 11px; }}
    .key {{ display: flex; flex-wrap: wrap; gap: 18px; align-items: center; margin: 16px 0 8px; color: #b4b4b4; font-size: 12px; }}
    .key .title {{ font-weight: 700; letter-spacing: .06em; text-transform: uppercase; font-size: 11px; margin-right: 4px; }}
    .key .item {{ display: flex; align-items: center; gap: 7px; }}
    .key i {{ width: 10px; height: 10px; border-radius: 2px; display: inline-block; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 16px; background: #121212; border-radius: 10px; overflow: hidden; }}
    th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid #303030; font-size: 14px; }}
    th {{ color: #d4a832; font-size: 12px; text-transform: uppercase; background: #1c1c1c; }}
    @media (max-width: 1200px) {{ .grid {{ grid-template-columns: 1fr 1fr; }} }}
  </style>
</head>
<body>
  <div class="header">
    {logo_html}
    <div class="header-text">
      <h1>Integrity Services Scoreboards</h1>
      <div class="sub">{as_of:%B} MTD · as of {as_of:%b %d, %Y} · day {sample.day_of_month}/{sample.days_in_month} · expected {elapsed:.0f}% of month</div>
    </div>
  </div>
  <div class="accent"></div>
  <div class="grid">{''.join(cards)}</div>
  <div class="key">
    <span class="title">Key</span>
    <span class="item"><i style="background:#22c55e"></i> On pace (100%+)</span>
    <span class="item"><i style="background:#f59e0b"></i> Behind but &ge;75% pacing</span>
    <span class="item"><i style="background:#dc2626"></i> Behind (&lt;75% pacing)</span>
  </div>
  <table>
    <thead><tr><th>Metric</th><th>Actual</th><th>Goal</th><th>% of goal</th><th>Pacing %</th><th>Expected to date</th><th>Projected month</th><th>Status</th></tr></thead>
    <tbody>{''.join(table)}</tbody>
  </table>
</body>
</html>
"""
    out = ROOT / "exports" / f"mtd_meeting_{as_of.isoformat()}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
