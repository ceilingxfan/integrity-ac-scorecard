"""Roll ServiceTitan business units into company departments for the scorecard.

Department *revenue* follows ServiceTitan Business Unit Performance Total Revenue
(Completed + Non-Job + Adj by BU) — same idea as the SM dashboard total.

Job-level detail (top jobs, labor, OT proxy, sold/lead cross-credit) still comes
from Job Gross Margin completed jobs.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

DEPARTMENT_ORDER = ("Replacement", "Service", "Maintenance", "IAQ", "Sales", "Other")

SM_ROOT = Path(__file__).resolve().parents[2] / "service-manager-dashboard"
TECH_PATH = SM_ROOT / "config" / "Dim_Technician.csv"


def classify_bu(bu: str) -> tuple[str, str]:
    """Return (department, segment) from a Job Business Unit name."""
    text = " ".join(str(bu or "").strip().lower().split())
    if "sales" in text:
        dept = "Sales"
    elif "replacement" in text:
        dept = "Replacement"
    elif "iaq" in text:
        dept = "IAQ"
    elif "maintenance" in text:
        dept = "Maintenance"
    elif "service" in text:
        dept = "Service"
    else:
        dept = "Other"
    if "commercial" in text:
        segment = "Commercial"
    elif "residential" in text:
        segment = "Residential"
    else:
        segment = "Other"
    return dept, segment


def scorecard_group_to_department(group: str) -> str:
    text = " ".join(str(group or "").strip().lower().split())
    if "maintenance" in text:
        return "Maintenance"
    if "service" in text or "warranty" in text:
        return "Service"
    if "iaq" in text:
        return "IAQ"
    if "install" in text or "replacement" in text:
        return "Replacement"
    if "sales" in text:
        return "Sales"
    return ""


def load_tech_home_departments(path: Path | None = None) -> dict[str, str]:
    """Map normalized ServiceTitan tech name -> home department."""
    csv_path = path or TECH_PATH
    out: dict[str, str] = {}
    if not csv_path.exists():
        return out
    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            name = " ".join(str(row.get("ServiceTitanName") or "").strip().lower().split())
            if not name:
                continue
            dept = scorecard_group_to_department(str(row.get("ScorecardGroup") or ""))
            if dept:
                out[name] = dept
    # Install sales often appear as Sold By on replacement/IAQ jobs.
    out.setdefault("brian smith - tech", "Replacement")
    out.setdefault("justin wagner - tech", "Replacement")
    out.setdefault("brian smith", "Replacement")
    out.setdefault("justin wagner", "Replacement")
    return out


def resolve_tech_department(name: str, tech_map: dict[str, str]) -> str:
    norm = " ".join(str(name or "").strip().lower().split())
    if not norm or norm in {"nan", "none", "-", "n/a"}:
        return ""
    if norm in tech_map:
        return tech_map[norm]
    for key, dept in tech_map.items():
        if key and key in norm:
            return dept
    return ""


def is_marketed_or_blank_lead(name: str) -> bool:
    """True when Lead is blank/placeholder or Marketed Lead (no tech turnover)."""
    norm = " ".join(str(name or "").strip().lower().split())
    if not norm or norm in {"nan", "none", "-", "n/a"}:
        return True
    return "marketed" in norm


def _empty_segment() -> dict[str, Any]:
    return {
        "revenue": 0.0,
        "completed_revenue": 0.0,
        "jobs": 0,
        "total_costs": 0.0,
        "material_costs": 0.0,
        "paid_hours": 0.0,
        "worked_hours": 0.0,
    }


def _empty_dept() -> dict[str, Any]:
    return {
        "revenue": 0.0,
        "completed_revenue": 0.0,
        "adjustment_revenue": 0.0,
        "non_job_revenue": 0.0,
        "jobs": 0,
        "share_pct": 0.0,
        "avg_ticket": 0.0,
        "total_costs": 0.0,
        "material_costs": 0.0,
        "labor_cost": 0.0,
        "labor_pct_of_revenue": 0.0,
        "paid_hours": 0.0,
        "worked_hours": 0.0,
        "ot_hours_proxy": 0.0,
        "segments": {
            "Residential": _empty_segment(),
            "Commercial": _empty_segment(),
            "Other": _empty_segment(),
        },
        "business_units": {},
        "generated_for_others": [],
        "generated_elsewhere_revenue": 0.0,
        "generated_in_home_revenue": 0.0,
    }


def _as_float(value: object) -> float:
    text = str(value or "").replace("$", "").replace(",", "").strip()
    if not text or text.lower() in {"nan", "none"}:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def summarize_bup_rows(columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    """Aggregate Business Unit Performance Total Revenue by department."""
    idx = {str(c).lower().replace(" ", ""): i for i, c in enumerate(columns)}
    name_i = idx.get("name")
    tot_i = idx.get("totalrevenue")
    comp_i = idx.get("completedrevenue")
    adj_i = idx.get("adjustmentrevenue")
    jobs_i = idx.get("completedjobs")

    departments = {name: _empty_dept() for name in DEPARTMENT_ORDER}
    total_revenue = 0.0
    total_completed = 0.0
    total_jobs = 0

    for row in rows:
        name = str(row[name_i]) if name_i is not None and name_i < len(row) else ""
        if not name or name.lower() in {"total", "grand total"}:
            continue
        total_rev = _as_float(row[tot_i]) if tot_i is not None and tot_i < len(row) else 0.0
        completed = _as_float(row[comp_i]) if comp_i is not None and comp_i < len(row) else 0.0
        adj = _as_float(row[adj_i]) if adj_i is not None and adj_i < len(row) else 0.0
        jobs = int(_as_float(row[jobs_i]) if jobs_i is not None and jobs_i < len(row) else 0.0)
        non_job = round(total_rev - completed - adj, 2)
        dept, segment = classify_bu(name)
        bucket = departments.setdefault(dept, _empty_dept())
        bucket["revenue"] = float(bucket["revenue"]) + total_rev
        bucket["completed_revenue"] = float(bucket["completed_revenue"]) + completed
        bucket["adjustment_revenue"] = float(bucket["adjustment_revenue"]) + adj
        bucket["non_job_revenue"] = float(bucket["non_job_revenue"]) + non_job
        bucket["jobs"] = int(bucket["jobs"]) + jobs
        seg = bucket["segments"].setdefault(segment, _empty_segment())
        seg["revenue"] = float(seg["revenue"]) + total_rev
        seg["completed_revenue"] = float(seg["completed_revenue"]) + completed
        seg["jobs"] = int(seg["jobs"]) + jobs
        bu_bucket = bucket["business_units"].setdefault(name or "Unknown", _empty_segment())
        bu_bucket["revenue"] = float(bu_bucket["revenue"]) + total_rev
        bu_bucket["completed_revenue"] = float(bu_bucket["completed_revenue"]) + completed
        bu_bucket["jobs"] = int(bu_bucket["jobs"]) + jobs
        total_revenue += total_rev
        total_completed += completed
        total_jobs += jobs

    return {
        "source": "business unit performance total revenue",
        "total_revenue": round(total_revenue, 2),
        "total_completed_revenue": round(total_completed, 2),
        "total_jobs": total_jobs,
        "departments": departments,
    }


def _col_index(columns: list[str], candidates: set[str]) -> int | None:
    wanted = {c.replace(" ", "") for c in candidates} | set(candidates)
    for i, name in enumerate(columns):
        norm = " ".join(str(name or "").strip().lower().split())
        if norm.replace(" ", "") in wanted or norm in wanted:
            return i
    return None


def enrich_departments_from_jgm(
    departments: dict[str, Any],
    columns: list[str],
    rows: list[list[Any]],
    *,
    setter_dept_by_job: dict[str, str] | None = None,
    sold_dept_by_job: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Add labor/OT proxies, top jobs, and sold/lead cross-department credits from JGM.

    Cross-dept rule (Amblin-confirmed):
    - Replacement/IAQ landings: LeadGeneratedFromSourceTech identifies the lead.
      Tech lead → credit the department of the *setter job's business unit*
      (JPM jobGeneratedLeadSource.jobId → origin job BU), NOT Dim_Technician
      roster home and NOT the landing job's BU.
      Marketed Lead / blank lead, OR tech lead whose setter job BU is missing:
      if sold-by selling-job BU (createdFromEstimateId → estimate.jobId → origin BU)
      resolves to a *different* department than landing, credit that origin dept.
      Pure Marketed Lead with no sold-by origin → no cross credit (stays on landing).
      Unresolved tech-lead setter (and no differing sold-by origin) → unresolved
      (no roster fallback).
    - Other landings: Sold By credits the department of the *selling job's business unit*
      (createdFromEstimateId → estimate.jobId → selling job BU), NOT roster home
      and NOT the landing job's BU. Unresolved selling-job BU → no roster fallback.
    """
    rev_i = _col_index(columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    cost_i = _col_index(columns, {"total costs", "totalcosts"})
    mat_i = _col_index(
        columns,
        {
            "materialequipmentpurchaseordercosts",
            "material equipment purchase order costs",
        },
    )
    paid_i = _col_index(columns, {"total paid time", "totalpaidtime"})
    work_i = _col_index(columns, {"total worked hours", "totalworkedhours"})
    bu_i = _col_index(columns, {"job business unit", "jobbusinessunit", "business unit"})
    type_i = _col_index(columns, {"job type", "jobtype"})
    num_i = _col_index(columns, {"job number", "jobnumber"})
    sold_i = _col_index(columns, {"sold by", "soldby"})
    lead_i = _col_index(
        columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )

    setter_map = setter_dept_by_job or {}
    sold_map = sold_dept_by_job or {}
    buckets: dict[str, dict[str, Any]] = departments.get("departments") or {}
    if isinstance(buckets, list):
        # already finalized list — shouldn't happen for enrich input
        return departments

    sample_jobs: dict[str, list[dict[str, Any]]] = {name: [] for name in DEPARTMENT_ORDER}
    generated: dict[str, dict[str, float]] = {name: {} for name in DEPARTMENT_ORDER}
    marketed_lead_revenue = 0.0
    marketed_lead_jobs = 0
    marketed_by_landing: dict[str, float] = {}
    unresolved_jobs: list[dict[str, Any]] = []
    unresolved_revenue = 0.0
    unresolved_sold_jobs: list[dict[str, Any]] = []
    unresolved_sold_revenue = 0.0

    for row in rows:
        rev = _as_float(row[rev_i]) if rev_i is not None and rev_i < len(row) else 0.0
        costs = _as_float(row[cost_i]) if cost_i is not None and cost_i < len(row) else 0.0
        mats = _as_float(row[mat_i]) if mat_i is not None and mat_i < len(row) else 0.0
        paid = _as_float(row[paid_i]) if paid_i is not None and paid_i < len(row) else 0.0
        worked = _as_float(row[work_i]) if work_i is not None and work_i < len(row) else 0.0
        bu = str(row[bu_i]) if bu_i is not None and bu_i < len(row) else ""
        job_type = str(row[type_i]) if type_i is not None and type_i < len(row) else ""
        job_number = str(row[num_i]) if num_i is not None and num_i < len(row) else ""
        sold_by = str(row[sold_i]) if sold_i is not None and sold_i < len(row) else ""
        lead = str(row[lead_i]) if lead_i is not None and lead_i < len(row) else ""
        landing_dept, segment = classify_bu(bu)
        bucket = buckets.setdefault(landing_dept, _empty_dept())
        bucket["total_costs"] = float(bucket["total_costs"]) + costs
        bucket["material_costs"] = float(bucket["material_costs"]) + mats
        bucket["paid_hours"] = float(bucket["paid_hours"]) + paid
        bucket["worked_hours"] = float(bucket["worked_hours"]) + worked
        # Keep completed job counts/revenue from JGM as secondary signals when BUP missing jobs
        if not departments.get("from_bup"):
            bucket["completed_revenue"] = float(bucket.get("completed_revenue") or 0) + rev
            bucket["jobs"] = int(bucket.get("jobs") or 0) + 1
            if not float(bucket.get("revenue") or 0):
                bucket["revenue"] = float(bucket.get("revenue") or 0) + rev
        sample_jobs.setdefault(landing_dept, []).append(
            {
                "job_number": job_number,
                "job_type": job_type,
                "business_unit": bu,
                "segment": segment,
                "revenue": round(rev, 2),
            }
        )

        # Cross-department contribution (turnover / generation credit).
        source_dept = ""
        if landing_dept in {"Replacement", "IAQ"}:
            marketed_lead = is_marketed_or_blank_lead(lead)
            if not marketed_lead:
                # Tech lead: prefer setter job's BU department (not roster home).
                source_dept = setter_map.get(job_number) or ""
            if not source_dept:
                # Marketed/blank lead, or missing setter: sold-by selling-job BU
                # counts when it differs from the landing department.
                sold_dept = sold_map.get(job_number) or ""
                if sold_dept and sold_dept != landing_dept:
                    source_dept = sold_dept
                elif marketed_lead:
                    if rev > 0.01:
                        marketed_lead_revenue += rev
                        marketed_lead_jobs += 1
                        marketed_by_landing[landing_dept] = float(
                            marketed_by_landing.get(landing_dept) or 0
                        ) + rev
                    continue
                else:
                    if rev > 0.01:
                        unresolved_revenue += rev
                        unresolved_jobs.append(
                            {
                                "job_number": job_number,
                                "landing_department": landing_dept,
                                "lead": lead,
                                "revenue": round(rev, 2),
                                "reason": (
                                    "setter job BU not recovered from "
                                    "jobGeneratedLeadSource (no differing "
                                    "sold-by selling-job BU either)"
                                ),
                            }
                        )
                    continue
        else:
            # Sold By: credit selling job's BU department (not roster home).
            if is_marketed_or_blank_lead(sold_by):
                continue
            source_dept = sold_map.get(job_number) or ""
            if not source_dept:
                if rev > 0.01:
                    unresolved_sold_revenue += rev
                    unresolved_sold_jobs.append(
                        {
                            "job_number": job_number,
                            "landing_department": landing_dept,
                            "sold_by": sold_by,
                            "revenue": round(rev, 2),
                            "reason": (
                                "selling job BU not recovered from "
                                "createdFromEstimateId → estimate.jobId"
                            ),
                        }
                    )
                continue
        if source_dept and rev > 0.01:
            generated.setdefault(source_dept, {})
            generated[source_dept][landing_dept] = float(
                generated[source_dept].get(landing_dept) or 0
            ) + rev

    out_depts: list[dict[str, Any]] = []
    total_revenue = float(departments.get("total_revenue") or 0)
    if total_revenue <= 0:
        total_revenue = sum(float(b.get("revenue") or 0) for b in buckets.values())

    for name in DEPARTMENT_ORDER:
        bucket = buckets.get(name) or _empty_dept()
        revenue = round(float(bucket.get("revenue") or 0), 2)
        completed = round(float(bucket.get("completed_revenue") or 0), 2)
        jobs = int(bucket.get("jobs") or 0)
        if revenue == 0 and jobs == 0 and completed == 0 and name == "Other":
            continue
        costs = float(bucket.get("total_costs") or 0)
        mats = float(bucket.get("material_costs") or 0)
        labor = max(0.0, costs - mats)
        labor_base = completed if completed > 0.01 else revenue
        paid_h = float(bucket.get("paid_hours") or 0)
        worked_h = float(bucket.get("worked_hours") or 0)
        ot_proxy = max(0.0, paid_h - worked_h)

        segments_out = []
        for seg_name in ("Residential", "Commercial", "Other"):
            seg = (bucket.get("segments") or {}).get(seg_name) or _empty_segment()
            seg_rev = round(float(seg.get("revenue") or 0), 2)
            seg_jobs = int(seg.get("jobs") or 0)
            if seg_rev == 0 and seg_jobs == 0:
                continue
            segments_out.append(
                {
                    "name": seg_name,
                    "revenue": seg_rev,
                    "jobs": seg_jobs,
                    "avg_ticket": round(seg_rev / seg_jobs, 2) if seg_jobs else 0.0,
                }
            )

        bus_out = []
        for bu_name, bu_vals in sorted(
            (bucket.get("business_units") or {}).items(),
            key=lambda item: -float(item[1].get("revenue") or 0),
        ):
            bu_rev = round(float(bu_vals.get("revenue") or 0), 2)
            bu_jobs = int(bu_vals.get("jobs") or 0)
            bus_out.append(
                {
                    "name": bu_name,
                    "revenue": bu_rev,
                    "jobs": bu_jobs,
                    "avg_ticket": round(bu_rev / bu_jobs, 2) if bu_jobs else 0.0,
                }
            )

        gen_map = generated.get(name) or {}
        generated_for_others = []
        generated_elsewhere = 0.0
        generated_home = 0.0
        for dest, amount in sorted(gen_map.items(), key=lambda item: -item[1]):
            amt = round(float(amount), 2)
            if dest == name:
                generated_home += amt
            else:
                generated_elsewhere += amt
                generated_for_others.append({"department": dest, "revenue": amt})

        top_jobs = sorted(sample_jobs.get(name) or [], key=lambda j: -float(j["revenue"]))[:8]
        out_depts.append(
            {
                "name": name,
                "revenue": revenue,
                "completed_revenue": completed,
                "adjustment_revenue": round(float(bucket.get("adjustment_revenue") or 0), 2),
                "non_job_revenue": round(float(bucket.get("non_job_revenue") or 0), 2),
                "jobs": jobs,
                "share_pct": round((revenue / total_revenue) * 100.0, 1) if total_revenue else 0.0,
                "avg_ticket": round(revenue / jobs, 2) if jobs else 0.0,
                "total_costs": round(costs, 2),
                "material_costs": round(mats, 2),
                "labor_cost": round(labor, 2),
                "labor_pct_of_revenue": round((labor / labor_base) * 100.0, 1) if labor_base > 0.01 else 0.0,
                "paid_hours": round(paid_h, 1),
                "worked_hours": round(worked_h, 1),
                "ot_hours_proxy": round(ot_proxy, 1),
                "segments": segments_out,
                "business_units": bus_out,
                "top_jobs": top_jobs,
                "generated_for_others": generated_for_others,
                "generated_elsewhere_revenue": round(generated_elsewhere, 2),
                "generated_in_home_revenue": round(generated_home, 2),
            }
        )

    return {
        "source": departments.get("source") or "job gross margin completed revenue",
        "total_revenue": round(total_revenue, 2),
        "total_completed_revenue": round(float(departments.get("total_completed_revenue") or 0), 2),
        "total_jobs": int(departments.get("total_jobs") or sum(d["jobs"] for d in out_depts)),
        "labor_note": (
            "Labor $ = TotalCosts - Material/PO costs on completed JGM jobs. "
            "OT hrs proxy = Paid hours - Worked hours (payroll OT API not available)."
        ),
        "contribution_note": (
            "Cross-dept contribution (extra credit only - ST dept revenue stays BU Total). "
            "Replacement/IAQ: tech leads credit the setter job's business unit "
            "(JPM jobGeneratedLeadSource.jobId -> origin BU), not Dim_Technician roster home. "
            "Marketed Lead / blank lead (or missing setter) with a sold-by selling-job BU "
            "in a different department credits that origin dept "
            "(createdFromEstimateId -> estimate.jobId -> origin BU). Pure Marketed Lead with "
            "no sold-by origin stays on the landing dept with no cross credit. Other BUs: "
            "Sold By credits the selling job's business unit the same way. Unresolved "
            "setter/selling-job BU rows are reported separately (no silent roster fallback)."
        ),
        "marketed_lead_revenue": round(marketed_lead_revenue, 2),
        "marketed_lead_jobs": marketed_lead_jobs,
        "marketed_lead_by_landing": {
            k: round(v, 2) for k, v in sorted(marketed_by_landing.items())
        },
        "unresolved_lead_setter_bu": {
            "jobs": len(unresolved_jobs),
            "revenue": round(unresolved_revenue, 2),
            "detail": unresolved_jobs,
        },
        "unresolved_sold_by_setter_bu": {
            "jobs": len(unresolved_sold_jobs),
            "revenue": round(unresolved_sold_revenue, 2),
            "detail": unresolved_sold_jobs,
        },
        "departments": out_depts,
    }


def summarize_departments(
    columns: list[str],
    rows: list[list[Any]],
    *,
    revenue_index: int | None,
    bu_index: int | None,
    job_num_index: int | None = None,
    job_type_index: int | None = None,
    cost_index: int | None = None,
    material_index: int | None = None,
    paid_index: int | None = None,
    worked_index: int | None = None,
    sold_index: int | None = None,
    lead_index: int | None = None,
    setter_dept_by_job: dict[str, str] | None = None,
    sold_dept_by_job: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fallback: aggregate completed-job revenue/jobs by department from JGM only."""
    departments = {name: _empty_dept() for name in DEPARTMENT_ORDER}
    total_revenue = 0.0
    total_jobs = 0
    for row in rows:
        rev = _as_float(row[revenue_index]) if revenue_index is not None and revenue_index < len(row) else 0.0
        bu = str(row[bu_index]) if bu_index is not None and bu_index < len(row) else ""
        dept, segment = classify_bu(bu)
        bucket = departments.setdefault(dept, _empty_dept())
        bucket["revenue"] = float(bucket["revenue"]) + rev
        bucket["completed_revenue"] = float(bucket["completed_revenue"]) + rev
        bucket["jobs"] = int(bucket["jobs"]) + 1
        seg = bucket["segments"].setdefault(segment, _empty_segment())
        seg["revenue"] = float(seg["revenue"]) + rev
        seg["jobs"] = int(seg["jobs"]) + 1
        bu_bucket = bucket["business_units"].setdefault(bu or "Unknown", _empty_segment())
        bu_bucket["revenue"] = float(bu_bucket["revenue"]) + rev
        bu_bucket["jobs"] = int(bu_bucket["jobs"]) + 1
        total_revenue += rev
        total_jobs += 1
    base = {
        "source": "job gross margin completed revenue",
        "from_bup": False,
        "total_revenue": round(total_revenue, 2),
        "total_completed_revenue": round(total_revenue, 2),
        "total_jobs": total_jobs,
        "departments": departments,
    }
    return enrich_departments_from_jgm(
        base,
        columns,
        rows,
        setter_dept_by_job=setter_dept_by_job,
        sold_dept_by_job=sold_dept_by_job,
    )
