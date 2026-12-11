# Brief for Claude Code: theft and custody panels on /charges

Stan has approved adding the Ministry of Justice (MoJ) as a second data source and three new panels on the /charges page. Panel 3 (an out of court "what if" calculator) is deferred; do not build it.

House rules as before: UK English, sentence case subheadings, no em dashes, deslopped prose, WCAG 2.1 AA, no ranking or composite score, nothing that states or implies that diversion reduces reoffending. Open a pull request; do not merge.

## 1. Data: add the MoJ series to the ETL

Stan holds copies of these files on his own computer; they are not in the repository. gov.uk and assets.publishing.service.gov.uk are blocked from the Claude Code container, so work the way the Home Office source already does:

- Extend `etl/fetch.py` so the `etl-refresh` workflow (which runs on GitHub Actions and can reach gov.uk) downloads the MoJ files. Record each in the manifest with URL, publication date, file name and sha256.
- Extend `etl/make_fixtures.py` with synthetic MoJ fixtures so the `Checks` workflow builds without gov.uk, as it does now.
- Put the reconciliation targets below in `etl/reconciliation.yml` (or a sibling file) so `validate.py` checks them against the real files in the refresh run. The pull request will therefore prove the code against fixtures only; the real-data check happens when Stan runs the refresh with workflow_dispatch after merge, and must stop that refresh on any mismatch.
- Do not invent fixture values that could be mistaken for real figures: keep fixtures obviously synthetic, as the existing ones are.

| Series | Publication | Use |
| --- | --- | --- |
| Theft and shoplifting: proceeded against, convicted, sentenced, immediate custody, custody of 12 months or less, by sex and age group | Criminal Justice Statistics Quarterly: June 2026 (22 Oct 2026), "Data behind interactive tools: Outcomes by Offence June 2026 (csv)" | Use the CSV, not the Excel tool: the Excel tool keeps its data in a Power Pivot model |
| Remand admissions by remand type, sex and offence group | OMSQ prison receptions: 2025 (Table 2.A.8) and April to June 2026 (Table 2.Q.7) | .ods |
| Immediate custodial sentence admissions by sex and offence group | Same files, Tables 2.A.12 and 2.Q.9 | .ods |
| Prisoners held by sex and offence group, quarterly | OMSQ Prison population data tool, 30 September 2026, view "c Establishment*Sex*Offence group" | All custody types including remand; values of two or fewer are suppressed as [c] and must be excluded, not imputed |

Definitions: theft = offence group "04: Theft offences"; shoplifting = offence "46 Theft from Shops"; custody of 12 months or less = custodial sentence length bands 01 to 08. CJSQ years end in June; OMSQ receptions are calendar years; population is a 30 June snapshot. Keep these labels on every output.

### Reconciliation targets (add as tests; stop the build on mismatch)

Computed by Claude from the downloaded files on 11 Dec 2026. Bulletin checks first:

- CJSQ year ending June 2026 against June 2025, theft offences: proceeded against 76,842 against 70,252 (bulletin: up 6,600, 9%); convicted 69,957 against 63,628 (bulletin: over 6,000, 10%).

Values the ETL must reproduce exactly:

| Measure | YE Jun 2022 | YE Jun 2026 |
| --- | --- | --- |
| Theft proceeded against | 38,042 | 76,842 |
| Theft immediate custody | 11,433 | 21,804 |
| Theft custody of 12 months or less | 8,403 | 18,323 |
| Shoplifting immediate custody | 4,699 | 13,677 |
| All offences immediate custody | 65,328 | 86,689 |
| Theft immediate custody, female / male | 1,277 / 9,927 | 2,752 / 18,456 |

| Measure | 2021 | 2025 |
| --- | --- | --- |
| Theft immediate custodial sentence admissions (2.A.12) | 5,624 | 7,985 |
| Theft remand admissions, untried + convicted unsentenced (2.A.8) | 2,687 + 2,148 | 3,673 + 3,453 |
| Theft remand admissions, female (2.A.8) | 482 | 943 |

Population data tool, theft, all custody types, suppressed cells excluded: 30 Jun 2022 7,291; 30 Jun 2026 7,433; 30 Sep 2026 7,982. If the CSV gives different values from these, stop and report the difference rather than adjusting the targets.

## 2. Panel 1: from charge to custody (no calculator)

A step chart for theft and for shoplifting, earlier year against latest: Home Office charges (the page's existing closed-basis figures, 2021/22 and 2025/26) → prosecuted → convicted → immediate custody → immediate custodial sentence admissions, with remand admissions shown beside the admissions step. End with the prisoners held figure for 30 June 2022 and 30 June 2026.

Required wording on the panel, in your own deslopped prose:
- Each step names its source, its period and its counting unit (offences, defendants, admissions, prisoners on one day).
- The steps are separate counts, not one group of people followed through the system.
- The number held for theft changed little while custodial sentences nearly doubled, because most theft sentences are short. Say this as arithmetic, not as a claim about policy.

## 3. Panel 2: churn calculator

Prison places used ≈ sentences a year × average custodial sentence length (months) × share of sentence served in custody ÷ 12.

- Default sentences: theft immediate custody, YE June 2026, from the ETL.
- Default average custodial sentence length for theft: take the published figure from the CJSQ June 2026 overview tables or a published MoJ source. Do not compute it from the data tool's acsl columns. If you cannot find a published figure, leave the input blank and flag it to Stan.
- Share served: default one third (Sentencing Act 2026 release point from 1 October 2026; House of Commons Library CBP-10974), with selectable 40% and 50%.
- Output both "prison places in use on an average day" and "admissions and releases a year" so the churn is visible.
- Label it illustrative arithmetic that ignores time on remand, recall and home detention curfew. No cost figures.
- Do not add commencement dates for any other Sentencing Act measure unless you cite the primary source.

## 4. Panel 4: remand and women

Two small charts from the tables above: theft remand admissions by type, 2015 to 2025 plus the latest quarter against the same quarter a year earlier; and female and male theft immediate custody (CJSQ) and remand admissions (OMSQ), as shares. Descriptive text only. Say that these are admissions, not people, and that the outcomes of remand are not yet shown (Stan is downloading the CJSQ Remands data tool, June 2026, for a later pull request).

## 5. Methodology and notes

Add a METHODOLOGY section for the MoJ source: the files, the definitions above, the differences in period and unit, the suppression rule, and that the population series includes remand (so it differs from Justice in Numbers, which reports sentenced prisoners only: 6,701 for theft at 30 September 2026).

## Report back

PR link, test results including the reconciliation targets, screenshots of the three panels in light and dark themes at desktop and narrow widths, and any figure you could not source.
