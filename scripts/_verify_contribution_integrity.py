"""Verify setter-job BU contribution rule — no email, no writes."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from kpi_dashboard.departments import (
    _as_float,
    _col_index,
    classify_bu,
    is_marketed_or_blank_lead,
    load_tech_home_departments,
    resolve_tech_department,
)
from kpi_dashboard.fetch_live import (
    STClient,
    fetch_jgm,
    fetch_lead_setter_departments,
)


def money(x: float) -> str:
    return f"{x:,.2f}"


def main() -> None:
    as_of = date(2026, 11, 30)
    client = STClient()
    client.authenticate()
    columns, rows = fetch_jgm(client, date(2026, 11, 1), as_of)
    setter_map = fetch_lead_setter_departments(client, columns, rows)

    rev_i = _col_index(columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    bu_i = _col_index(columns, {"job business unit", "jobbusinessunit", "business unit"})
    num_i = _col_index(columns, {"job number", "jobnumber"})
    sold_i = _col_index(columns, {"sold by", "soldby"})
    lead_i = _col_index(
        columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )
    tech_map = load_tech_home_departments()

    flows_old: dict[tuple[str, str], float] = defaultdict(float)
    flows_new: dict[tuple[str, str], float] = defaultdict(float)
    marketed_repl = 0.0
    marketed_iaq = 0.0
    unresolved = 0.0
    unresolved_jobs: list[str] = []

    for row in rows:
        bu = str(row[bu_i]) if bu_i is not None else ""
        landing, _ = classify_bu(bu)
        rev = _as_float(row[rev_i]) if rev_i is not None else 0.0
        if rev <= 0.01:
            continue
        sold = str(row[sold_i]) if sold_i is not None else ""
        lead = str(row[lead_i]) if lead_i is not None else ""
        job = str(row[num_i]) if num_i is not None else ""

        # Old roster rule (lead-first for Repl/IAQ)
        if landing in {"Replacement", "IAQ"}:
            old_src = resolve_tech_department(lead or sold, tech_map)
        else:
            old_src = resolve_tech_department(sold or lead, tech_map)
        if old_src:
            flows_old[(old_src, landing)] += rev

        # New setter-BU rule
        if landing in {"Replacement", "IAQ"}:
            if is_marketed_or_blank_lead(lead):
                if landing == "Replacement":
                    marketed_repl += rev
                else:
                    marketed_iaq += rev
                continue
            new_src = setter_map.get(job) or ""
            if not new_src:
                unresolved += rev
                unresolved_jobs.append(f"#{job} {landing} ${rev:,.2f} lead={lead}")
                continue
        else:
            source_name = sold or lead
            if is_marketed_or_blank_lead(source_name):
                continue
            new_src = resolve_tech_department(source_name, tech_map)
        if new_src:
            flows_new[(new_src, landing)] += rev

    print("=== OLD roster (lead-first Repl/IAQ) cross flows ===")
    for (s, d), a in sorted(flows_old.items(), key=lambda x: -x[1]):
        if s != d:
            print(f"  {s}->{d}: {money(a)}")
    print()
    print("=== NEW setter-job BU rule cross flows ===")
    for (s, d), a in sorted(flows_new.items(), key=lambda x: -x[1]):
        if s != d:
            print(f"  {s}->{d}: {money(a)}")
    print()
    print(f"Service->Replacement OLD: {money(flows_old.get(('Service', 'Replacement'), 0))}")
    print(f"Service->Replacement NEW: {money(flows_new.get(('Service', 'Replacement'), 0))}")
    print(f"Maint->Replacement OLD: {money(flows_old.get(('Maintenance', 'Replacement'), 0))}")
    print(f"Maint->Replacement NEW: {money(flows_new.get(('Maintenance', 'Replacement'), 0))}")
    print(f"Replacement Marketed Lead (no cross credit): {money(marketed_repl)}")
    print(f"IAQ Marketed Lead (no cross credit): {money(marketed_iaq)}")
    print(f"Unresolved lead-setter BU: {money(unresolved)}")
    for line in unresolved_jobs:
        print(f"  {line}")
    print(f"setter_map resolved: {setter_map}")


if __name__ == "__main__":
    main()
