# Handover

Written 26 August 2026, at the end of the build. Updated 11 December 2026,
when the prison capacity page was retired and the charges page took its place.
For whoever picks this up next, including its author in six months.

## What this is

A public dashboard of out of court resolutions by police force in England and
Wales, live at https://oocd.howpreventionworks.com, built for a symposium
convened with De Montfort University and the East Midlands Policing Academic
Collaboration.

It shows volume, share, mix and change over time for the 43 territorial forces
and British Transport Police, from 2014/15 to 2025/26, from one source. Since
December 2026 it also shows the charge count beside it, by offence group and
offence subgroup, on `/charges`.

It says nothing about whether those decisions were right, consistent,
proportionate or effective. No published national dataset supports that claim.
The methodology page has a section headed "What this dashboard cannot tell you"
and it is the most important page on the site. Anyone tempted to add a measure
of effectiveness should read it first.

## Where everything is

| Thing | Where |
| --- | --- |
| Live site | https://oocd.howpreventionworks.com |
| Repository | https://github.com/SGilr/oocd-dashboard |
| Hosting | Cloudflare Workers, static assets only, config in `wrangler.jsonc` |
| Source data | Home Office police recorded crime and outcomes open data tables |
| Canonical methodology | `docs/METHODOLOGY.md`, which the site renders |
| Caveats | `etl/annotations.yml`, the single source of truth |
| Offence subgroup names | `etl/offence_subgroups.yml`, every published spelling mapped by hand |
| Reconciliation targets | `etl/reconciliation.yml`, each naming the file edition it describes |
| Deployment notes | `docs/DEPLOYMENT.md` |

## Changing something

The site rebuilds and deploys on every push to `main`. There is no separate
deploy step.

```bash
git clone https://github.com/SGilr/oocd-dashboard.git
cd oocd-dashboard

# Python, for the extract
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest etl/tests -q          # 194 tests

# Site
cd site && npm ci && npm run build               # output in site/dist
npm run a11y                                      # axe, exits non zero on any violation
```

To work on the site without re-downloading 460 MB of spreadsheets, build
against the synthetic fixtures:

```bash
.venv/bin/python etl/make_fixtures.py
.venv/bin/python etl/transform.py --data-root fixture
cd site && OOCD_DATA_ROOT=../data/fixture npm run build
```

A fixture build puts a red banner on every page saying the figures are
invented, and the fixture tree is gitignored in full, so invented numbers
cannot reach `data/processed/`. Never publish one.

## Where this leaves it, December 2026

Five pages: the overview, compare forces, charges and courts, methodology and
data, plus one per force.

**The prison capacity page is gone.** It asked whether out of court resolutions
could relieve the prison estate and could not answer. Two of its five parameters
carried no published value, its own arithmetic needed about 240,000 additional
resolutions to free 1,000 places against an annual volume of 226,300, and fines
are 77 per cent of sentencing, so the decision bears on court demand far more
than on prison places. The finding is written up in `docs/METHODOLOGY.md` under
"Prison capacity (retired December 2026)", naming the last commit that carried
the page. `/capacity` redirects to `/charges` through `site/public/_redirects`,
which Cloudflare reads from the asset directory the same way it reads `_headers`.
There is also an unmerged `handover/capacity-page` branch holding a standalone
kit of that page. It is the only copy outside git history.

**`/charges` replaced it.** Charges, outcome type 1, beside out of court
resolutions, from 2021/22, which is the first year outcome 22 recording was
compulsory and so the first year the out of court column means what it means
now. On the published data, charges run 364,820 to 550,331, up 185,511 or
51 per cent, and theft offences are 94,565 of that. Within theft, shoplifting
alone is 83,463, which is 45 per cent of the entire national growth in charges.
The page describes the movement and stops there. It says in its own words that
it cannot say what caused the change, and cannot say whether any of these cases
could have been resolved out of court, because the published data carries no
eligibility field and nothing in it records the gravity assessment a decision
rests on.

**A new derived table, `force_offence_subgroup_year`.** The subgroup inside each
offence group, on both count bases, with and without fraud. Every published
spelling is mapped by hand in `etl/offence_subgroups.yml`, and a spelling the
registry does not list fails the build rather than falling into an "other"
bucket. That mapping is load bearing, not ceremonial. A survey across all twelve
years found four changes the files do not announce: two renamings, which drawn
naively give one series ending in 2015/16 and a second starting in 2016/17 side
by side, and two counting changes that must not be merged. The live data shows
why: "Residential burglary" and "Domestic burglary" both appear in 2025/26, with
10,341 charges and 10. Treating them as synonyms would double count. `validate.py`
checks the subgroups sum exactly to the group table for every force, year and
basis.

**Three table fixes that apply to every page.** A `<caption>` takes the width of
its table, so inside the horizontal scroll box it showed its first few words and
cut the rest off, where no amount of scrolling brought it back as wrapped text.
It is now a paragraph above the box, with the table pointing at it for its
accessible name. `tbody tr:last-child` cleared the bottom border on `td` but not
on the row's `th`, leaving a stub of rule under the first column of the last row.
And a long source URL has nothing to break at, so it pushed the methodology page
sideways on a phone.

Fixtures use short offence names, so they will not catch a table running off the
edge. `/charges` was checked against the published data at 1280 px and 390 px in
both themes, and the screenshots in `docs/screenshots/` are built from published
data for that reason. If you change a table, look at it on real figures.

## How the pipeline works

`etl/fetch.py` reads the gov.uk landing page, resolves the current asset URLs,
downloads the twelve outcomes files and one police force area file, and writes
`data/manifest.json` with the URL, timestamp, size and SHA256 of each. Raw
files are not committed. They are rebuilt from the manifest.

`etl/transform.py` streams those files and writes the derived tables to
`data/processed/`, as JSON for the site and CSV for people. Both are committed.

`etl/validate.py` checks the result and exits non zero if it is wrong, which
stops the build.

Run `etl/fetch.py --dry-run` before anything else. It downloads nothing and
prints what it found on the landing page and what it passed over and why. If
the Home Office changes the page, that output is where you will see it.

Run `etl/transform.py --survey` when a new year is published. It reads every
file once and reports every value the ETL has to interpret: the sheets in each
workbook, every non-numeric value in the count columns and whether it is
handled, the expired flag values, the outcome type values, unmatched force
names, and the headers wherever they differ between years. One pass finds every
surprise. Fixing them one crash at a time costs a ten minute run per fix.

## The decisions that shape every figure

Four choices determine what the numbers mean. All are argued in
`docs/METHODOLOGY.md` and all are visible on the site.

**The count basis.** The published tables carry two count columns and they are
not interchangeable. Outcomes for offences recorded in the quarter undercount
recent quarters, because those investigations are still open. Outcomes for
investigations closed in the quarter is the default here, because it describes
decision behaviour. Both are carried through every table.

**The denominator.** Three are defensible and answer different questions:
share of positive outcomes, share of all assigned outcomes, and rate per 1,000
recorded crimes. All three are offered. The default is share of positive
outcomes, which comes closest to the decision under examination.

**The outcome types.** Out of court resolutions are types 2, 3, 6, 7, 8, 22, 23
and 24. Outcomes 23 and 24, child and adult deferred prosecution, were added to
the counting rules from April 2026 and take over deferred prosecutions that
were recorded under 22 until then; see "Outcomes 23 and 24" in the methodology.
Outcome 4, taken into consideration, is excluded: it accompanies a prosecution
rather than replacing one. The Home Office's own outcome group column agrees,
grouping type 4 separately from both out of court groups. That agreement is
worth knowing about, because it means the classification is not a judgement of
ours.

**No composite score.** There is no overall ranking anywhere and there must not
be one. A rank exists only inside a stated measure, in a stated year, on a
stated count basis, with the notes that apply to each force beside it.

## What the data will do to you

Every item here was found by running real code against real published files.
None of them announce themselves, and each would have produced a confident
wrong answer. All are now pinned by a test.

**Outcome type 0 is not an outcome.** "Not yet assigned an outcome" is a row
like any other in the published files. Leaving it in "all assigned outcomes"
puts undecided cases into the denominator of a measure about decisions, and
inflated it by 384,808 offences, about 8 per cent. It is excluded everywhere.

**Zero is falsy.** `str(cell or "")` turns an integer 0 into an empty string,
which made all 32,384 rows of outcome type 0 disappear without a word. Use
`text_of()` from `etl/common.py`. There is a test class named after this.

**Not applicable comes in five spellings.** `NA`, `N/A`, `N/A - Offence code
expired`, `N/A - offence code expired` and `N/A - data not provided`, and which
one appears varies by year. `to_int()` handles the family. Anything it does not
recognise raises rather than becoming a zero.

**"Data not provided" is not zero.** It means the force did not supply the
count, so that force year is understated rather than genuinely low. Eight
forces in 2014/15. It reads as zero for the arithmetic but every affected force
and year is named in the validation report and on the force's own page.

**Greater Manchester 2019/20 is missing data with no marker.** The force could
not supply data from July 2019 after a records system change, and those
quarters simply carry almost nothing. Resolutions fall from 8,376 to 2,107 and
recover to 7,435. Nothing in the file signals it. It has its own annotation
because anyone reading that chart without one concludes the opposite of the
truth.

**The expired offence code flag is a lower case `x`,** not "Yes". Reading it as
false made every retired code look current.

**Negative counts are corrections, not corruption.** A force that cancels or
reclassifies a crime recorded earlier produces a negative adjustment and the
Home Office publishes it. 798 rows in types that feed the figures. They are
carried exactly as published, because rewriting them to zero would stop the
totals reconciling with the bulletin. A quarterly cell can therefore be
negative. An annual total cannot, and the build stops if one is.

**The landing page lists far more than the two series used here.** Firearms and
knives subsets, three subcode files, supplementary metrics, a geographical
reference table, and an "Outcomes for alternate offences" file. That last one
holds outcome types 1a, 2a and 3a, which are subsets already inside outcomes 1,
2 and 3. Taking it would double count every charge and caution. Classification
is by link title, never by the heading above it, because everything on that
page sits under the same headings.

**Simple and conditional cautions cannot be separated.** Types 2 and 3 cover
both and nothing in the published tables distinguishes them. A force that has
withdrawn simple cautions by policy still shows a large caution count. Any
reading of these series as evidence about simple cautions specifically is
unsupported. This killed a claim that was in the original brief.

**Fraud is effectively absent from the outcomes tables.** The only fraud group
is "Fraud offences to 2012/13", wholly expired, carrying no counts. The exclude
fraud control changes nothing in any share measure, and is kept so that can be
seen rather than assumed. It does matter for the rate measure, because fraud is
in the recorded crime denominator.

**British Transport Police has no denominator after 2014/15.** It leaves the
force area crime tables, so the rate measure shows "not available" rather than
a zero or an invented figure.

## What must stay true

**Reconciliation.** `etl/reconciliation.yml` holds figures the derived tables
are checked against. A target of kind `published` comes from a Home Office
bulletin and is the only kind that can catch a misreading of what the data
means. A build on live data fails without at least one. Do not add a target
computed from the same open data tables and call it published: that compares
the extract with itself and always passes.

**Loud failure.** The ETL fails on an unmapped column header, an unrecognised
count value, an unmatched force name, or a missing essential outcome type. That
is deliberate. Every silent drop found during the build produced a wrong answer
that looked right. If you are tempted to add a `try: except: pass`, do not.

**The Ministry files are read a row at a time.** The prison population data
tool is published cell by cell for every establishment and age band, which is
more rows than a build runner can hold: the refresh of 13 December spent 53
minutes in the transform and then lost its runner. Nothing now holds a sheet,
and cells that differ only in a dimension no series reads are added together as
the sheet is read. `SUMMED_OUT_DIMENSIONS` in `etl/moj.py` names those
dimensions, and reading one of them by value in a series would get a stand in
rather than the name of a prison. The three derived tables are unchanged by
this: byte for byte identical on the fixtures before and after.

**A published file has three shapes, and the archive has three tables.** A
long sheet carries one row per combination and a count column; a matrix carries
dimensions down the left and periods across the top; a sheet of measure columns
carries a column for each count, headed with what it counts, which is how the
outcomes archive publishes. Which shape a sheet is follows from its headings
rather than from which file it came from. That archive holds three tables and
only the first is read, because all three count the same defendants. Every run
now logs what the other two are made of, headings and a few values under each,
so the next question is answered by the run rather than by the one after it.

**One view of a stacked sheet.** The prison population data tool publishes the
long sheet behind its pivot, and that sheet holds every view the pivot offers
one after another, with a column naming the view and one breakdown column whose
meaning follows from it. `views` in `etl/moj_sources.py` says which view to
read. Reading two of them would count the prison twice, so a sheet with a view
column and no view declared stops the build, and a view that matches nothing
fails with every view the sheet holds.

**Annotations are data.** Adding a caveat is a change to `etl/annotations.yml`
alone. It appears as a numbered footnote on the charts it affects and in full
on the methodology page. Only notes marked `chart_marker: true` get a marker,
because most notes are national and nine identical markers on every chart tell
a reader nothing.

**Sources are verified.** Every annotation carries a source URL and a
verification state. `python etl/validate.py --urls-only` resolves them from a
machine with network access. A 404 or 410 fails the build. A 403, 429 or
timeout leaves the existing state alone, because "I could not reach it" is not
"it is gone". British Transport Police answers 403 to a script and 200 to a
browser, and is verified by a person. That is expected, not a regression.

**Themes agree.** `site/scripts/check-theme-tokens.mjs` runs before every build
and fails if a colour token is defined in one dark scope and not the other.
This is not theoretical: the interquartile band was light on dark for anyone
who chose dark deliberately, and both scopes were valid CSS on their own.

**Accessibility.** `npm run a11y` runs axe against every page type in both
themes and exits non zero on any violation. It was clean at handover. WCAG 2.1
AA is a requirement of this dashboard, not an aspiration.

**Scripts match the policy that is served.** `site/scripts/check-inline-scripts.mjs`
runs after every build and fails if a built page carries a script the Content
Security Policy in `site/public/_headers` would block. No local check sends
that policy, so a blocked script passes every test and fails only in a reader's
browser: the force selector on `/charges` was dead on the live site for a day
because Astro inlined its two small scripts and `script-src 'self'` allows no
inline script. `astro.config.mjs` sets `vite.build.assetsInlineLimit` to zero so
every script is written to a file; this check is what says so if that changes.
`npm run a11y` cannot catch it, because injecting axe into the page needs the
policy bypassed.

## The quarterly refresh

`.github/workflows/etl-refresh.yml` runs at 07:15 on the 5th of February, May,
August and November, a fortnight after the usual release. It reruns fetch,
transform and validate, and opens a pull request when the derived tables
change, with the validation report and a diff summary in the body. It never
pushes to `main`.

Review the manifest first. A changed URL or checksum with unchanged figures
means the Home Office republished a file, and that is worth understanding
before merging.

**Which edition the extract reads, and when the next one is due.** The latest
outcomes open data file is `prc-outcomes-open-data-mar2026-tables-221026.xlsx`,
the year ending March 2026, published on 22 October 2026. The Home Office gives
that page's next scheduled update as January 2027, so the scheduled run on
5 February 2027 is the one that picks it up, and a run before then brings in
nothing. Releases from other departments do not touch it. The Ministry of
Justice *Criminal court statistics quarterly* published on 10 December 2026,
which the court sentence on `/charges` cites, is a separate publication that the
pipeline does not read.

**The fetch passes over a rolling year.** A file titled "year ending" any month
other than March overlaps the financial year files, so `etl/fetch.py` leaves it
out and records the reason, which keeps it visible rather than silently ignored.
"Outcomes open data, year ending June 2026" appeared on the page in October
2026; taking it alongside the year ending March 2026 file counted July 2025 to
March 2026 twice and put April to June 2026 into 2025/26. The quarters a rolling
year adds arrive in the next year ending March file.

It needs two repository settings, under Settings, Actions, General, Workflow
permissions: read and write permissions, and permission for Actions to create
pull requests. Without both it does the work and fails at the last step.

**Approve the Checks run on the pull request it opens.** A pull request opened
with `GITHUB_TOKEN` does get a Checks run, but the run is held in an
approval-required state and does nothing until a person approves it. Until then
the `ETL` and `Site` checks never report, and the ruleset on `main` keeps the
merge blocked. Approve it from the checks box at the foot of the pull request,
or by opening the run from the Actions tab. The two jobs then run against that
commit as normal. The pull request body says the same thing, so it is in front
of you on the day rather than in here.

Two things make this confusing, and both are worth knowing before reading the
run history. A held run that is never approved is rewritten as a failure when
the pull request is merged or closed, so all four refresh runs so far read
`conclusion: failure` with no jobs, no check runs and no logs, as though
something had gone wrong with the data. Nothing had. And the run list filter
`status=action_required` does not find them, because `status` is `completed`
while it is `conclusion` that carries `action_required`. A held run is only
visible as held while it is still held, which is why this took a rehearsal to
establish rather than a look at the history.

Measured rather than inferred, on 11 December 2026. A pull request opened by a
workflow using `GITHUB_TOKEN`, so that the actor matched, produced a Checks run
reading `conclusion: action_required` with no jobs, while the pull request
itself read `mergeable: true` and `mergeable_state: blocked`. Approving that run
then ran both jobs against the same commit: `ETL` and `Site` reported success on
the head commit, and the pull request moved to `mergeable_state: clean` about
a minute and a half later. The approval is the whole of the fix, and nothing in
the workflow needs changing.

Whether an Actions setting could remove the approval step is unverified. The
Settings, Actions, General endpoints are not reachable from the cloud container
the site is maintained from, so that one wants a look in the browser.

You can run it by hand from the Actions tab. It was tested that way on
26 August 2026 and correctly opened nothing, the tables being unchanged, on
9 December 2026, when it brought in the subgroup table, and on 11 December 2026,
when it again opened nothing. That last run is the only test so far of the
change detection against an unchanged edition on a real dispatch, which is the
case it was written for: not one of the twelve files it downloaded differed by a
byte from the copies taken two days earlier, and it said so rather than opening
a pull request about timestamps.

It takes one input, `survey_only`. With it set, the refresh is skipped and the
run only reports every offence subgroup spelling in every year, which is what
`etl/offence_subgroups.yml` is maintained from. Use it when the Home Office
restructures the tables, or from anywhere without access to gov.uk.

It decides whether anything changed by comparing the figures, not the file
timestamps, so a rerun that downloads the same data opens nothing. It does not
commit `data/validation-report.json`, which is why that file drifts out of date
on `main`. See Outstanding.


**When the first 2026/27 data arrives.** It will be the first to carry outcomes
23 and 24. In the same change that brings it in:

1. Set `chart_marker: true` on `deferred-prosecution-outcomes` in
   `etl/annotations.yml`, so the break carries a numbered marker on the charts.
2. Check that the Outcome 22 series label has switched to "Outcomes 22 to 24".
   It does this by itself when any count under 23 or 24 appears.
3. Add published reconciliation targets from the bulletin for 2026/27, due
   around July 2027, including outcomes 23 and 24 once a Home Office table
   reports them. These will be the first exact published checks the site has
   had since the republication of 22 October 2026; see Outstanding for why the
   2025/26 ones cannot be restored.
4. Read the year on year flags for outcome 22 with the code change in mind:
   a fall in 22 matched by counts in 23 and 24 is the change of code, not a
   change of practice.

## Repository settings

`main` is protected by a repository ruleset named "Protect main", targeting the
default branch, active, with no bypass actors. It requires the status checks
`ETL` and `Site`, which are the job names inside the "Checks" workflow rather
than the workflow name, and it blocks deletion and non fast forward pushes. Set
up on 11 December 2026. Every push to `main` deploys, so this is what stands
between a red commit and the live site.

Two things it does not do, worth knowing before relying on it. It does not
require a branch to be up to date with `main` before merging, so a pull request
can merge on checks that ran against an older base. And it does not require a
review, so one person can still merge their own work.

"Automatically delete head branches" is on, and the merged branches were cleared
on 11 December 2026. Two branches should normally exist, and only two. `main`,
and `handover/capacity-page`, which is unmerged, has no pull request, and holds
the only copy of the 1,575 line standalone capacity kit outside the history.
Take a copy before deleting that one. `data/quarterly-refresh` comes and goes:
the refresh workflow creates it when it has something to open a pull request
about and deletes it when that pull request closes, so its absence is the normal
resting state. An earlier version of this handover said to keep it. That was
wrong.

## Outstanding

Nothing blocking the site, and nothing here is a job. These are settled matters,
recorded because each one looks like a fault and is not.

**The published reconciliation targets for 2025/26 are floors, and that is the
final answer rather than a job waiting to be done.** Both published targets in
`etl/reconciliation.yml` describe
`prc-outcomes-open-data-mar2026-tables-230726.xlsx`, the tables as they stood on
23 July 2026. The republication of 22 October 2026 revised those tables upward
on the recorded basis as investigations closed, charges by 8.62 per cent and the
out-of-court formal and informal subtotal by 5.54 per cent, so the derived
figures sit above the targets and the check runs as a floor rather than an
equality. The gap is revision, not error, and it was tested: the obvious
suspect was the targets including fraud while Table 3.1 excludes it, and that
accounts for none of it, because fraud and Computer Misuse Act offences
contribute nothing to any outcome group in either edition.

The exact published check for 2025/26 cannot be restored. The bulletin was never
revised. It reads Published 23 July 2026, with no last updated line and no
correction note, so no published figure describes the tables the site now reads.
The January 2027 release is a data table update rather than a bulletin, and the
next annual bulletin, due around July 2027, covers 2026/27. The next exact
published targets therefore arrive with that bulletin, for that year. Both
targets carry `exact_check_restorable: false` and a `stale_note` recording this,
and the validation flag reports the note rather than advising a reader to go and
read a bulletin that does not exist. Checked and recorded on 11 December 2026.

The two recomputation targets were refreshed to the 22 October edition on the
same day and now agree with the derived figures exactly: charges 486,106, and
outcome types 2, 3, 6, 7, 8 and 22 together 255,279, made up of 46,274 formal,
182,964 informal and 26,041 diversionary, educational or intervention. They come
from a pivot built by a script that does not import this pipeline, checked by
running the same script on the 23 July file, where it reproduces that edition's
stored figures exactly. The build is therefore not resting on floors alone, and
the agreement is independent confirmation that the extract reads the edition it
says it reads.

One practical note for whoever picks up the July 2027 bulletin. Neither gov.uk
nor `assets.publishing.service.gov.uk` is reachable from the cloud container the
site is maintained from, and the raw spreadsheets are not committed, so the
figures and the pivot have to be gathered elsewhere and handed in.

**`data/validation-report.json` now travels with the data, and the rule about
what opens a pull request is worth knowing.** The report used to be regenerated
by the refresh and committed by nobody, so the copy on `main` drifted: Greater
Manchester 2025/26 read 21,076 in the report against 20,907 in the data, and the
report carried no `reconciliation` check at all. The site renders it, so the
published validation was out of date. It was regenerated and committed on
11 December 2026, and the refresh workflow now lists it in the `add-paths` of
its pull request, so it arrives with the figures it describes and is reviewed
with them. The workflow still never pushes to `main`.

The report is deliberately not among the paths `etl/refresh_changed.py` watches.
A description of the data must never be the reason a pull request opens, or a
run that published nothing would ask for a review, which is the noise that
script exists to stop. Its only field that differs between two runs of the same
data is `generated_at`, which `strip_volatile` already removes, so the exclusion
is a second line of defence rather than the only one. Two tests hold the rule in
place: a reworded report alone yields `changed=false`, and a moved figure still
yields `changed=true` with the report beside it. A third checks that everything
`WATCHED` names is also in the workflow's `add-paths`, so a path can never open
a pull request it then fails to reach.

**The court caseload figure on `/charges` is a fixed quotation.** It cites the
open magistrates' caseload at the end of September 2026 from Criminal court
statistics quarterly: July to September 2026, published 10 December 2026. It is
deliberately one dated sentence rather than a chart or a figure that updates
itself, and the sentence names its edition and date so it stays accurate until
somebody reads a newer one and updates it by hand.

The next edition is due in March 2027, and the Ministry of Justice plans to bring
in new magistrates' caseload data from then, so the series may change rather than
simply extend. Read the new edition before assuming the figures are comparable.
Note also that an edition revises the quarter before it: this one put the June
2026 caseload at 381,635, against the 380,230 its own edition had published, so
quoting a figure from an older edition is quoting a superseded number.

Two older tidy ups:

The four GitHub Actions in the workflows target Node 20 and are being forced
onto Node 24. A warning, not a failure. Bump `actions/checkout`,
`actions/setup-python`, `actions/upload-artifact` and
`peter-evans/create-pull-request` to their current majors when convenient.

Bot protection on the Cloudflare zone refuses a request from a script while
allowing the same request from a browser, so `curl` on the site gets a 403.
That is why the data page points at the repository's raw URLs for machine
readable access. The zone setting was left alone deliberately, because other
subdomains may need it. If the zone ever moves to a paid plan, a WAF rule
skipping Super Bot Fight Mode for this hostname would let the site serve
scripts directly.

## Ask before

Substituting a data source. Dropping a force or a year for any reason.
Publishing a figure that cannot be traced to a file in the manifest. Adding any
measure that implies effectiveness, quality or consistency of decision making.
That last one is not supported by this data and must not appear on the site.

## Credit and licence

Produced by Oxon Advisory. The code is MIT licensed. The data is Crown
copyright, reused under the Open Government Licence v3.0, and any reuse must
carry the attribution statement in `DATA-LICENCE.md`. The Home Office has not
reviewed, approved or endorsed this dashboard or any measure on it.
