"""Integrity Services Scoreboards PDF — company page + department pages."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.enums import XPos, YPos

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kpi_dashboard.config_io import load_actuals, load_goals, metric_rows, parse_as_of  # noqa: E402
from kpi_dashboard.jobs_capacity import capacity_through, month_capacity  # noqa: E402
from kpi_dashboard.pacing import compute_pace, format_pct, format_value, pace_for_metric  # noqa: E402

LOGO = ROOT / "assets" / "integrity-logo.png"

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
MUTED = (180, 180, 180)
CARD = (18, 18, 18)
BORDER = (48, 48, 48)
RED = (220, 38, 38)
GOLD = (212, 168, 50)
GREEN = (34, 197, 94)
AMBER = (245, 158, 11)

PAGE_W = 279.4
PAGE_H = 215.9


def _bar(pdf: FPDF, x: float, y: float, w: float, fill_pct: float, marker_pct: float, rgb: tuple[int, int, int]) -> None:
    pdf.set_fill_color(40, 40, 40)
    pdf.rect(x, y, w, 5, "F")
    pdf.set_fill_color(*rgb)
    pdf.rect(x, y, max(1.5, w * min(fill_pct, 100) / 100), 5, "F")
    mx = x + w * min(marker_pct, 100) / 100
    pdf.set_fill_color(*WHITE)
    pdf.rect(mx - 0.45, y - 1, 0.9, 7, "F")


def _money(value: float) -> str:
    return format_value(value, "money")


def _pdf_text(value: str) -> str:
    """Core Helvetica is latin-1 only; normalize common unicode punctuation."""
    return (
        str(value)
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00b7", "|")
        .replace("\u2022", "*")
        .replace("\u2192", "->")
    )


def _page_shell(pdf: FPDF, as_of, subtitle: str, elapsed: float, day_of_month: int, days_in_month: int) -> None:
    pdf.add_page()
    pdf.set_fill_color(*BLACK)
    pdf.rect(0, 0, PAGE_W, PAGE_H, "F")

    if LOGO.exists():
        pdf.image(str(LOGO), x=14, y=10, h=22)
        title_x = 95
    else:
        title_x = 14
        pdf.set_xy(14, 12)
        pdf.set_font("Times", "B", 24)
        pdf.set_text_color(*WHITE)
        pdf.cell(0, 10, "Integrity Services", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_x(14)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*GOLD)
        pdf.cell(0, 5, "HEATING, COOLING & AIR QUALITY", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.set_xy(title_x, 12)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(*WHITE)
    pdf.cell(0, 8, "Integrity Services Scoreboards")
    pdf.set_xy(title_x, 21)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(*MUTED)
    pdf.cell(
        0,
        6,
        f"{subtitle}  ·  {as_of:%B} MTD  ·  as of {as_of:%b %d, %Y}  ·  "
        f"day {day_of_month}/{days_in_month}  ·  expected {elapsed*100:.0f}% of month",
    )
    pdf.set_fill_color(*RED)
    pdf.rect(14, 36, 120, 0.8, "F")
    pdf.set_fill_color(*GOLD)
    pdf.rect(134, 36, 40, 0.8, "F")


def _draw_company_page(pdf: FPDF, *, as_of, rows, sample, review_detail, jobs_cap, jobs_to_date) -> None:
    stars = review_detail.get("stars") or {}
    _page_shell(
        pdf,
        as_of,
        "Company",
        sample.elapsed_fraction,
        sample.day_of_month,
        sample.days_in_month,
    )

    n = max(1, len(rows))
    gap = 3
    start_x = 14
    card_w = (251.4 - gap * (n - 1)) / n
    y = 42
    for i, row in enumerate(rows):
        pace = pace_for_metric(row, as_of)
        goal = pace.goal
        x = start_x + i * (card_w + gap)
        no_goal = goal <= 0
        ratio = row.get("pace_basis") == "ratio" or row["key"] == "revenue_per_lead"
        if no_goal:
            rgb = MUTED
            status = "Goal TBD"
        elif ratio:
            rgb = GREEN if pace.on_pace else RED
            status = "At target" if pace.on_pace else "Below"
        elif pace.on_pace:
            rgb = GREEN
            status = "On pace"
        elif pace.pacing_pct >= 75:
            rgb = AMBER
            status = "Behind"
        else:
            rgb = RED
            status = "Behind"

        card_h = 62
        pdf.set_fill_color(*CARD)
        pdf.set_draw_color(*BORDER)
        pdf.rect(x, y, card_w, card_h, "DF")
        pdf.set_fill_color(*rgb)
        pdf.rect(x, y, 1.2, card_h, "F")

        pdf.set_xy(x + 3, y + 3)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_text_color(*MUTED)
        pdf.cell(card_w - 6, 5, row["label"].upper())
        pdf.set_xy(x + 3, y + 11)
        pdf.set_font("Helvetica", "B", 15)
        pdf.set_text_color(*WHITE)
        pdf.cell(card_w - 6, 9, format_value(row["actual"], row["unit"]))
        pdf.set_xy(x + 3, y + 21)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(*MUTED)
        if no_goal:
            pdf.cell(card_w - 6, 5, "Waiting on goal")
        else:
            pdf.cell(
                card_w - 6,
                5,
                f"Goal {format_value(goal, row['unit'])} | {format_pct(pace.pct_of_goal)}",
            )
        if no_goal:
            pdf.set_fill_color(40, 40, 40)
            pdf.rect(x + 3, y + 29, card_w - 6, 5, "F")
        else:
            _bar(pdf, x + 3, y + 29, card_w - 6, pace.pct_of_goal * 100, pace.elapsed_fraction * 100, rgb)
        pdf.set_xy(x + 3, y + 37)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*MUTED)
        pdf.cell((card_w - 6) * 0.45, 5, status)
        pdf.set_xy(x + 3 + (card_w - 6) * 0.45, y + 37)
        pdf.set_text_color(*rgb)
        pdf.set_font("Helvetica", "B", 8)
        right = "-" if no_goal else ("vs goal" if ratio else f"Pacing {format_pct(pace.pacing_pct, already_pct=True)}")
        pdf.cell((card_w - 6) * 0.55, 5, right, align="R")
        if not no_goal and not ratio:
            pdf.set_xy(x + 3, y + 43)
            pdf.set_font("Helvetica", "B", 7)
            pdf.set_text_color(*rgb)
            pdf.cell(card_w - 6, 4, f"On this pace {format_value(pace.projected, row['unit'])}", align="R")

        extra = ""
        if row["key"] == "reviews" and stars:
            five = int(stars.get("5") or 0)
            three = int(stars.get("3") or 0)
            one = int(stars.get("1") or 0)
            avg = review_detail.get("average")
            avg_s = f"{avg:.2f}" if isinstance(avg, (int, float)) else "-"
            extra = f"{five} five · {three} three · {one} one  |  avg {avg_s}"
        elif row["key"] == "total_jobs":
            extra = (
                f"Work days {jobs_to_date['working_days']}/{jobs_cap['working_days']}  |  "
                f"need {format_value(pace.expected_to_date, 'count')} to date"
            )
        elif row["key"] == "revenue_per_lead":
            extra = "All jobs except Sales"
        if extra:
            pdf.set_xy(x + 3, y + 48)
            pdf.set_font("Helvetica", "", 6)
            pdf.set_text_color(*GOLD)
            pdf.cell(card_w - 6, 5, extra)

    legend_y = 108
    pdf.set_xy(14, legend_y)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*MUTED)
    pdf.cell(18, 5, "KEY")
    legend = [
        (GREEN, "On pace (100%+)"),
        (AMBER, "Behind but >=75% pacing"),
        (RED, "Behind (<75% pacing)"),
    ]
    lx = 28
    for rgb, label in legend:
        pdf.set_fill_color(*rgb)
        pdf.rect(lx, legend_y + 1.2, 3.5, 3.5, "F")
        pdf.set_xy(lx + 5, legend_y)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*MUTED)
        pdf.cell(55, 5, label)
        lx += 62

    ty = 118
    headers = ["Metric", "Actual", "Goal", "% of goal", "Pacing %", "Expected to date", "Projected month", "Status"]
    widths = [42, 28, 28, 24, 24, 36, 36, 26]
    pdf.set_xy(14, ty)
    pdf.set_fill_color(28, 28, 28)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*GOLD)
    for h, w in zip(headers, widths):
        pdf.cell(w, 8, h, border=0, fill=True)
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*WHITE)
    for row in rows:
        pace = pace_for_metric(row, as_of)
        no_goal = pace.goal <= 0
        status = "Goal TBD" if no_goal else ("On pace" if pace.on_pace else "Behind")
        vals = [
            row["label"],
            format_value(row["actual"], row["unit"]),
            "-" if no_goal else format_value(pace.goal, row["unit"]),
            "-" if no_goal else format_pct(pace.pct_of_goal),
            "-" if no_goal else format_pct(pace.pacing_pct, already_pct=True),
            "-" if no_goal else format_value(pace.expected_to_date, row["unit"]),
            "-" if no_goal else format_value(pace.projected, row["unit"]),
            status,
        ]
        pdf.set_x(14)
        pdf.set_draw_color(*BORDER)
        for v, w in zip(vals, widths):
            pdf.cell(w, 8, str(v), border="B")
        pdf.ln()


def _active_departments(departments: dict[str, Any]) -> list[dict[str, Any]]:
    depts = list(departments.get("departments") or [])
    return [d for d in depts if float(d.get("revenue") or 0) > 0 or int(d.get("jobs") or 0) > 0]


def _draw_department_breakdown_page(pdf: FPDF, *, as_of, sample, departments: dict[str, Any]) -> None:
    _page_shell(
        pdf,
        as_of,
        "Departments",
        sample.elapsed_fraction,
        sample.day_of_month,
        sample.days_in_month,
    )
    depts = _active_departments(departments)
    total_rev = float(departments.get("total_revenue") or 0)
    total_jobs = int(departments.get("total_jobs") or 0)
    source = str(departments.get("source") or "department revenue")

    pdf.set_xy(14, 38)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(*MUTED)
    pdf.cell(
        0,
        4,
        _pdf_text(
            f"ST Business Unit Performance Total Revenue (Completed + Non-Job + Adj)  ·  "
            f"{_money(total_rev)}  ·  {total_jobs} completed jobs  ·  {source}"
        ),
    )

    if not depts:
        pdf.set_xy(14, 60)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(*WHITE)
        pdf.cell(0, 8, "No department breakdown available yet. Re-run a live pull.")
        return

    # Contribution summary on page 2 (detail stays on page 3).
    y = _draw_contribution_banner(pdf, departments, y=43)

    # Prefer operating departments on cards; keep Sales in table if present
    card_depts = [d for d in depts if str(d.get("name")) in {"Replacement", "Service", "Maintenance", "IAQ"}]
    if not card_depts:
        card_depts = depts[:4]

    n = len(card_depts)
    gap = 4
    start_x = 14
    card_w = (251.4 - gap * (n - 1)) / n
    card_h = 68
    max_share = max((float(d.get("share_pct") or 0) for d in card_depts), default=1) or 1

    for i, dept in enumerate(card_depts):
        x = start_x + i * (card_w + gap)
        share = float(dept.get("share_pct") or 0)
        revenue = float(dept.get("revenue") or 0)
        completed = float(dept.get("completed_revenue") or 0)
        non_job = float(dept.get("non_job_revenue") or 0)
        jobs = int(dept.get("jobs") or 0)
        avg = float(dept.get("avg_ticket") or 0)
        rgb = GOLD if share >= 25 else (GREEN if share >= 10 else AMBER)

        pdf.set_fill_color(*CARD)
        pdf.set_draw_color(*BORDER)
        pdf.rect(x, y, card_w, card_h, "DF")
        pdf.set_fill_color(*rgb)
        pdf.rect(x, y, 1.2, card_h, "F")

        pdf.set_xy(x + 3, y + 3)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*MUTED)
        pdf.cell(card_w - 6, 4, str(dept.get("name") or "").upper())

        pdf.set_xy(x + 3, y + 9)
        pdf.set_font("Helvetica", "B", 15)
        pdf.set_text_color(*WHITE)
        pdf.cell(card_w - 6, 8, _money(revenue))

        pdf.set_xy(x + 3, y + 18)
        pdf.set_font("Helvetica", "", 6.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(card_w - 6, 3.5, f"{share:.1f}% of dept total  ·  {jobs} jobs")

        bar_w = card_w - 6
        pdf.set_fill_color(40, 40, 40)
        pdf.rect(x + 3, y + 23, bar_w, 3.5, "F")
        pdf.set_fill_color(*rgb)
        pdf.rect(x + 3, y + 23, max(1.5, bar_w * min(share / max_share, 1.0)), 3.5, "F")

        pdf.set_xy(x + 3, y + 28)
        pdf.set_font("Helvetica", "", 6)
        pdf.set_text_color(*GOLD)
        pdf.cell(card_w - 6, 3.5, f"Completed {_money(completed)}  ·  Non-job {_money(non_job)}")

        pdf.set_xy(x + 3, y + 33)
        pdf.set_font("Helvetica", "", 6.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(card_w - 6, 3.5, f"Avg ticket {_money(avg)}")

        labor_pct = float(dept.get("labor_pct_of_revenue") or 0)
        ot_h = float(dept.get("ot_hours_proxy") or 0)
        pdf.set_xy(x + 3, y + 38)
        pdf.set_font("Helvetica", "", 6)
        pdf.set_text_color(*MUTED)
        pdf.cell(card_w - 6, 3.5, f"Labor {labor_pct:.0f}% of completed  ·  OT proxy {ot_h:.1f}h")

        seg_y = y + 44
        for seg in (dept.get("segments") or [])[:2]:
            pdf.set_xy(x + 3, seg_y)
            pdf.set_font("Helvetica", "", 6)
            pdf.set_text_color(*GOLD)
            pdf.cell(
                card_w - 6,
                3.5,
                f"{seg['name']}: {_money(float(seg['revenue']))} · {int(seg['jobs'])} jobs",
            )
            seg_y += 4

    ty = y + card_h + 6
    headers = ["Department", "Total Rev", "Completed", "Non-job", "Jobs", "Labor %", "OT hrs"]
    widths = [34, 32, 32, 28, 22, 28, 28]
    pdf.set_xy(14, ty)
    pdf.set_fill_color(28, 28, 28)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*GOLD)
    for h, w in zip(headers, widths):
        pdf.cell(w, 7, h, border=0, fill=True)
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*WHITE)
    for dept in depts:
        vals = [
            str(dept.get("name") or ""),
            _money(float(dept.get("revenue") or 0)),
            _money(float(dept.get("completed_revenue") or 0)),
            _money(float(dept.get("non_job_revenue") or 0)),
            str(int(dept.get("jobs") or 0)),
            f"{float(dept.get('labor_pct_of_revenue') or 0):.0f}%",
            f"{float(dept.get('ot_hours_proxy') or 0):.1f}",
        ]
        pdf.set_x(14)
        pdf.set_draw_color(*BORDER)
        for v, w in zip(vals, widths):
            pdf.cell(w, 7, str(v), border="B")
        pdf.ln()

    pdf.set_xy(14, 198)
    pdf.set_font("Helvetica", "", 6)
    pdf.set_text_color(*MUTED)
    notes = []
    labor = _pdf_text(str(departments.get("labor_note") or ""))
    contrib = _pdf_text(str(departments.get("contribution_note") or ""))
    if labor:
        notes.append(labor[:110])
    if contrib:
        notes.append(contrib[:160])
    if notes:
        pdf.cell(0, 3.5, "  |  ".join(notes))


def _cross_dept_flows(departments: dict[str, Any]) -> list[tuple[str, str, float]]:
    """Return (source_dept, dest_dept, revenue) sorted by revenue desc."""
    flows: list[tuple[str, str, float]] = []
    for dept in _active_departments(departments):
        src = str(dept.get("name") or "")
        if not src or src == "Sales":
            continue
        for item in dept.get("generated_for_others") or []:
            dest = str(item.get("department") or "")
            amt = float(item.get("revenue") or 0)
            if dest and amt > 0.01:
                flows.append((src, dest, amt))
    flows.sort(key=lambda item: -item[2])
    return flows


def _draw_contribution_banner(pdf: FPDF, departments: dict[str, Any], *, y: float) -> float:
    """Draw cross-dept contribution strip; return y just below the banner."""
    flows = _cross_dept_flows(departments)
    h = 20.0
    pdf.set_fill_color(*CARD)
    pdf.set_draw_color(*GOLD)
    pdf.rect(14, y, 251.4, h, "DF")
    pdf.set_xy(16, y + 1.5)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(*GOLD)
    pdf.cell(0, 4, "CROSS-DEPARTMENT REVENUE CONTRIBUTION")
    pdf.set_xy(16, y + 6)
    pdf.set_font("Helvetica", "", 6)
    pdf.set_text_color(*MUTED)
    pdf.cell(
        0,
        3.2,
        "Lead: Repl/IAQ tech leads -> setter job BU. Marketed Lead + differing "
        "sold-by origin job BU also credits. Pure Marketed (no sold-by origin) "
        "stays on landing. Extra credit - dept revenue still BU Total.",
    )
    pdf.set_xy(16, y + 11)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_text_color(*WHITE)
    chips = [f"{src} -> {dest} {_money(amt)}" for src, dest, amt in flows[:5]]
    # Always flag Service → IAQ (leave at $0 when unresolved — do not force a number).
    if not any(src == "Service" and dest == "IAQ" for src, dest, _ in flows):
        chips.append("Service -> IAQ $0")
    if chips:
        pdf.cell(0, 5, "   ·   ".join(chips))
    else:
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*MUTED)
        pdf.cell(0, 5, "No cross-department lead/sold revenue this month.")
    return y + h + 3


def _draw_department_detail_page(pdf: FPDF, *, as_of, sample, departments: dict[str, Any]) -> None:
    _page_shell(
        pdf,
        as_of,
        "Department detail",
        sample.elapsed_fraction,
        sample.day_of_month,
        sample.days_in_month,
    )
    depts = [d for d in _active_departments(departments) if str(d.get("name")) != "Sales"]
    preferred = ["Replacement", "Service", "Maintenance", "IAQ"]
    ordered = [d for name in preferred for d in depts if d.get("name") == name]
    for d in depts:
        if d not in ordered:
            ordered.append(d)
    ordered = ordered[:4]

    if not ordered:
        pdf.set_xy(14, 60)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(*WHITE)
        pdf.cell(0, 8, "No department detail available yet. Re-run a live pull.")
        return

    # Cross-department contribution banner (lead/turnover credit for Repl/IAQ).
    y = _draw_contribution_banner(pdf, departments, y=38)

    n = len(ordered)
    gap = 4
    start_x = 14
    col_w = (251.4 - gap * (n - 1)) / n
    card_h = 134

    for i, dept in enumerate(ordered):
        x = start_x + i * (col_w + gap)
        pdf.set_fill_color(*CARD)
        pdf.set_draw_color(*BORDER)
        pdf.rect(x, y, col_w, card_h, "DF")
        pdf.set_fill_color(*GOLD)
        pdf.rect(x, y, 1.2, card_h, "F")

        src_name = str(dept.get("name") or "")
        pdf.set_xy(x + 3, y + 3)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*WHITE)
        pdf.cell(col_w - 6, 5, src_name)

        pdf.set_xy(x + 3, y + 9)
        pdf.set_font("Helvetica", "", 6.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(
            col_w - 6,
            3.5,
            f"{_money(float(dept.get('revenue') or 0))} total  ·  "
            f"{_money(float(dept.get('completed_revenue') or 0))} completed",
        )

        # Cross-dept contribution first — the main ask for this page.
        others = list(dept.get("generated_for_others") or [])
        elsewhere = float(dept.get("generated_elsewhere_revenue") or 0)
        pdf.set_xy(x + 3, y + 14)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_text_color(*GOLD)
        pdf.cell(col_w - 6, 4, "CONTRIBUTED TO OTHER DEPTS")
        row_y = y + 19
        if not others:
            pdf.set_xy(x + 3, row_y)
            pdf.set_font("Helvetica", "", 6.5)
            pdf.set_text_color(*MUTED)
            pdf.cell(col_w - 6, 3.5, "None this month")
            row_y += 4.5
        else:
            pdf.set_xy(x + 3, row_y)
            pdf.set_font("Helvetica", "B", 7)
            pdf.set_text_color(*WHITE)
            pdf.cell(col_w - 6, 3.5, f"Total {_money(elsewhere)}")
            row_y += 4
            for item in others[:4]:
                dest = str(item.get("department") or "")
                amt = float(item.get("revenue") or 0)
                pdf.set_xy(x + 3, row_y)
                pdf.set_font("Helvetica", "B", 7)
                pdf.set_text_color(*WHITE)
                short = {
                    "Replacement": "Repl",
                    "Maintenance": "Maint",
                    "Service": "Svc",
                    "IAQ": "IAQ",
                }.get(src_name, src_name[:5])
                pdf.cell(col_w - 6, 3.8, f"{short} -> {dest}: {_money(amt)}")
                row_y += 4

        labor_pct = float(dept.get("labor_pct_of_revenue") or 0)
        labor_cost = float(dept.get("labor_cost") or 0)
        ot_h = float(dept.get("ot_hours_proxy") or 0)
        paid_h = float(dept.get("paid_hours") or 0)
        worked_h = float(dept.get("worked_hours") or 0)
        row_y += 1
        pdf.set_xy(x + 3, row_y)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_text_color(*GOLD)
        pdf.cell(col_w - 6, 3.5, "LABOR / OT")
        row_y += 4
        pdf.set_xy(x + 3, row_y)
        pdf.set_font("Helvetica", "", 6)
        pdf.set_text_color(*WHITE)
        pdf.cell(col_w - 6, 3.2, f"Labor {_money(labor_cost)}  ({labor_pct:.0f}% of completed)")
        row_y += 3.5
        pdf.set_xy(x + 3, row_y)
        pdf.set_font("Helvetica", "", 5.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(col_w - 6, 3, f"Paid {paid_h:.0f}h · Worked {worked_h:.0f}h · OT {ot_h:.1f}h")
        row_y += 4

        pdf.set_xy(x + 3, row_y)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_text_color(*GOLD)
        pdf.cell(col_w - 6, 3.5, "BUSINESS UNITS")
        row_y += 4
        for bu in (dept.get("business_units") or [])[:2]:
            pdf.set_xy(x + 3, row_y)
            pdf.set_font("Helvetica", "", 6)
            pdf.set_text_color(*WHITE)
            name = str(bu.get("name") or "").replace("HVAC - ", "").replace("HVAC -", "").strip()
            if len(name) > 28:
                name = name[:27] + "..."
            pdf.cell(col_w - 6, 3, name)
            row_y += 3
            pdf.set_xy(x + 3, row_y)
            pdf.set_font("Helvetica", "", 5.5)
            pdf.set_text_color(*MUTED)
            pdf.cell(
                col_w - 6,
                2.8,
                f"{_money(float(bu.get('revenue') or 0))}  ·  {int(bu.get('jobs') or 0)} jobs",
            )
            row_y += 3.5

        row_y += 0.5
        pdf.set_xy(x + 3, row_y)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_text_color(*GOLD)
        pdf.cell(col_w - 6, 3.5, "TOP COMPLETED JOBS")
        row_y += 4
        for job in (dept.get("top_jobs") or [])[:3]:
            if row_y > y + card_h - 8:
                break
            pdf.set_xy(x + 3, row_y)
            pdf.set_font("Helvetica", "B", 6)
            pdf.set_text_color(*WHITE)
            pdf.cell(col_w - 6, 3, f"#{job.get('job_number') or '-'}  {_money(float(job.get('revenue') or 0))}")
            row_y += 3
            pdf.set_xy(x + 3, row_y)
            pdf.set_font("Helvetica", "", 5.5)
            pdf.set_text_color(*MUTED)
            jt = str(job.get("job_type") or "")
            if len(jt) > 32:
                jt = jt[:31] + "..."
            pdf.cell(col_w - 6, 2.8, jt)
            row_y += 3.5

    pdf.set_xy(14, 202)
    pdf.set_font("Helvetica", "", 6)
    pdf.set_text_color(*MUTED)
    contrib = _pdf_text(str(departments.get("contribution_note") or ""))
    if contrib:
        pdf.cell(0, 3.5, contrib[:180])


def main() -> None:
    goals = load_goals()
    actuals = load_actuals()
    as_of = parse_as_of(actuals.get("as_of"))
    rows = metric_rows(goals, actuals)
    sample = compute_pace(0, 1, as_of)
    review_detail = ((actuals.get("detail") or {}).get("reviews") or {})
    jobs_cap = month_capacity(as_of.year, as_of.month)
    jobs_to_date = capacity_through(as_of)
    departments = ((actuals.get("detail") or {}).get("departments") or {})

    pdf = FPDF(orientation="L", format="Letter")
    pdf.set_auto_page_break(False)

    _draw_company_page(
        pdf,
        as_of=as_of,
        rows=rows,
        sample=sample,
        review_detail=review_detail,
        jobs_cap=jobs_cap,
        jobs_to_date=jobs_to_date,
    )
    _draw_department_breakdown_page(pdf, as_of=as_of, sample=sample, departments=departments)
    _draw_department_detail_page(pdf, as_of=as_of, sample=sample, departments=departments)

    out = ROOT / "exports" / f"mtd_meeting_{as_of.isoformat()}.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out))
    print(out)


if __name__ == "__main__":
    main()
