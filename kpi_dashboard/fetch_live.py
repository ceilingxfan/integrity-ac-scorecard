"""Pull company MTD KPIs from ServiceTitan without pandas."""

from __future__ import annotations

import csv
import json
import os
import time
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

SM_ROOT = Path(__file__).resolve().parents[2] / "service-manager-dashboard"
AUTH_URL = "https://auth.servicetitan.io/connect/token"
BASE_URL = "https://api.servicetitan.io"

REVENUE_KEYS = {
    "jobs total revenue",
    "jobstotalrevenue",
    "total revenue",
    "totalrevenue",
}
JOB_TYPE_KEYS = {"job type", "jobtype"}
BU_KEYS = {"business unit", "businessunit", "job business unit", "jobbusinessunit"}
JOB_NUM_KEYS = {"job number", "jobnumber"}


def _norm(value: object) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _as_float(value: object) -> float:
    text = str(value or "").replace("$", "").replace(",", "").strip()
    if not text or text.lower() in {"nan", "none"}:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _load_env() -> None:
    load_dotenv(SM_ROOT / ".env", override=False)


class STClient:
    def __init__(self) -> None:
        _load_env()
        missing = [
            k
            for k in (
                "SERVICETITAN_CLIENT_ID",
                "SERVICETITAN_CLIENT_SECRET",
                "SERVICETITAN_TENANT_ID",
                "SERVICETITAN_APP_KEY",
            )
            if not os.getenv(k)
        ]
        if missing:
            raise EnvironmentError(f"Missing ServiceTitan env vars: {', '.join(missing)}")
        self.tenant = os.environ["SERVICETITAN_TENANT_ID"]
        self.app_key = os.environ["SERVICETITAN_APP_KEY"]
        self._client_id = os.environ["SERVICETITAN_CLIENT_ID"]
        self._client_secret = os.environ["SERVICETITAN_CLIENT_SECRET"]
        self._token: str | None = None

    def authenticate(self) -> None:
        response = requests.post(
            AUTH_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            },
            timeout=30,
        )
        response.raise_for_status()
        self._token = response.json()["access_token"]

    @property
    def headers(self) -> dict[str, str]:
        if not self._token:
            self.authenticate()
        return {
            "Authorization": f"Bearer {self._token}",
            "ST-App-Key": self.app_key,
        }

    def _url(self, path: str) -> str:
        return f"{BASE_URL}/{path.format(tenant=self.tenant)}"

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = requests.get(self._url(path), headers=self.headers, params=params or {}, timeout=60)
        response.raise_for_status()
        return response.json()

    def get_raw(self, path: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
        response = requests.get(self._url(path), headers=self.headers, params=params or {}, timeout=60)
        try:
            body: Any = response.json()
        except Exception:
            body = response.text
        return response.status_code, body

    def post(self, path: str, body: dict[str, Any], params: dict[str, Any] | None = None) -> requests.Response:
        return requests.post(
            self._url(path),
            headers=self.headers,
            params=params or {},
            json=body,
            timeout=180,
        )

    def get_paginated(self, path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = dict(params or {})
        params.setdefault("pageSize", 200)
        params.setdefault("page", 1)
        items: list[dict[str, Any]] = []
        while True:
            payload = self.get(path, params)
            items.extend(payload.get("data") or [])
            if not payload.get("hasMore"):
                break
            params["page"] = int(params["page"]) + 1
        return items


def _report_rows(payload: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    fields = payload.get("fields") or []
    columns = [f.get("name") or f.get("label") or "" for f in fields]
    data = payload.get("data") or []
    if data and isinstance(data[0], dict):
        if not columns:
            columns = list(data[0].keys())
        rows = [[row.get(c) for c in columns] for row in data]
    else:
        rows = [list(r) for r in data if isinstance(r, (list, tuple))]
    return columns, rows


def fetch_report(
    client: STClient,
    category: str,
    report_id: str,
    parameters: list[dict[str, str]],
) -> tuple[list[str], list[list[Any]]]:
    page = 1
    columns: list[str] = []
    all_rows: list[list[Any]] = []
    while True:
        payload = None
        for attempt in range(1, 4):
            response = client.post(
                f"reporting/v2/tenant/{{tenant}}/report-category/{category}/reports/{report_id}/data",
                {"parameters": parameters},
                {"page": page, "pageSize": 1000},
            )
            if response.status_code == 429 and attempt < 3:
                time.sleep(65)
                continue
            response.raise_for_status()
            payload = response.json()
            break
        if payload is None:
            raise RuntimeError(f"Report {report_id} failed")
        cols, rows = _report_rows(payload)
        if not columns:
            columns = cols
        all_rows.extend(rows)
        if not payload.get("hasMore"):
            break
        page += 1
        time.sleep(65)
    return columns, all_rows


def fetch_jgm(client: STClient, start: date, end: date) -> tuple[list[str], list[list[Any]]]:
    cfg_path = SM_ROOT / "config" / "st_reports.json"
    reports = json.loads(cfg_path.read_text(encoding="utf-8"))
    jgm = reports["reports"]["job_gross_margin"]
    params_map = jgm.get("parameters") or {}
    parameters = [
        {"name": params_map.get("from", "From"), "value": start.isoformat()},
        {"name": params_map.get("to", "To"), "value": end.isoformat()},
    ]
    parameters.extend(params_map.get("extra") or [])
    return fetch_report(client, jgm["category"], str(jgm["report_id"]), parameters)


def fetch_business_unit_performance(
    client: STClient, start: date, end: date
) -> tuple[list[str], list[list[Any]]]:
    """ServiceTitan Business Unit Performance — Total Revenue by BU (Completed+Non-Job+Adj)."""
    return fetch_report(
        client,
        "operations",
        "15718325",
        [
            {"name": "From", "value": start.isoformat()},
            {"name": "To", "value": end.isoformat()},
        ],
    )


def fetch_ar_outstanding(client: STClient, as_of: date) -> dict[str, Any]:
    """Open AR from ServiceTitan AR Report (26534665), FilterStatus N = Pending/Posted/Exported.

    Matches the accounting AR report in ST (~$29k), not AR Transactions (384), which
    ages differently and runs higher.
    """
    columns, rows = fetch_report(
        client,
        "accounting",
        "26534665",
        [
            {"name": "From", "value": as_of.isoformat()},
            {"name": "FilterStatus", "value": "N"},
        ],
    )
    idx = {c.lower(): i for i, c in enumerate(columns)}
    bal_i = idx.get("balance")
    days_i = idx.get("numberofdaysoutstanding")
    type_i = idx.get("transactiontype")
    aging = {"current": 0.0, "1-30": 0.0, "31-60": 0.0, "61-90": 0.0, "90+": 0.0}
    by_type: dict[str, float] = {}
    outstanding = 0.0
    for row in rows:
        bal = _as_float(row[bal_i]) if bal_i is not None and bal_i < len(row) else 0.0
        outstanding += bal
        days = _as_float(row[days_i]) if days_i is not None and days_i < len(row) else 0.0
        if days <= 0:
            aging["current"] += bal
        elif days <= 30:
            aging["1-30"] += bal
        elif days <= 60:
            aging["31-60"] += bal
        elif days <= 90:
            aging["61-90"] += bal
        else:
            aging["90+"] += bal
        t = str(row[type_i]) if type_i is not None and type_i < len(row) else ""
        by_type[t] = by_type.get(t, 0.0) + bal
    return {
        "ok": True,
        "outstanding": round(outstanding, 2),
        "aging": {k: round(v, 2) for k, v in aging.items()},
        "by_type": {k: round(v, 2) for k, v in by_type.items()},
        "rows": len(rows),
        "source": "reporting AR Report 26534665 (FilterStatus N)",
    }


def load_tech_job_exclusions() -> dict[str, set[tuple[str, str]]]:
    """Install, sales, and IAQ job types are not part of the tech completed-job count."""
    path = SM_ROOT / "config" / "Dim_JobTypeMapping.csv"
    install: set[tuple[str, str]] = set()
    sales: set[tuple[str, str]] = set()
    iaq: set[tuple[str, str]] = set()
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            key = (_norm(row.get("BusinessUnit")), _norm(row.get("JobType")))
            department = _norm(row.get("ScorecardDepartment"))
            if str(row.get("ExcludeAsInstallReplacement") or "").strip().upper() == "TRUE":
                install.add(key)
            if str(row.get("ExcludeAsSales") or "").strip().upper() == "TRUE":
                sales.add(key)
            if department == "iaq" or "iaq" in _norm(row.get("BusinessUnit")):
                iaq.add(key)
    return {"install": install, "sales": sales, "iaq": iaq}


def _is_sales_department(bu: str) -> bool:
    """Every job in the Sales business unit is left out of revenue per lead."""
    return _norm(bu).endswith("sales")


def _tech_job_skip_reason(bu: str, job_type: str, exclusions: dict[str, set[tuple[str, str]]]) -> str:
    key = (_norm(bu), _norm(job_type))
    bu_norm = _norm(bu)
    if key in exclusions["sales"] or bu_norm.endswith("sales"):
        return "sales"
    if key in exclusions["install"]:
        return "install"
    if key in exclusions["iaq"] or "iaq" in bu_norm:
        return "iaq"
    return ""


def load_replacement_keys() -> set[tuple[str, str]]:
    path = SM_ROOT / "config" / "Dim_JobTypeMapping.csv"
    keys: set[tuple[str, str]] = set()
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if str(row.get("IncludeInReplacementSold") or "").strip().upper() == "TRUE":
                keys.add((_norm(row.get("BusinessUnit")), _norm(row.get("JobType"))))
    return keys


def _is_paid_add_on_replacement(job_type: str, bu: str) -> bool:
    """Minisplits and special-project installs count when they have dollars."""
    jt = job_type.lower()
    if "replacement" not in bu.lower():
        return False
    if "minisplit" in jt:
        return True
    if "special project install" in jt:
        return True
    return False


def _sold_by_install_sales(sold_by: str) -> bool:
    """Install volume is only Brian or Justin."""
    name = sold_by.lower()
    return "brian" in name or "justin" in name


def _is_replacement_volume_job(
    *,
    bu: str,
    job_type: str,
    job_rev: float,
    sold_by: str,
    repl_keys: set[tuple[str, str]],
) -> tuple[bool, str]:
    if not _sold_by_install_sales(sold_by):
        return False, ""
    flagged = (_norm(bu), _norm(job_type)) in repl_keys
    paid_addon = _is_paid_add_on_replacement(job_type, bu) and job_rev > 0.01
    if flagged:
        return True, "Equipment install"
    if paid_addon:
        return True, "Paid minisplit / special project"
    return False, ""


def _col_index(columns: list[str], candidates: set[str]) -> int | None:
    for i, name in enumerate(columns):
        if _norm(name).replace(" ", "") in {c.replace(" ", "") for c in candidates} or _norm(name) in candidates:
            return i
    return None


def summarize_jgm(columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    rev_i = _col_index(columns, REVENUE_KEYS)
    type_i = _col_index(columns, JOB_TYPE_KEYS)
    bu_i = _col_index(columns, BU_KEYS)
    num_i = _col_index(columns, JOB_NUM_KEYS)
    sold_i = _col_index(columns, {"sold by", "soldby"})
    repl_keys = load_replacement_keys()
    exclusions = load_tech_job_exclusions()
    revenue = 0.0
    membership_sale = 0
    tech_jobs = 0
    excluded_install = 0
    excluded_sales = 0
    excluded_iaq = 0
    sales_bu_jobs = 0
    repl_ids: set[str] = set()
    repl_revenue_by_job: dict[str, float] = {}
    equipment_ids: set[str] = set()
    paid_addon_ids: set[str] = set()
    for row in rows:
        job_rev = _as_float(row[rev_i]) if rev_i is not None and rev_i < len(row) else 0.0
        revenue += job_rev
        job_type = str(row[type_i]) if type_i is not None and type_i < len(row) else ""
        bu = str(row[bu_i]) if bu_i is not None and bu_i < len(row) else ""
        sold_by = str(row[sold_i]) if sold_i is not None and sold_i < len(row) else ""
        if "membership sale" in job_type.lower():
            membership_sale += 1
        if _is_sales_department(bu):
            sales_bu_jobs += 1
        skip = _tech_job_skip_reason(bu, job_type, exclusions)
        if skip == "install":
            excluded_install += 1
        elif skip == "sales":
            excluded_sales += 1
        elif skip == "iaq":
            excluded_iaq += 1
        else:
            tech_jobs += 1
        job_id = str(row[num_i]) if num_i is not None and num_i < len(row) else ""
        counts, kind = _is_replacement_volume_job(
            bu=bu,
            job_type=job_type,
            job_rev=job_rev,
            sold_by=sold_by,
            repl_keys=repl_keys,
        )
        if counts:
            key = job_id or f"row-{len(repl_ids)}"
            repl_ids.add(key)
            repl_revenue_by_job[key] = repl_revenue_by_job.get(key, 0.0) + job_rev
            if kind == "Equipment install":
                equipment_ids.add(key)
            else:
                paid_addon_ids.add(key)
    return {
        "revenue": round(revenue, 2),
        "jgm_jobs": len(rows),
        "tech_jobs": tech_jobs,
        "excluded_install_jobs": excluded_install,
        "excluded_sales_jobs": excluded_sales,
        "excluded_iaq_jobs": excluded_iaq,
        "sales_bu_jobs": sales_bu_jobs,
        "lead_jobs": len(rows) - sales_bu_jobs,
        "replacement_jobs": len(repl_ids),
        "replacement_revenue": round(sum(repl_revenue_by_job.values()), 2),
        "replacement_equipment": len(equipment_ids),
        "replacement_paid_addons": len(paid_addon_ids),
        "membership_sale_jobs": membership_sale,
        "columns": columns,
    }


def fetch_business_unit_name_map(client: STClient) -> dict[int, str]:
    """Map ServiceTitan businessUnitId → display name for classify_bu."""
    rows = client.get_paginated(
        "settings/v2/tenant/{tenant}/business-units",
        {"pageSize": 200},
    )
    out: dict[int, str] = {}
    for row in rows:
        bu_id = row.get("id")
        if bu_id is None:
            continue
        out[int(bu_id)] = str(row.get("name") or "")
    return out


def get_job_by_number(client: STClient, job_number: str) -> dict[str, Any] | None:
    number = str(job_number or "").strip()
    if not number or number.lower() == "nan":
        return None
    rows = client.get_paginated(
        "jpm/v2/tenant/{tenant}/jobs",
        {"number": number, "pageSize": 5},
    )
    if not rows:
        return None
    for row in rows:
        if str(row.get("jobNumber") or "") == number:
            return row
    return rows[0]


def fetch_lead_setter_departments(
    client: STClient,
    jgm_columns: list[str],
    jgm_rows: list[list[Any]],
) -> dict[str, str]:
    """Map landing job number → setter-job department via jobGeneratedLeadSource.

    Only resolves Replacement/IAQ rows with a non-Marketed tech lead. Jobs whose
    origin jobId is missing are omitted (enrich reports them as unresolved).
    """
    from kpi_dashboard.departments import (
        _as_float,
        _col_index,
        classify_bu,
        is_marketed_or_blank_lead,
    )

    rev_i = _col_index(jgm_columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    bu_i = _col_index(jgm_columns, {"job business unit", "jobbusinessunit", "business unit"})
    num_i = _col_index(jgm_columns, {"job number", "jobnumber"})
    lead_i = _col_index(
        jgm_columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )
    if num_i is None or bu_i is None or lead_i is None:
        return {}

    need: list[str] = []
    for row in jgm_rows:
        bu = str(row[bu_i]) if bu_i < len(row) else ""
        landing, _ = classify_bu(bu)
        if landing not in {"Replacement", "IAQ"}:
            continue
        rev = _as_float(row[rev_i]) if rev_i is not None and rev_i < len(row) else 0.0
        if rev <= 0.01:
            continue
        lead = str(row[lead_i]) if lead_i < len(row) else ""
        if is_marketed_or_blank_lead(lead):
            continue
        job_number = str(row[num_i]) if num_i < len(row) else ""
        if job_number:
            need.append(job_number)
    if not need:
        return {}

    bu_map = fetch_business_unit_name_map(client)
    setter_dept_by_job: dict[str, str] = {}
    for job_number in need:
        landing = get_job_by_number(client, job_number)
        if not landing:
            continue
        lead_src = landing.get("jobGeneratedLeadSource") or {}
        origin_id = lead_src.get("jobId")
        if not origin_id:
            continue
        try:
            origin = client.get(f"jpm/v2/tenant/{{tenant}}/jobs/{int(origin_id)}")
        except Exception:  # noqa: BLE001
            continue
        bu_id = origin.get("businessUnitId")
        bu_name = bu_map.get(int(bu_id or 0), "")
        if not bu_name:
            continue
        dept, _ = classify_bu(bu_name)
        if dept:
            setter_dept_by_job[job_number] = dept
    return setter_dept_by_job


def fetch_sold_by_departments(
    client: STClient,
    jgm_columns: list[str],
    jgm_rows: list[list[Any]],
) -> dict[str, str]:
    """Map landing job number → selling-job department via createdFromEstimateId.

    Resolves:
    - Non-Replacement/IAQ rows with a non-blank Sold By (primary Sold By path).
    - Replacement/IAQ rows that are Marketed Lead / blank lead, or any
      Replacement/IAQ row with a non-blank Sold By (fallback when setter BU is
      missing). Path: landing → createdFromEstimateId → estimate.jobId →
      selling job BU → classify_bu. Jobs whose selling job BU cannot be
      recovered are omitted (enrich reports them as unresolved / marketed).
    """
    from kpi_dashboard.departments import (
        _as_float,
        _col_index,
        classify_bu,
        is_marketed_or_blank_lead,
    )

    rev_i = _col_index(jgm_columns, {"total revenue", "totalrevenue", "jobs total revenue"})
    bu_i = _col_index(jgm_columns, {"job business unit", "jobbusinessunit", "business unit"})
    num_i = _col_index(jgm_columns, {"job number", "jobnumber"})
    sold_i = _col_index(jgm_columns, {"sold by", "soldby"})
    lead_i = _col_index(
        jgm_columns,
        {"lead generated from source tech", "leadgeneratedfromsourcetech"},
    )
    if num_i is None or bu_i is None or sold_i is None:
        return {}

    need: list[str] = []
    for row in jgm_rows:
        bu = str(row[bu_i]) if bu_i < len(row) else ""
        landing, _ = classify_bu(bu)
        rev = _as_float(row[rev_i]) if rev_i is not None and rev_i < len(row) else 0.0
        if rev <= 0.01:
            continue
        sold_by = str(row[sold_i]) if sold_i < len(row) else ""
        lead = str(row[lead_i]) if lead_i is not None and lead_i < len(row) else ""
        if landing in {"Replacement", "IAQ"}:
            # Marketed/blank lead always needs sold-by origin; tech leads with a
            # Sold By also resolve so enrich can fall back if setter BU is missing.
            if not is_marketed_or_blank_lead(lead) and is_marketed_or_blank_lead(sold_by):
                continue
        elif is_marketed_or_blank_lead(sold_by):
            continue
        job_number = str(row[num_i]) if num_i < len(row) else ""
        if job_number:
            need.append(job_number)
    if not need:
        return {}

    bu_map = fetch_business_unit_name_map(client)
    sold_dept_by_job: dict[str, str] = {}
    for job_number in need:
        landing = get_job_by_number(client, job_number)
        if not landing:
            continue
        est_id = landing.get("createdFromEstimateId")
        if not est_id:
            continue
        status, estimate = client.get_raw(
            f"sales/v2/tenant/{{tenant}}/estimates/{int(est_id)}"
        )
        if status != 200 or not isinstance(estimate, dict):
            continue
        origin_id = estimate.get("jobId")
        if not origin_id:
            # Fall back to estimate BU when selling job id is missing.
            bu_name = str(estimate.get("businessUnitName") or "")
            if not bu_name:
                bu_name = bu_map.get(int(estimate.get("businessUnitId") or 0), "")
            dept, _ = classify_bu(bu_name)
            if dept:
                sold_dept_by_job[job_number] = dept
            continue
        try:
            origin = client.get(f"jpm/v2/tenant/{{tenant}}/jobs/{int(origin_id)}")
        except Exception:  # noqa: BLE001
            continue
        bu_id = origin.get("businessUnitId")
        bu_name = bu_map.get(int(bu_id or 0), "")
        if not bu_name:
            bu_name = str(estimate.get("businessUnitName") or "")
        if not bu_name:
            continue
        dept, _ = classify_bu(bu_name)
        if dept:
            sold_dept_by_job[job_number] = dept
    return sold_dept_by_job


def build_department_summary(
    jgm_columns: list[str],
    jgm_rows: list[list[Any]],
    bup_columns: list[str] | None = None,
    bup_rows: list[list[Any]] | None = None,
    *,
    client: STClient | None = None,
    setter_dept_by_job: dict[str, str] | None = None,
    sold_dept_by_job: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Prefer BUP Total Revenue for department dollars; enrich with JGM labor/OT/credits."""
    from kpi_dashboard.departments import enrich_departments_from_jgm, summarize_bup_rows, summarize_departments

    setter_map = setter_dept_by_job
    sold_map = sold_dept_by_job
    if client is not None:
        if setter_map is None:
            setter_map = fetch_lead_setter_departments(client, jgm_columns, jgm_rows)
        if sold_map is None:
            sold_map = fetch_sold_by_departments(client, jgm_columns, jgm_rows)

    if bup_columns is not None and bup_rows is not None:
        base = summarize_bup_rows(bup_columns, bup_rows)
        base["from_bup"] = True
        return enrich_departments_from_jgm(
            base,
            jgm_columns,
            jgm_rows,
            setter_dept_by_job=setter_map,
            sold_dept_by_job=sold_map,
        )
    rev_i = _col_index(jgm_columns, REVENUE_KEYS)
    bu_i = _col_index(jgm_columns, BU_KEYS)
    num_i = _col_index(jgm_columns, JOB_NUM_KEYS)
    type_i = _col_index(jgm_columns, JOB_TYPE_KEYS)
    return summarize_departments(
        jgm_columns,
        jgm_rows,
        revenue_index=rev_i,
        bu_index=bu_i,
        job_num_index=num_i,
        job_type_index=type_i,
        setter_dept_by_job=setter_map,
        sold_dept_by_job=sold_map,
    )


def list_replacement_jobs(columns: list[str], rows: list[list[Any]]) -> list[dict[str, Any]]:
    rev_i = _col_index(columns, REVENUE_KEYS)
    type_i = _col_index(columns, JOB_TYPE_KEYS)
    bu_i = _col_index(columns, BU_KEYS)
    num_i = _col_index(columns, JOB_NUM_KEYS)
    tech_i = _col_index(columns, {"primary technician", "primarytechnician"})
    sold_i = _col_index(columns, {"sold by", "soldby"})
    repl_keys = load_replacement_keys()
    listed: list[dict[str, Any]] = []
    for row in rows:
        job_rev = _as_float(row[rev_i]) if rev_i is not None and rev_i < len(row) else 0.0
        job_type = str(row[type_i]) if type_i is not None and type_i < len(row) else ""
        bu = str(row[bu_i]) if bu_i is not None and bu_i < len(row) else ""
        sold_by = str(row[sold_i]) if sold_i is not None and sold_i < len(row) else ""
        counts, kind = _is_replacement_volume_job(
            bu=bu,
            job_type=job_type,
            job_rev=job_rev,
            sold_by=sold_by,
            repl_keys=repl_keys,
        )
        if not counts:
            continue
        listed.append(
            {
                "job_number": str(row[num_i]) if num_i is not None and num_i < len(row) else "",
                "job_type": job_type,
                "business_unit": bu,
                "revenue": round(job_rev, 2),
                "category": kind,
                "primary_tech": str(row[tech_i]) if tech_i is not None and tech_i < len(row) else "",
                "sold_by": sold_by,
            }
        )
    listed.sort(key=lambda r: (-r["revenue"], r["job_number"]))
    return listed


def fetch_memberships_sold(client: STClient, start: date, end: date) -> dict[str, Any]:
    start_dt = datetime.combine(start, dt_time.min, tzinfo=timezone.utc)
    before = datetime.combine(end + timedelta(days=1), dt_time.min, tzinfo=timezone.utc)
    params = {
        "createdOnOrAfter": start_dt.isoformat().replace("+00:00", "Z"),
        "createdBefore": before.isoformat().replace("+00:00", "Z"),
        "pageSize": 200,
    }
    paths = (
        "memberships/v2/tenant/{tenant}/customer-memberships",
        "memberships/v2/tenant/{tenant}/memberships",
    )
    last_error = ""
    for path in paths:
        status, body = client.get_raw(path, {"pageSize": 1, "page": 1})
        if status != 200:
            title = ""
            if isinstance(body, dict):
                title = str(body.get("title") or body.get("message") or "")
            last_error = f"{path} HTTP {status} {title}".strip()
            continue
        rows = client.get_paginated(path, params)
        activeish = [
            r
            for r in rows
            if str(r.get("status") or "").lower() not in {"canceled", "cancelled", "expired"}
        ]
        return {"ok": True, "count": len(rows), "activeish": len(activeish), "source": path}
    return {"ok": False, "count": 0, "activeish": 0, "error": last_error}


def fetch_reviews(client: STClient, start: date, end: date) -> dict[str, Any]:
    paths = (
        "marketing/v2/tenant/{tenant}/reviews",
        "marketing/v2/tenant/{tenant}/reputation/reviews",
        "crm/v2/tenant/{tenant}/reviews",
    )
    last_error = ""
    for path in paths:
        status, body = client.get_raw(path, {"pageSize": 1, "page": 1})
        if status != 200:
            title = ""
            if isinstance(body, dict):
                title = str(body.get("title") or body.get("message") or "")
            last_error = f"{path} HTTP {status} {title}".strip()
            continue
        rows = client.get_paginated(path, {"pageSize": 200})
        in_month = 0
        for row in rows:
            raw = row.get("createdOn") or row.get("reviewedOn") or row.get("date")
            if not raw:
                continue
            text = str(raw)
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            try:
                day = datetime.fromisoformat(text).date()
            except ValueError:
                continue
            if start <= day <= end:
                in_month += 1
        return {"ok": True, "count": in_month, "total_returned": len(rows), "source": path}
    return {"ok": False, "count": 0, "error": last_error}


def pull_mtd(as_of: date | None = None) -> dict[str, Any]:
    as_of = as_of or date.today()
    start = as_of.replace(day=1)
    client = STClient()
    client.authenticate()
    columns, rows = fetch_jgm(client, start, as_of)
    jgm = summarize_jgm(columns, rows)
    try:
        bup_cols, bup_rows = fetch_business_unit_performance(client, start, as_of)
        departments = build_department_summary(
            columns, rows, bup_cols, bup_rows, client=client
        )
    except Exception as exc:  # noqa: BLE001
        departments = build_department_summary(columns, rows, client=client)
        departments["bup_error"] = str(exc)[:240]
    memberships = fetch_memberships_sold(client, start, as_of)
    reviews = fetch_reviews(client, start, as_of)
    from kpi_dashboard.jobs_capacity import capacity_through, month_capacity

    memberships_sold = int(memberships["count"]) if memberships.get("ok") else int(jgm["membership_sale_jobs"])
    jobs_goal = month_capacity(as_of.year, as_of.month)
    jobs_to_date = capacity_through(as_of)
    return {
        "as_of": as_of.isoformat(),
        "period_start": start.isoformat(),
        "metrics": {
            "revenue_mtd": jgm["revenue"],
            "memberships_sold": memberships_sold,
            "reviews": int(reviews.get("count") or 0),
            "replacement_volume": int(jgm["replacement_jobs"]),
            "total_jobs": int(jgm["tech_jobs"]),
            "lead_jobs": int(jgm["lead_jobs"]),
        },
        "detail": {
            "jgm_jobs": jgm["jgm_jobs"],
            "tech_jobs": jgm["tech_jobs"],
            "excluded_install_jobs": jgm["excluded_install_jobs"],
            "excluded_sales_jobs": jgm["excluded_sales_jobs"],
            "excluded_iaq_jobs": jgm["excluded_iaq_jobs"],
            "sales_bu_jobs": jgm["sales_bu_jobs"],
            "lead_jobs": jgm["lead_jobs"],
            "membership_sale_jobs": jgm["membership_sale_jobs"],
            "replacement_jobs": jgm["replacement_jobs"],
            "replacement_revenue": jgm["replacement_revenue"],
            "replacement_equipment": jgm.get("replacement_equipment", 0),
            "replacement_paid_addons": jgm.get("replacement_paid_addons", 0),
            "departments": departments,
            "jgm_columns": jgm["columns"],
            "memberships_api": {k: v for k, v in memberships.items()},
            "reviews": reviews,
            "jobs_capacity": {
                "month": jobs_goal,
                "to_date": jobs_to_date,
            },
        },
        "notes": (
            "Company Revenue = Job Gross Margin completed-job total. "
            "Department pages use ServiceTitan Business Unit Performance Total Revenue "
            "(Completed + Non-Job + Adj by BU), which is what ST shows for departments. "
            "Replacement jobs = Brian/Justin equipment / paid minisplit / special project. "
            "Memberships = customer memberships created MTD, else Membership Sale jobs. "
            "Total Jobs = completed jobs excluding install, sales, and IAQ job types, "
            "vs weekday tech capacity (Jacob+Bo @3; Austin/JT/Tony/RJ/Eddie @4; "
            "Mon/Tue/Thu/Fri 26, Wed 22 for weekend-tech day off; weekends 0; holidays excluded). "
            "Revenue per lead = company revenue divided by every completed job except the Sales business unit. "
            "Reviews = Google Business Profile MTD when connected, else manual."
        ),
    }
