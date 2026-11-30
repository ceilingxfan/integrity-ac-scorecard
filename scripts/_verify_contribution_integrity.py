"""Verify combined setter/seller-job BU contribution rule — no email, no writes."""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kpi_dashboard.departments import (  # noqa: E402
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
    fetch_sold_by_departments,
)


def money(x: float) -> str:
    return f"{x:,.2f}"


def main() -> None:
    as_of = date(2026, 11, 30)
    client = STClient()
    client.authenticate()
    columns, rows = fetch_jgm(client, date(2026, 11, 1), as_of)
    setter_map = fetch_lead_setter_departments(client, columns, rows)
    sold_map = fetch_sold_by_departments(client, columns, rows)

    rev_i = _col_index(columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    bu_i = _col_index(columns, {"job business unit", "jobbusinessunit", "business unit"})
    num_i = _col_index(columns, {"job number", "jobnumber"})
    sold_i = _col_index(columns, {"sold by", "soldby"})
    lead_i = _col_index(
        columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )
    tech_map = load_tech_home_departments()

    # Before: roster (lead-first Repl/IAQ, else Sold By else lead)
    flows_roster: dict[tuple[str, str], float] = defaultdict(float)
    # Mid: lead setter-BU for Repl/IAQ, Sold By still roster for other BUs
    flows_lead_only: dict[tuple[str, str], float] = defaultdict(float)
    # After: lead setter-BU + Sold By seller-job BU
    flows_combined: dict[tuple[str, str], float] = defaultdict(float)
    marketed_repl = 0.0
    marketed_iaq = 0.0
    unresolved_lead = 0.0
    unresolved_sold = 0.0
    unresolved_lead_jobs: list[str] = []
    unresolved_sold_jobs: list[str] = []

    for row in rows:
        bu = str(row[bu_i]) if bu_i is not None else ""
        landing, _ = classify_bu(bu)
        rev = _as_float(row[rev_i]) if rev_i is not None else 0.0
        if rev <= 0.01:
            continue
        sold = str(row[sold_i]) if sold_i is not None else ""
        lead = str(row[lead_i]) if lead_i is not None else ""
        job = str(row[num_i]) if num_i is not None else ""

        # --- roster (before) ---
        if landing in {"Replacement", "IAQ"}:
            old_src = resolve_tech_department(lead or sold, tech_map)
        else:
            old_src = resolve_tech_department(sold or lead, tech_map)
        if old_src:
            flows_roster[(old_src, landing)] += rev

        # --- lead-only setter BU (mid) ---
        if landing in {"Replacement", "IAQ"}:
            if is_marketed_or_blank_lead(lead):
                if landing == "Replacement":
                    marketed_repl += rev
                else:
                    marketed_iaq += rev
                mid_src = ""
            else:
                mid_src = setter_map.get(job) or ""
                if not mid_src:
                    unresolved_lead += rev
                    unresolved_lead_jobs.append(
                        f"#{job} {landing} ${rev:,.2f} lead={lead}"
                    )
        else:
            source_name = sold or lead
            if is_marketed_or_blank_lead(source_name):
                mid_src = ""
            else:
                mid_src = resolve_tech_department(source_name, tech_map)
        if mid_src:
            flows_lead_only[(mid_src, landing)] += rev

        # --- combined setter + seller BU (after) ---
        if landing in {"Replacement", "IAQ"}:
            if is_marketed_or_blank_lead(lead):
                continue
            new_src = setter_map.get(job) or ""
            if not new_src:
                continue
        else:
            if is_marketed_or_blank_lead(sold):
                continue
            new_src = sold_map.get(job) or ""
            if not new_src:
                unresolved_sold += rev
                unresolved_sold_jobs.append(
                    f"#{job} {landing} ${rev:,.2f} sold_by={sold}"
                )
                continue
        if new_src:
            flows_combined[(new_src, landing)] += rev

    def print_cross(label: str, flows: dict[tuple[str, str], float]) -> None:
        print(f"=== {label} ===")
        for (s, d), a in sorted(flows.items(), key=lambda x: (-x[1], x[0], x[1])):
            if s != d:
                print(f"  {s}->{d}: {money(a)}")
        print()

    print_cross("BEFORE roster (lead-first Repl/IAQ)", flows_roster)
    print_cross("MID lead-setter BU + Sold By roster", flows_lead_only)
    print_cross("AFTER combined setter + seller job BU", flows_combined)

    keys = sorted(
        {
            k
            for flows in (flows_roster, flows_lead_only, flows_combined)
            for k in flows
            if k[0] != k[1]
        },
        key=lambda k: -(
            max(
                flows_roster.get(k, 0),
                flows_lead_only.get(k, 0),
                flows_combined.get(k, 0),
            )
        ),
    )
    print("=== TABLE before roster | mid lead-only | after combined ===")
    for s, d in keys:
        print(
            f"  {s} → {d}: "
            f"{money(flows_roster.get((s, d), 0))} | "
            f"{money(flows_lead_only.get((s, d), 0))} | "
            f"{money(flows_combined.get((s, d), 0))}"
        )
    print()
    print(f"Replacement Marketed Lead (no cross credit): {money(marketed_repl)}")
    print(f"IAQ Marketed Lead (no cross credit): {money(marketed_iaq)}")
    print(f"Unresolved lead-setter BU: {money(unresolved_lead)}")
    for line in unresolved_lead_jobs:
        print(f"  {line}")
    print(f"Unresolved Sold-By selling-job BU: {money(unresolved_sold)}")
    for line in unresolved_sold_jobs:
        print(f"  {line}")
    print(f"setter_map resolved: {setter_map}")
    print(f"sold_map size: {len(sold_map)}")


if __name__ == "__main__":
    main()
