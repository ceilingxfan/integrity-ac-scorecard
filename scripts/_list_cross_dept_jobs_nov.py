"""Job-level Nov cross-dept contribution breakdown for Amblin. NO EMAIL."""

from __future__ import annotations

import json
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
)
from kpi_dashboard.fetch_live import (  # noqa: E402
    STClient,
    fetch_jgm,
    fetch_lead_setter_departments,
    fetch_sold_by_departments,
    get_job_by_number,
)

AS_OF = date(2026, 11, 30)
EXPECTED = {
    ("Maintenance", "Replacement"): 32613.0,
    ("Maintenance", "Service"): 12239.13,
    ("Service", "Replacement"): 9800.0,
    ("Service", "Maintenance"): 2745.0,
    ("Service", "IAQ"): 0.0,
}


def money(x: float) -> str:
    return f"${x:,.2f}"


def _strip_html(text: str) -> str:
    import re

    cleaned = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(cleaned.split())


def customer_label(client: STClient, job_number: str, job_type: str, bu: str) -> str:
    """Prefer CRM customer name; else job type / cleaned summary / BU label."""
    job = get_job_by_number(client, job_number)
    if job:
        name = (
            str(job.get("customerName") or "").strip()
            or str((job.get("customer") or {}).get("name") or "").strip()
        )
        if name:
            return name[:60]
        cust_id = job.get("customerId")
        if cust_id:
            try:
                cust = client.get(f"crm/v2/tenant/{{tenant}}/customers/{int(cust_id)}")
                cname = str(cust.get("name") or "").strip()
                if cname:
                    return cname[:60]
            except Exception:  # noqa: BLE001
                pass
        loc = str(job.get("locationName") or "").strip()
        if loc:
            return loc[:60]
    jt = " ".join(str(job_type or "").split())
    if jt:
        return jt[:50]
    if job:
        summary = _strip_html(str(job.get("summary") or ""))
        if summary:
            return summary[:50]
    return classify_bu(bu)[0] or "Unknown"


def main() -> None:
    print(f"Pulling Nov JGM through {AS_OF} + setter/seller maps...")
    client = STClient()
    client.authenticate()
    columns, rows = fetch_jgm(client, date(2026, 11, 1), AS_OF)
    setter_map = fetch_lead_setter_departments(client, columns, rows)
    sold_map = fetch_sold_by_departments(client, columns, rows)

    rev_i = _col_index(columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    bu_i = _col_index(columns, {"job business unit", "jobbusinessunit", "business unit"})
    type_i = _col_index(columns, {"job type", "jobtype"})
    num_i = _col_index(columns, {"job number", "jobnumber"})
    sold_i = _col_index(columns, {"sold by", "soldby"})
    lead_i = _col_index(
        columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )

    jobs_by_flow: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for row in rows:
        bu = str(row[bu_i]) if bu_i is not None else ""
        landing, _ = classify_bu(bu)
        rev = _as_float(row[rev_i]) if rev_i is not None else 0.0
        if rev <= 0.01:
            continue
        sold = str(row[sold_i]) if sold_i is not None else ""
        lead = str(row[lead_i]) if lead_i is not None else ""
        job = str(row[num_i]) if num_i is not None else ""
        job_type = str(row[type_i]) if type_i is not None else ""

        if landing in {"Replacement", "IAQ"}:
            if is_marketed_or_blank_lead(lead):
                continue
            source = setter_map.get(job) or ""
            if not source:
                continue
            credit_via = "lead setter job"
        else:
            if is_marketed_or_blank_lead(sold):
                continue
            source = sold_map.get(job) or ""
            if not source:
                continue
            credit_via = "sold-by selling job"

        if not source or source == landing:
            continue

        jobs_by_flow[(source, landing)].append(
            {
                "job_number": job,
                "job_type": job_type,
                "business_unit": bu.strip(),
                "revenue": round(rev, 2),
                "source": source,
                "landing": landing,
                "credit_via": credit_via,
                "lead": lead,
                "sold_by": sold,
            }
        )

    # Attach customer labels (API calls only for cross-dept jobs).
    for flow_jobs in jobs_by_flow.values():
        for item in flow_jobs:
            item["label"] = customer_label(
                client, item["job_number"], item["job_type"], item["business_unit"]
            )

    # Sort each group by revenue desc.
    for key in jobs_by_flow:
        jobs_by_flow[key].sort(key=lambda j: -float(j["revenue"]))

    order = [
        ("Maintenance", "Replacement"),
        ("Maintenance", "Service"),
        ("Service", "Replacement"),
        ("Service", "Maintenance"),
        ("Service", "IAQ"),
    ]

    lines: list[str] = []
    lines.append("# Nov 2026 cross-dept contribution — job-level breakdown")
    lines.append("")
    lines.append(f"**As of:** {AS_OF.isoformat()} · JGM completed jobs · NO EMAIL")
    lines.append("")
    lines.append("## Rule")
    lines.append(
        "- Replacement/IAQ: credit **lead setter job BU** "
        "(`jobGeneratedLeadSource.jobId` → origin BU)"
    )
    lines.append(
        "- Other landings: credit **sold-by selling job BU** "
        "(`createdFromEstimateId` → estimate.jobId → origin BU)"
    )
    lines.append("- Marketed Lead / same-dept / unresolved: not listed")
    lines.append("- Service → IAQ: empty (do not invent)")
    lines.append("")

    for src, dest in order:
        expected = EXPECTED.get((src, dest), 0.0)
        items = jobs_by_flow.get((src, dest), [])
        total = round(sum(float(j["revenue"]) for j in items), 2)
        delta = round(total - expected, 2)
        lines.append(f"## {src} → {dest}")
        lines.append("")
        lines.append(
            f"**Board total:** {money(expected)} · **Job sum:** {money(total)} "
            f"· **Δ:** {money(delta)} · **{len(items)} job(s)**"
        )
        lines.append("")
        if not items:
            lines.append("_Empty — no jobs credited._")
            lines.append("")
            continue
        lines.append("| Job # | Customer / label | Amount | Credit via |")
        lines.append("|-------|------------------|--------|------------|")
        for j in items:
            lines.append(
                f"| {j['job_number']} | {j['label']} | {money(j['revenue'])} | "
                f"{j['credit_via']} |"
            )
        lines.append("")

    # Any other cross-dept flows not in the board list
    extras = sorted(
        (k for k in jobs_by_flow if k not in EXPECTED),
        key=lambda k: -sum(float(j["revenue"]) for j in jobs_by_flow[k]),
    )
    if extras:
        lines.append("## Other cross-dept flows (not on requested board list)")
        lines.append("")
        for src, dest in extras:
            items = jobs_by_flow[(src, dest)]
            total = round(sum(float(j["revenue"]) for j in items), 2)
            lines.append(f"### {src} → {dest} — {money(total)} ({len(items)} jobs)")
            lines.append("")
            for j in items:
                lines.append(
                    f"- #{j['job_number']} · {j['label']} · {money(j['revenue'])} · "
                    f"{j['credit_via']}"
                )
            lines.append("")

    # Verification
    lines.append("## Sum verification")
    lines.append("")
    all_ok = True
    for src, dest in order:
        expected = EXPECTED[(src, dest)]
        total = round(
            sum(float(j["revenue"]) for j in jobs_by_flow.get((src, dest), [])), 2
        )
        ok = abs(total - expected) < 0.02
        all_ok = all_ok and ok
        mark = "OK" if ok else "MISMATCH"
        lines.append(f"- {src} → {dest}: {money(total)} vs board {money(expected)} [{mark}]")
    lines.append("")
    lines.append(f"**Overall:** {'MATCH' if all_ok else 'CHECK MISMATCHES'}")
    lines.append("")

    text = "\n".join(lines)
    out = ROOT / "exports" / "amblin_cross_dept_jobs_2026-11-30.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nWrote {out}")

    # Machine-readable copy for follow-ups
    payload = {
        "as_of": AS_OF.isoformat(),
        "flows": {
            f"{s}->{d}": jobs_by_flow.get((s, d), []) for s, d in order
        },
        "extras": {f"{s}->{d}": jobs_by_flow[s, d] for s, d in extras},
        "sums_match": all_ok,
    }
    json_out = ROOT / "exports" / "amblin_cross_dept_jobs_2026-11-30.json"
    json_out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {json_out}")


if __name__ == "__main__":
    main()
