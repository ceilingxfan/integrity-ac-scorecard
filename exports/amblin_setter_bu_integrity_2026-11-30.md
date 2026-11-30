# IS-1 cross-dept contribution — setter-job BU rule (Nov 2026)

**NO EMAIL SENT.**

## Rule (Amblin-confirmed)
1. **Marketed Lead** (or blank lead): stays on landing dept — no cross-dept credit.
2. **Tech lead** on Replacement/IAQ: credit department of the **setter job’s business unit** via `jobGeneratedLeadSource.jobId` → origin job BU → `classify_bu`. Not Dim_Technician roster home. Not landing BU.
3. If setter BU cannot be recovered: report as **unresolved** — no silent roster fallback.

## Corrected Nov cross-dept flows
| Flow | Prior (roster) | New (setter BU) |
|------|----------------|-----------------|
| Service → Replacement | $22,800 | **$9,800** (Austin Baker #85354314; setter BU Residential Service) |
| Maintenance → Replacement | $19,613 | **$32,613** (Jacob Hanson #85288514 $19,613 + Ken Wilburn #68505429 $13,000; Ken’s setter BU was Commercial Maintenance, not Service roster) |
| Service → IAQ | $2,100 | **$0** (Eddie Glenn #85165574 unresolved — `jobGeneratedLeadSource.jobId` null) |
| Service → Maintenance | $2,745 | $2,745 (other-BU Sold By roster path unchanged) |
| Maintenance → Service | $4,654.75 | $4,654.75 |
| Replacement → Service | $1,955.98 | $1,955.98 |

## Marketed Lead (unassigned to another dept)
- **Replacement Marketed Lead: $137,362.20** (10 jobs) — confirmed left on Replacement, no cross credit
- IAQ Marketed Lead: $39,048.83 (10 jobs)
- Combined Repl/IAQ marketed: $176,411.03

## Unresolved lead-setter BU
- 1 job / **$2,100.00**: IAQ #85165574, Lead=Eddie Glenn — employeeId present, origin jobId missing

## Goals
December `goals.json` verified: **524678 / 32 / 18 / 33 / 552 / 1000**

## Code
- `kpi_dashboard/departments.py` — setter-BU enrichment + contribution_note
- `kpi_dashboard/fetch_live.py` — `fetch_lead_setter_departments` via JPM
- Rebuild: `scripts/_rebuild_nov_contribution_no_email.py` (no email)
