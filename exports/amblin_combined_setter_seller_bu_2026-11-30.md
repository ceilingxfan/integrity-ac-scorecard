# IS-1 cross-dept contribution — combined setter/seller job BU (Nov 2026)

**NO EMAIL SENT.**

## Rule (Amblin-confirmed)
1. **Lead** (Replacement/IAQ tech lead): credit department of the **setter job’s business unit** via `jobGeneratedLeadSource.jobId` → origin job BU → `classify_bu`. Not Dim_Technician roster home. Not landing BU.
2. **Sold By** (other landings): credit department of the **selling job’s business unit** via `createdFromEstimateId` → estimate `jobId` → selling job BU → `classify_bu`. Not seller tech roster home. Not landing BU.
3. If **no other department is attached** (Marketed Lead, empty, same dept as landing): stays regular revenue on the landing department — no cross-dept contribution.
4. Unresolved setter/selling-job BU: reported separately — no silent roster fallback.

## Corrected Nov cross-dept flows

| Flow | Before (roster) | Mid (lead setter BU only) | After (combined setter + seller BU) |
|------|-----------------|---------------------------|-------------------------------------|
| Maintenance → Replacement | $19,613 | $32,613 | **$32,613** |
| Service → Replacement | $22,800 | $9,800 | **$9,800** |
| Maintenance → Service | $4,654.75 | $4,654.75 | **$12,239.13** |
| Service → Maintenance | $2,745 | $2,745 | **$2,745** |
| Service → IAQ | $2,100 | $0 | **$0** (flagged — leave at $0; Amblin looking into #85165574) |
| Replacement → Service | $1,955.98 | $1,955.98 | **$0** |

### Notable Sold By deltas (mid → after)
- **Replacement → Service $1,955.98 → $0**: #85346374 SoldBy=Brian Smith; selling job BU was Commercial Service (same as landing) — no cross credit.
- **Maintenance → Service $4,654.75 → $12,239.13**: Service landings whose Sold By roster said Service, but selling job BU was Maintenance.

## Marketed Lead (unassigned to another dept)
- **Replacement Marketed Lead: $137,362.20** (left on Replacement — no cross credit)
- IAQ Marketed Lead: $39,048.83
- Combined Repl/IAQ marketed: $176,411.03

## Unresolved
- Lead-setter BU: 1 job / **$2,100.00** — IAQ #85165574, Lead=Eddie Glenn (`jobGeneratedLeadSource.jobId` null)
- Sold-By selling-job BU: **0** jobs / $0.00

## Goals
December `goals.json` verified: **524678 / 32 / 18 / 33 / 552 / 1000**

## Code
- `kpi_dashboard/departments.py` — combined setter + seller BU enrichment
- `kpi_dashboard/fetch_live.py` — `fetch_lead_setter_departments` + `fetch_sold_by_departments`
- Rebuild: `scripts/_rebuild_nov_contribution_no_email.py` (no email)
