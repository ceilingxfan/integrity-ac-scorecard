"""Verify LeadGeneratedFromSourceTech contribution — no email, no writes."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from kpi_dashboard.departments import (
    _as_float,
    _col_index,
    classify_bu,
    load_tech_home_departments,
    resolve_tech_department,
)
from kpi_dashboard.fetch_live import STClient, fetch_jgm


def money(x: float) -> str:
    return f"{x:,.2f}"


def main() -> None:
    as_of = date(2026, 11, 30)
    client = STClient()
    client.authenticate()
    columns, rows = fetch_jgm(client, date(2026, 11, 1), as_of)

    rev_i = _col_index(columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    bu_i = _col_index(columns, {"job business unit", "jobbusinessunit", "business unit"})
    sold_i = _col_index(columns, {"sold by", "soldby"})
    lead_i = _col_index(
        columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )
    tech_map = load_tech_home_departments()

    old_svc_repl = 0.0
    new_svc_repl = 0.0
    marketed_lead_repl = 0.0
    unassigned_repl_new = 0.0
    lead_name_totals: dict[str, float] = defaultdict(float)
    lead_dept_totals: dict[str, float] = defaultdict(float)

    for row in rows:
        bu = str(row[bu_i]) if bu_i is not None else ""
        landing, _ = classify_bu(bu)
        rev = _as_float(row[rev_i]) if rev_i is not None else 0.0
        if rev <= 0.01:
            continue
        sold = str(row[sold_i]) if sold_i is not None else ""
        lead = str(row[lead_i]) if lead_i is not None else ""

        if landing == "Replacement":
            lead_norm = " ".join(lead.strip().lower().split())
            lead_name_totals[lead_norm or "(blank)"] += rev
            ld = resolve_tech_department(lead, tech_map) or "(unassigned)"
            lead_dept_totals[ld] += rev
            if "marketed" in lead_norm:
                marketed_lead_repl += rev
            if not resolve_tech_department(lead or sold, tech_map):
                unassigned_repl_new += rev

        old_src = resolve_tech_department(sold or lead, tech_map)
        if old_src == "Service" and landing == "Replacement":
            old_svc_repl += rev

        if landing in {"Replacement", "IAQ"}:
            new_src = resolve_tech_department(lead or sold, tech_map)
        else:
            new_src = resolve_tech_department(sold or lead, tech_map)
        if new_src == "Service" and landing == "Replacement":
            new_svc_repl += rev

    print("OLD sold_else_lead Service->Replacement:", money(old_svc_repl))
    print("NEW lead_for_repl_iaq Service->Replacement:", money(new_svc_repl))
    print("Replacement Lead=Marketed Lead revenue:", money(marketed_lead_repl))
    print(
        "Replacement unassigned under NEW (lead|sold not on roster):",
        money(unassigned_repl_new),
    )
    print()
    print("Replacement by lead dept:")
    for k, v in sorted(lead_dept_totals.items(), key=lambda x: -x[1]):
        print(f"  {k}: {money(v)}")
    print()
    print("Top Replacement lead names:")
    for k, v in sorted(lead_name_totals.items(), key=lambda x: -x[1])[:15]:
        mapped = resolve_tech_department(k, tech_map) or "(unassigned)"
        print(f"  {k!r} -> {mapped}: {money(v)}")


if __name__ == "__main__":
    main()
