# Contribution integrity report — Nov 30, 2026

**For Amblin · no email sent by this verification pass**

## Service → Replacement

| Method | Amount |
|--------|--------|
| Before (Sold By, else lead) | **$1,653.00** |
| After (`LeadGeneratedFromSourceTech` for Replacement/IAQ, else Sold By) | **$22,800.00** |

`config/actuals.json` and `config/actuals_2026-11.json` already store Service → Replacement at **$22,800.00**.

## Marketed Lead (Replacement) — unassigned

| Item | Amount |
|------|--------|
| Replacement jobs with Lead = Marketed Lead | **$137,362.20** |
| Attributed to roster techs? | **No — left unassigned** |

`resolve_tech_department("Marketed Lead")` returns empty (not on Dim_Technician roster), so this revenue does not credit Service, Maintenance, or Replacement home departments.

## December 2026 goals status

`config/goals.json` matches `config/goals_2026-12.json`:

- revenue_mtd **524678**
- memberships_sold **32**
- reviews **18**
- replacement_volume **33**
- total_jobs **552**
- revenue_per_lead **1000**

Christmas **2026-12-25** present in `config/holidays.json`.

## Email

**No email sent** by this integrity verification. All send scripts skipped.
