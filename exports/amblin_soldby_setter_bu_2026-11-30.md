# IS-1 cross-dept contribution — Sold By + lead setter-job BU (Nov 2026)

**NO EMAIL SENT.**

## Rules (Amblin-confirmed)
1. **Marketed Lead** (or blank lead) on Replacement/IAQ: stays on landing dept — no cross-dept credit (~$137k Repl Marketed Lead unassigned).
2. **Tech lead** on Replacement/IAQ: credit department of the **setter job’s business unit** via `jobGeneratedLeadSource.jobId` → origin job BU → `classify_bu`. Not roster home. Not landing BU.
3. **Sold By** on other BUs: credit department of the **selling job’s business unit** via `createdFromEstimateId` → estimate.`jobId` → selling job BU. Not roster home. Not landing BU.
4. Unresolved setter/selling-job BU: report separately — no silent roster fallback.

## Final Nov cross-dept flows
| Flow | Amount |
|------|--------|
| Service → Replacement | **$9,800.00** |
| Service → Maintenance | **$2,745.00** |
| Maintenance → Replacement | **$32,613.00** |
| Maintenance → Service | **$12,239.13** |
| Service → IAQ | **$0** (flagged — leave at $0; Amblin looking into unresolved Eddie Glenn #85165574) |

Notable vs prior roster Sold By path:
- Replacement → Service **$1,955.98 removed** (#85346374 Brian Smith roster said Replacement; selling job BU was Commercial Service → in-home Service).
- Maintenance → Service rose to **$12,239.13** (selling-job BU credits Maintenance for Sold By work roster had under-attributed).

## Marketed Lead (unassigned to another dept)
- **Replacement Marketed Lead: $137,362.20**
- IAQ Marketed Lead: $39,048.83
- Combined Repl/IAQ marketed: $176,411.03

## Unresolved
- Lead-setter BU: 1 job / **$2,100.00** — IAQ #85165574 Lead=Eddie Glenn
- Sold-By selling-job BU: **0**

## Goals
December `goals.json` verified: **524678 / 32 / 18 / 33 / 552 / 1000**

## Code
- `kpi_dashboard/departments.py` — lead setter-BU + Sold By selling-job BU
- `kpi_dashboard/fetch_live.py` — `fetch_lead_setter_departments` + `fetch_sold_by_departments`
- Rebuild: `scripts/_rebuild_nov_contribution_no_email.py` then `scripts/write_meeting_pdf.py` (no email)
