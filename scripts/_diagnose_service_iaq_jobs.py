"""Diagnose why specific IAQ jobs missed Service→IAQ cross-dept contribution.

NO EMAIL. NO BOARD WRITES. Read-only ST API + JGM lookup.
"""

from __future__ import annotations

import json
import sys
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
    fetch_business_unit_name_map,
    fetch_jgm,
    get_job_by_number,
)

JOBS = ["85395788", "85502418"]


def main() -> None:
    client = STClient()
    client.authenticate()
    bu_map = fetch_business_unit_name_map(client)

    # JGM Nov rows for revenue / lead / sold-by labels
    columns, rows = fetch_jgm(client, date(2026, 11, 1), date(2026, 11, 30))
    rev_i = _col_index(columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    bu_i = _col_index(columns, {"job business unit", "jobbusinessunit", "business unit"})
    num_i = _col_index(columns, {"job number", "jobnumber"})
    sold_i = _col_index(columns, {"sold by", "soldby"})
    lead_i = _col_index(
        columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )
    type_i = _col_index(columns, {"job type", "jobtype"})

    jgm_by_num: dict[str, dict] = {}
    for row in rows:
        job = str(row[num_i]) if num_i is not None and num_i < len(row) else ""
        if job not in JOBS:
            continue
        jgm_by_num[job] = {
            "revenue": _as_float(row[rev_i]) if rev_i is not None else 0.0,
            "business_unit": str(row[bu_i]) if bu_i is not None else "",
            "sold_by": str(row[sold_i]) if sold_i is not None else "",
            "lead": str(row[lead_i]) if lead_i is not None else "",
            "job_type": str(row[type_i]) if type_i is not None else "",
        }

    results = []
    for job_number in JOBS:
        print(f"\n{'='*72}\nJOB {job_number}\n{'='*72}")
        landing = get_job_by_number(client, job_number)
        jgm = jgm_by_num.get(job_number)

        if not landing:
            print("  ERROR: landing job not found in JPM")
            results.append({"job": job_number, "error": "not found"})
            continue

        landing_bu_id = landing.get("businessUnitId")
        landing_bu = bu_map.get(int(landing_bu_id or 0), "")
        if not landing_bu and jgm:
            landing_bu = jgm.get("business_unit") or ""
        landing_dept, landing_seg = classify_bu(landing_bu)

        print(f"  Landing jobNumber: {landing.get('jobNumber')}")
        print(f"  Landing id:        {landing.get('id')}")
        print(f"  Landing BU id:     {landing_bu_id} → {landing_bu!r}")
        print(f"  Landing dept:      {landing_dept} / {landing_seg}")
        print(f"  Job status:        {landing.get('jobStatus')}")
        print(f"  completedOn:       {landing.get('completedOn')}")
        print(f"  jobTypeId:         {landing.get('jobTypeId')}")

        lead_jgm = (jgm or {}).get("lead") or ""
        sold_jgm = (jgm or {}).get("sold_by") or ""
        rev = (jgm or {}).get("revenue")
        print(f"  JGM present:       {jgm is not None}")
        if jgm:
            print(f"  JGM BU:            {jgm.get('business_unit')!r}")
            print(f"  JGM job type:      {jgm.get('job_type')!r}")
            print(f"  JGM revenue:       ${rev:,.2f}" if rev is not None else "  JGM revenue: n/a")
            print(f"  JGM Lead:          {lead_jgm!r}")
            print(f"  JGM Sold By:       {sold_jgm!r}")
            print(f"  Lead marketed/blank? {is_marketed_or_blank_lead(lead_jgm)}")

        # --- Lead setter path (used for Replacement/IAQ landings) ---
        lead_src = landing.get("jobGeneratedLeadSource") or {}
        print(f"\n  jobGeneratedLeadSource: {json.dumps(lead_src, default=str)}")
        origin_job_id = lead_src.get("jobId")
        setter_info: dict = {
            "jobGeneratedLeadSource": lead_src,
            "origin_job_id": origin_job_id,
        }
        if origin_job_id:
            try:
                origin = client.get(f"jpm/v2/tenant/{{tenant}}/jobs/{int(origin_job_id)}")
            except Exception as exc:  # noqa: BLE001
                print(f"  Setter origin job fetch FAILED: {exc}")
                setter_info["error"] = str(exc)
                origin = None
            if origin:
                o_bu_id = origin.get("businessUnitId")
                o_bu = bu_map.get(int(o_bu_id or 0), "")
                o_dept, o_seg = classify_bu(o_bu)
                setter_info.update(
                    {
                        "origin_job_number": origin.get("jobNumber"),
                        "origin_bu_id": o_bu_id,
                        "origin_bu": o_bu,
                        "origin_dept": o_dept,
                        "origin_segment": o_seg,
                        "origin_status": origin.get("jobStatus"),
                    }
                )
                print(f"  Setter origin job#:  {origin.get('jobNumber')}")
                print(f"  Setter origin BU:    {o_bu_id} → {o_bu!r} → dept={o_dept}")
        else:
            print("  Setter origin jobId: MISSING (null/absent)")

        # --- Sold-by estimate path (used for non-Repl/IAQ; still report for completeness) ---
        est_id = landing.get("createdFromEstimateId")
        print(f"\n  createdFromEstimateId: {est_id}")
        sold_info: dict = {"createdFromEstimateId": est_id}
        if est_id:
            status, estimate = client.get_raw(
                f"sales/v2/tenant/{{tenant}}/estimates/{int(est_id)}"
            )
            sold_info["estimate_http_status"] = status
            if status == 200 and isinstance(estimate, dict):
                e_job_id = estimate.get("jobId")
                e_bu_name = str(estimate.get("businessUnitName") or "")
                e_bu_id = estimate.get("businessUnitId")
                if not e_bu_name:
                    e_bu_name = bu_map.get(int(e_bu_id or 0), "")
                sold_info.update(
                    {
                        "estimate_id": estimate.get("id"),
                        "estimate_name": estimate.get("name"),
                        "estimate_jobId": e_job_id,
                        "estimate_bu": e_bu_name,
                        "estimate_bu_id": e_bu_id,
                        "estimate_status": estimate.get("status"),
                        "estimate_total": estimate.get("total"),
                    }
                )
                print(f"  Estimate name:       {estimate.get('name')!r}")
                print(f"  Estimate jobId:      {e_job_id}")
                print(f"  Estimate BU:         {e_bu_id} → {e_bu_name!r}")
                if e_job_id:
                    try:
                        sell = client.get(
                            f"jpm/v2/tenant/{{tenant}}/jobs/{int(e_job_id)}"
                        )
                    except Exception as exc:  # noqa: BLE001
                        print(f"  Selling job fetch FAILED: {exc}")
                        sell = None
                        sold_info["selling_job_error"] = str(exc)
                    if sell:
                        s_bu_id = sell.get("businessUnitId")
                        s_bu = bu_map.get(int(s_bu_id or 0), "")
                        s_dept, s_seg = classify_bu(s_bu)
                        sold_info.update(
                            {
                                "selling_job_number": sell.get("jobNumber"),
                                "selling_bu_id": s_bu_id,
                                "selling_bu": s_bu,
                                "selling_dept": s_dept,
                                "selling_segment": s_seg,
                            }
                        )
                        print(
                            f"  Selling origin job#: {sell.get('jobNumber')} "
                            f"BU={s_bu!r} dept={s_dept}"
                        )
                else:
                    e_dept, _ = classify_bu(e_bu_name)
                    sold_info["estimate_bu_dept"] = e_dept
                    print(f"  Estimate has no jobId; estimate BU dept={e_dept}")
            else:
                print(f"  Estimate fetch failed: HTTP {status}")
                sold_info["estimate_body"] = estimate
        else:
            print("  createdFromEstimateId: MISSING")

        # --- Rule diagnosis for IAQ landing ---
        print("\n  RULE DIAGNOSIS (IAQ landing → Lead setter path):")
        fail_reasons = []
        if landing_dept != "IAQ":
            fail_reasons.append(
                f"Landing dept is {landing_dept!r}, not IAQ — unexpected for this request"
            )
        if is_marketed_or_blank_lead(lead_jgm):
            fail_reasons.append(
                f"Lead is marketed/blank ({lead_jgm!r}) → no cross credit by rule"
            )
        setter_dept = setter_info.get("origin_dept") or ""
        if not origin_job_id:
            fail_reasons.append(
                "jobGeneratedLeadSource.jobId is null/missing → setter BU unrecovered → unresolved, no cross credit"
            )
        elif not setter_dept:
            fail_reasons.append(
                "Origin jobId present but BU/dept could not be classified → unresolved"
            )
        elif setter_dept == landing_dept:
            fail_reasons.append(
                f"Setter dept ({setter_dept}) SAME as landing ({landing_dept}) → no cross-dept credit"
            )
        elif setter_dept != "Service":
            fail_reasons.append(
                f"Setter dept is {setter_dept!r}, not Service — would credit {setter_dept}→{landing_dept}, not Service→IAQ"
            )
        else:
            # Would succeed under current rule
            fail_reasons.append(
                "WOULD PASS: setter dept Service ≠ landing IAQ — should appear on board. Investigate build pipeline."
            )

        for r in fail_reasons:
            print(f"    → {r}")

        results.append(
            {
                "job": job_number,
                "landing_bu": landing_bu,
                "landing_dept": landing_dept,
                "jgm": jgm,
                "setter": setter_info,
                "sold_by_path": sold_info,
                "fail_reasons": fail_reasons,
            }
        )

    out = ROOT / "exports" / "amblin_diagnose_85395788_85502418.json"
    out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
