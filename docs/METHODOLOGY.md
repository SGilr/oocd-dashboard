# Methodology and Limitations

This is the canonical version. The methodology page on the site renders from
this file, so the two cannot drift apart. Sections marked with an injection
comment are filled in at build time from the manifest, from
`etl/annotations.yml` and from the derived tables, so the figures quoted on the
site are the figures that were built rather than figures typed in by hand.

## What this dashboard is

It shows how the 43 territorial police forces of England and Wales, and British
Transport Police, distribute their recorded crime outcomes, and how much of that
distribution runs through out of court routes. It shows volume, share, mix and
change over time, force by force.

## What this dashboard is not

It is not an assessment of whether those decisions were right, consistent,
proportionate or effective. No published national dataset supports that claim.
The section headed "What this dashboard cannot tell you" sets out what is
missing and why it cannot be worked around with the data that exists.

There is no composite score anywhere on the site and no overall league position.
A rank exists only inside a stated measure, in a stated year, on a stated count
basis, with the notes that apply to each force visible beside it.

## Source

Two publishers. The Home Office data set out here is the source for every page
except one. A second source, the Ministry of Justice, is used only on
`/charges`, and is set out under "The Ministry of Justice source" below. The two
are never combined into a single figure.

Home Office (2026) *Police recorded crime and outcomes open data tables*.
London: Home Office. Available at:
https://www.gov.uk/government/statistical-data-sets/police-recorded-crime-and-outcomes-open-data-tables

The data is Crown copyright, reused under the Open Government Licence v3.0. The
required attribution statement is in `DATA-LICENCE.md` and in the footer of every
page.

Two series are used.

The outcomes open data tables, one xlsx file per financial year from 2014/15,
give the outcome counts. They are titled by the year the financial year ends in,
so "Outcomes open data, year ending March 2026" is financial year 2025/26. The
archive covering the years ending March 2006 to March 2014 falls wholly before
the period covered here, so it is not downloaded.

The police recorded crime open data police force area tables give recorded
crime, which is the denominator for the rate measure. They are published as ODS,
and the current file covers the year ending March 2013 onwards in one file
rather than one file per year. Two older archives, covering March 2003 to March
2007 and March 2008 to March 2012, fall before the period covered here and are
not downloaded. The landing page carries a good deal more than these two series. As published on
23 July 2026 it also offered a supplementary crime outcomes metrics file, three
subcode breakdowns, firearms and knives subsets of the outcomes series, a
geographical reference table, and an outcomes for alternate offences file.
None of them is downloaded, and the extract prints what it passed over and why,
so a file added later shows up rather than being ignored in silence.

The alternate offences file is the one that matters most. It holds outcome types
1a, 2a and 3a, which are the subsets of outcomes 1, 2 and 3 where the outcome
relates to an offence other than the one recorded. Those sit inside their parent
types, so adding that file to the totals would double count.

ODS files are read by streaming the XML out of the zip rather than loading the
document. The force area file is 14.2 MB compressed and its `content.xml`
expands to 359 MB, so loading it was never an option. It holds one sheet per
financial year, fourteen of them from 2012/13 to 2025/26, plus a cover sheet and
a notes sheet which are skipped. Each sheet gets its own header detection rather
than the first sheet's column order being assumed for the rest.

Two things about that file bear on the measures. Action Fraud appears in it as
though it were a police force, with its own offence code, in the years to
2014/15; those rows are dropped, because it is not a force. And British
Transport Police leaves the table after 2014/15, so from then on it has no
recorded crime figure at all. That is the second reason it is excluded from the
rate measure, alongside having no resident population. The police force area crime tables give
recorded crime, which is the denominator for the rate measure.

<!-- INJECT:MANIFEST -->

The same derived tables are committed to the public repository, at the same
paths and with the same bytes the site serves. Anyone fetching them from a
script should take them from there: the site sits behind a content delivery
network that can refuse a request from a program while allowing one from a
browser, and reproduction that only works from a browser is not reproduction.

Every derived figure is traceable to a file in `data/manifest.json`, which
records the resolved URL, the retrieval timestamp in Coordinated Universal Time,
the file size and the SHA256 checksum of the file as downloaded. The raw files
are not committed. They are rebuilt from the manifest, and the checksums confirm
that a rebuild produced the same bytes.

## The Ministry of Justice source

Used on `/charges` only, for the panels that follow theft from a charge to a
prison place. The Home Office data stops at the outcome a force records. What
happens afterwards, in court and in prison, is published by the Ministry of
Justice, so the later steps come from there.

Ministry of Justice (2026) *Criminal justice statistics quarterly*. London:
Ministry of Justice.

Ministry of Justice (2026) *Offender management statistics quarterly*. London:
Ministry of Justice.

Both are Crown copyright, reused under the Open Government Licence v3.0, and
both publishers are named in the attribution statement in `DATA-LICENCE.md` and
in the footer of every page.

### The files

Four files, each recorded in `data/manifest.json` with its resolved URL,
retrieval timestamp, size and SHA256 checksum, exactly as the Home Office files
are.

The outcomes by offence extract from Criminal Justice Statistics Quarterly
gives defendants proceeded against, convicted, sentenced and sentenced to
immediate custody, by offence. It is published as a zip of CSV files, the data
behind the interactive tool rather than the tool itself, because the tool holds
its figures in a Power Pivot model that cannot be read back from the file we
keep.

The archive holds three tables: prosecutions, convictions and sentences;
sentence outcomes, which breaks the sentences down by type and by custodial
sentence length; and compensation. One of them is read, the first, because the
three count the same defendants and adding two of them together would count
each defendant twice. The table that is read publishes a column for each
count rather than a column naming the measure, and it carries the figures by
police force area, month, age, ethnicity and defendant type as well. Those five
are read and added together rather than skipped, because a published table
carries both the parts and the total and dropping the total is the only thing
standing between the site and a doubled figure. Nothing on the site is broken
down by any of them: the court figures here are national and annual, and the
counts include defendants of every type, companies among them, as the published
totals do. Two kinds of column are skipped, each named in
`etl/moj_sources.py` with its reason: the tool's own filter flags, which say
which rows each of its views shows rather than counting anything, and figures
the tool has already worked out from the counts beside them, such as the
average custodial sentence length. An average cannot be added to another
average and a sum of money is not a count of defendants.

The custodial sentence length bands are in the sentence outcomes table rather
than in the one read here, so the count of sentences of twelve months or less
is not in the current extract. The site says "not published" where that figure
would be, and the validation report flags it, rather than showing a nought: no
file in the manifest supports a nought there.

Two tables from Offender management statistics quarterly give first receptions
into prison: table 2.A.8 for remand receptions and table 2.A.12 for receptions
under an immediate custodial sentence, both by calendar year, and tables 2.Q.7
and 2.Q.9 for the same two counts by quarter.

The prison population data tool extract gives the population held on one day by
establishment, sex and offence group. The workbook holds a pivot table and the
sheet of data behind it, and that sheet is the one read, because a pivot is a
view of figures held elsewhere in the file and cannot be read back from it.
That sheet holds every view the pivot offers, one after another, with a column
naming the view each row belongs to and a single breakdown column whose meaning
follows from the view: age band in the view that breaks down by age band,
offence group in the view that breaks down by offence group. Only the rows of
the view by establishment, sex and offence group are read. The views are the
same prisoners counted several ways, so a reader that took them all would count
the prison once per view.

The extract requires exactly one file to match each publication. If a landing
page offers two candidates, or none, the run stops and prints every data file on
the page with the test it failed, rather than guessing which one was meant.
Files are matched on their names, because most of these links carry no text of
their own: what a descriptor has to go on is `outcomes-by-offence-csvs.zip` or
`Prison_Population_data_tool_2026-09-30.xlsx`. Asset URLs are never written
down, because they change at every release.

### Definitions

Theft is offence group "04: Theft offences" as published. Shoplifting is offence
"46 Theft from Shops", which sits inside that group. Shoplifting is therefore
part of theft everywhere on the page and is never added to it.

Custody of twelve months or less is sentence length bands 01 to 08 as published.
That band breakdown exists only in the court data, and within it only in the
sentence outcomes table, which is not the table read here. Prison receptions and
the prison population are published by offence group, with no sentence length
split and no separate shoplifting figure, which is why the prison steps are
drawn for theft and not for shoplifting.

### Differences in period and unit

The four files do not share a period or a unit, and nothing on the page converts
one into another.

Court figures cover years ending in June. Prison receptions cover calendar
years, and the quarterly tables cover calendar quarters. The prison population
is a snapshot on one day, not a period at all.

Court figures count defendants. Receptions count admissions, so one person
admitted twice in a year is two admissions. The population counts people held on
the day of the snapshot. The Home Office figure at the head of the chain counts
offences.

The step charts therefore show separate counts side by side, not one group of
people followed through the system, and the page says so above the first chart.
A person can appear in one step and not the next, or twice in the same step.

### Suppressed values

Published tables mark a value withheld for disclosure control as `[c]`. Those
cells are excluded, never imputed and never read as zero. Where every cell
making up a total is suppressed the total is recorded as not published rather
than as zero, and the page prints "not published" in place of a figure. The
transform reports how many cells were suppressed in each run.

### The population series includes remand

The prison population figures used here are everyone held for a theft offence on
the day of the snapshot, remand as well as sentenced. They are not comparable
with the sentenced prisoner counts in Justice in Numbers, which reports
sentenced prisoners only and gives 6,701 for theft at 30 September 2026. The
figure on this site is larger because it counts the untried and the convicted
but unsentenced as well.

### Places implied by a rise in sentences

The panel "Where the growth stops" on `/charges` sets a modelled figure beside
a published one, and the two do not agree. Both are shown on purpose.

The modelled figure applies the arithmetic from the panel above it to the
growth rather than to the whole: additional immediate custodial sentences a
year, multiplied by an assumed average sentence length in months, multiplied by
the share of the sentence served in custody, divided by twelve. The share is
the release point set by the Sentencing Act 2026 from 1 October 2026. The
sentence lengths are stated as assumptions and are not published figures: no
published average custodial sentence length for theft is in this build, which
is also why the calculator in the panel above leaves that field empty.

The published figure is the change in the number of people held for a theft
offence on one day, from the prison population data tool.

They differ, and by a wide margin. The reasons are known rather than
mysterious. The population figure counts everyone held for theft on the day of
the snapshot, remand as well as sentenced, while the arithmetic counts only
sentences. A sentence passed is not a sentence served in full. People are
released and recalled. Somebody can be held for theft while already serving a
sentence for another offence. The periods are offset by up to six months.

No single figure for the prison places added by the growth in charging is
given, because any such figure would be the modelled one, published beside data
that contradicts it. The page says that where the comparison appears.

### Reconciliation

Twenty five published values are listed in `etl/reconciliation_moj.yml` with the
figure, the publication it comes from and the table it appears in. The validator
recomputes each one from the derived tables and reports any that do not match.
The targets are checked only against a build carrying real data: on a fixture
build the validator reports that it has skipped them, because the fixtures are
invented and must never be adjusted to satisfy a target.

## Definitions

### A note on the term

This dashboard says **out of court resolutions**. The same thing was until
recently called **out of court disposals**, and that is still the term in the
National Police Chiefs' Council gravity matrix and in most of the published
literature and evaluation. The change is Ministry of Justice statistical usage,
followed by the Crown Prosecution Service and the College of Policing.

Neither phrase is the language of the statute. Part 6 of the Police, Crime,
Sentencing and Courts Act 2022 (c. 32) is headed Cautions, and what it
legislates for is cautions of two kinds, the diversionary caution and the
community caution. Both "disposals" and "resolutions" are administrative
umbrella terms sitting above that.

That framework is not in force, and the tense matters here. Chapter 1 of Part 6
was prospective at Royal Assent, see section 208(1), and sections 98 to 115 and
117 to 121 remain so. Section 118, which would abolish the simple caution, the
conditional caution under Part 3 of the Criminal Justice Act 2003 and the
penalty notice for disorder, is among them. Section
116 alone has been commenced, on 24 May 2023 by SI 2023/573, and it does no more
than create the duty to prepare a code of practice. The draft Diversionary and
Community Cautions Code of Practice was consulted on in 2023, drew no government
response, and has never been brought into force.

Forces therefore continue to work with the menu they have had for a decade: the
simple caution, the conditional caution under Part 3 of the Criminal Justice Act
2003, the penalty notice for disorder, the community resolution, the cannabis or
khat warning, and locally designed deferred prosecution schemes recorded under
Outcome 22.

So the change of word needed no change in law, and no change to what is counted.

The outcome types below are the same either way, and they are the law as it
stands rather than a legacy awaiting replacement. Anyone arriving here searching
for out of court disposals is in the right place. Where a publication is cited
by its title, the title is left as published: the Neyroud review and the West Yorkshire Police and
Crime Commissioner report both say disposals, and restating them would be a
misquotation.

### Outcome types

The published tables carry an outcome type code from 1 to 22 for every year up
to 2025/26. Six of them are out of court resolutions. From April 2026 the
counting rules add two more, both out of court resolutions here: outcome 23,
child deferred prosecution, and outcome 24, adult deferred prosecution. The
section on outcomes 23 and 24 below explains how they are treated.

<!-- INJECT:OUTCOME-TYPES -->

Outcome type 0, not yet assigned an outcome, is not an outcome at all. It counts
offences still waiting for one, and it appears in the published tables as a row
like any other. It is excluded from every figure here, including from all
assigned outcomes. In the year ending March 2026 it covered 384,808 offences on
the recorded basis, so including it would have inflated that denominator by
about 8 per cent. It carries no counts on the closed basis, which is a further
reason to prefer that basis.

Outcomes 23 and 24, child and adult deferred prosecution, are counted as out of
court resolutions, and charts draw them with outcome 22 as a single band so the
series runs on across the change. The counting rules introduce both from April
2026, but the files republished on 22 October 2026 carry counts from 2024/25, so
the check that guards against a misread column is set to the first year the
tables carry them rather than to the first year the rules allow them.

Outcome type 19, National Fraud Intelligence Bureau fraud case, does not appear
in the year ending March 2026 file at all. The bulletin explains why: it applies
only to fraud recorded by that bureau, which is reported separately, and the
fraud chapter was dropped from the year ending March 2026 publication because
Report Fraud replaced the bureau and legacy Action Fraud on 4 December 2025. A
type can be legitimately absent from a year, so a missing one is reported for
review rather than failing the build, except for the seven types the
classification depends on.

Outcome types 1a, 2a and 3a appear in the published grouping but not in the year
ending March 2026 file. They are "of which" rows: the subset of outcomes 1, 2
and 3 where the outcome relates to an offence other than the one recorded. They
sit inside their parent type, so adding them would double count. The extract
drops them and records the number dropped in `coverage.json`. They are not a
split between simple and conditional cautions, which the published tables do not
support at all.

Outcome type 4, taken into consideration, is not an out of court resolution. It
records an offence the person admitted and asked the court to take into account
alongside the offences being prosecuted, so it accompanies a prosecution rather
than replacing one. It is excluded throughout. Sweeping it in would inflate every
out of court figure on the site.

### Outcomes 23 and 24

From April 2026 the Home Office counting rules record a child deferred
prosecution as outcome 23 and an adult deferred prosecution as outcome 24
(Home Office, 2026, Official crime recording rules for front line officers and
staff 2026/27, April update, p. 25). Until then, deferred prosecutions were
recorded under outcome 22.

Both are counted here as out of court resolutions, and so as positive outcomes.
They take over part of what outcome 22 used to record, so leaving them out
would make every force that runs a deferred prosecution scheme appear to cut
its out of court resolutions in April 2026, when all that changed was the code.

Three consequences follow.

The out of court total and the out of court share run on across the change.

Outcome 22 on its own is not comparable across it. Charts draw outcomes 22, 23
and 24 together as one series, labelled as outcome 22 alone until the published
data carries any count under 23 or 24, and as outcomes 22 to 24 from then on.
The derived tables, the compare page and the downloads keep the three separate.

The positive outcome measure here is wider than the Home Office's. The Centre
for Justice Innovation reports that outcome 23 counts as a positive outcome in
Home Office terms only in child knife crime cases (Ely, 2026). This dashboard
treats every out of court resolution as a positive outcome, as it always has,
so its positive outcome figures will not match a Home Office figure that
follows the narrower rule.

The derived tables gain the columns `t23` and `t24` from the first build after
this change. They are not empty before 2026/27. The files republished on
22 October 2026 carry both codes across the whole cross product with counts from
2024/25, two years before the rules introduced them. In the 22 October 2026
tables, on the recorded basis, there is one offence under each code in 2024/25,
and 90 under outcome 23 and 79 under outcome 24 in 2025/26. On the closed basis,
which is the default on this site, there are eight, all closed between January
and March 2026: 4 under outcome 23 and 4 under outcome 24.

The extract therefore accepts either code from 2024/25 onward and stops the
build on a count in an earlier year, rather than on any count before 2026/27.
Rejecting what the Home Office actually publishes would have been a rule about
our expectations rather than about the data. Any outcome type the classification
does not recognise still stops the build.

### The Home Office's own grouping

The published tables carry an outcome group column, which is the Home Office's
own classification rather than ours, and the bulletin sets the same grouping out
in its Table 1.1. For the year ending March 2026, as the bulletin published it
on 23 July 2026, it groups the outcome types like this, and the grouping matches
the classification used here exactly:

| Outcome group | Outcome types | Recorded basis, 23 July 2026 tables |
| --- | --- | --- |
| Out-of-court (formal) | 2, 3, 6 | 42,474 |
| Out-of-court (informal) | 7, 8 | 174,735 |
| Diversionary, educational or intervention activity | 22 | 23,277 |
| **The six types counted here in that edition** | **2, 3, 6, 7, 8, 22** | **240,486** |
| Taken into consideration | 4 | 3,410 |

That table is a record of one edition rather than a statement of current
practice, in two ways. The counts are the tables the bulletin described, and the
tables republished on 22 October 2026 revised them upward on the recorded basis
as investigations closed: the same three out of court groups come to 255,279
there. And the set is six types only for the years the edition covers. Outcomes
23 and 24, child and adult deferred prosecution, are counted as out of court
resolutions here from 2026/27, which takes the set to eight types. The site
derives that count from the classification rather than quoting it, so a figure
labelled as counting all eight types on the force pages is counting all eight.

Taken into consideration is a group of its own, separate from both out of court
groups, which is independent confirmation that excluding outcome type 4 from the
out of court set is the right reading and not a judgement of ours.

Note that the Home Office reports outcome 22 separately from both out of court
groups, whereas this dashboard counts it as one of the out of court resolution
types. That is a deliberate difference, and it is why a published out of court
figure will be smaller than the figure here unless outcome 22 is added to it.
The reconciliation targets name the outcome types they cover so the two can be
compared without confusion.

### Age, and the one age measure this data supports

Age is not a field in this collection. The outcomes tables count offences rather
than people, and they carry no date of birth, no age and no age band. Nothing in
them can be filtered to adults or to children.

The only age information anywhere in the tables is built into two of the outcome
types. Outcome type 2 is a caution of a youth and outcome type 3 is a caution of
an adult. The other four out of court types carry nothing: a penalty notice for
disorder, a cannabis or khat warning, a community resolution and an Outcome 22
are recorded identically whoever received them.

That has one useful consequence and one serious limitation, and they are easy to
confuse.

The useful consequence is that types 2 and 3 are a complete age split of the
caution route. Every caution is one or the other, so the youth share of cautions
is a real figure rather than an estimate, and it is published on the overview
page. Read it as what it is: a statement about cautions.

The limitation is that it cannot be extended to out of court resolutions as a
whole, and the gap is both large and growing. The four types with no age marker
were 58 per cent of the volume counted here in 2014/15 and 82 per cent in
2025/26. Four fifths of the current total therefore has no age attached, and the
part that does is the part that has been shrinking.

This matters more than a simple coverage gap would, because the missing age
information is not missing at random. The types that carry age are the formal
ones, and those are exactly the ones that have declined while the informal types
have grown. A line showing cautions of youths falling from about 6 per cent of
all out of court resolutions in 2014/15 to about 2 per cent in 2025/26 is partly
a fall in the cautioning of children and partly a change in which type the same
decision is now recorded under. The published tables cannot separate those two,
and no amount of arithmetic on them will.

For the same reason, excluding outcome type 2 does not produce a series about
adults. It removes the children who happen to be visible and leaves in every
child dealt with by the four anonymous types.

Youth out of court resolutions are published separately, in the Ministry of
Justice and Youth Justice Board youth justice statistics. Those figures cannot
be used to fill this gap. They count disposals given to children supervised by a
Youth Justice Service, drawn from the Youth Justice Application Framework rather
than from police recorded crime, and their own notes state that they are not a
count of children because one child may receive more than one. Their geography
is not the police force either: the police and crime commissioner column in the
local level open data tables mixes force areas with regions, and the
Metropolitan Police and the City of London appear as a single London throughout,
so they cannot be aligned with the 44 forces used here. They are a different
measurement of a related thing, and combining them with these figures would
produce a series that means nothing.

### Coverage differs between published tables

Figures here cover all 44 forces in every year, because the open data tables
carry all 44. The bulletin is not consistent on this: different tables in it
cover 44 forces, 43 including British Transport Police, or 43 excluding it, and
several exclude Humberside or Greater Manchester where record level data was not
supplied in time. A figure quoted from the bulletin will therefore not always
match the same figure here, and the reason is coverage rather than arithmetic.

### Positive outcomes

A positive outcome is one where somebody was held to account: outcome type 1,
charge or summons, plus the out of court types. Everything else, including
cases closed with no suspect identified and cases closed because the victim did
not support action, is not a positive outcome.

### All assigned outcomes

Every outcome the force recorded against a closed investigation or a recorded
offence, whichever count basis is selected. This is the widest denominator on
the site.

## The count basis

The published tables carry two count columns and they are not interchangeable.

**Outcomes for investigations that were closed in the quarter** counts the
outcome in the quarter the investigation ended. This is the default on the site.
It describes decision behaviour: it answers what the force decided in a period,
regardless of when the offence was recorded.

**Outcomes for offences that were recorded in the quarter** counts the outcome
against the quarter the offence was recorded. It undercounts recent quarters,
because investigations into recently recorded offences are still open and have
not yet been assigned an outcome. A trend built on this basis falls away at the
right hand end for a reason that has nothing to do with decision making.

Both bases are carried through every derived table and every download. The basis
on screen is named on every page, and the compare page lets you switch between
them.

## The denominators

Three denominators are defensible and they answer different questions, so all
three are offered.

**Share of positive outcomes.** Out of court resolutions divided by charge or
summons plus all the out of court types. Of the cases where somebody was held to
account, how many were dealt with outside court. This is the default, because it
comes closest to the decision under examination.

**Share of all assigned outcomes.** Out of court resolutions divided by every
assigned outcome. How much of everything the force closes runs out of court.
This number is lower and moves with the proportion of cases closed with no
suspect identified, which is largely a function of offence mix.

**Rate per 1,000 recorded crimes.** Out of court resolutions divided by recorded
crime in the force area, multiplied by a thousand. Volume normalised for force
size.

When a subset of the resolution types is selected, the numerator narrows and
the denominator does not. The share for each type therefore adds up to the share
for all of them together. Narrowing the denominator with the numerator would make
every subset look larger than it is.

### Population and per capita measures

There is no per capita measure on this dashboard.

Mid year population estimates per police force area could not be retrieved from
a named published source when these tables were built, so the measure is omitted
rather than estimated. `data/processed/denominators.json` records the omission
and the reason in its metadata. If a verified source is added later, the measure
can be restored without changing any other part of the pipeline.

### British Transport Police and the rate measure

British Transport Police polices the railway network rather than a geographical
area with residents, and its offence profile differs from that of any territorial
force. Until the Home Office republished the police force area tables on
22 October 2026 it had no recorded crime figure after 2014/15, so the rate
measure could not be computed for it. The republished tables carry a figure for
every year, and the dashboard now shows its rate per 1,000 recorded crimes, with
a note that the rate is not comparable with those of territorial forces. Which
forces lack a denominator is now read from the data rather than named in code.

## Offence groups and subgroups

The published tables carry two levels of offence classification: an offence
group, of which there are ten in this period, and an offence subgroup inside
it. `force_offence_year` holds the group level and
`force_offence_subgroup_year` holds the subgroup level, both with charge and
out of court counts on both count bases.

The subgroup column is not stable across the period. A survey of the twelve
outcomes files recorded in `data/manifest.json` finds 30 distinct group and
subgroup pairs and four changes among them, none of which the files announce.

Two are renamings, where the old and the new spelling never appear in the same
year: "Miscellaneous crimes" becomes "Miscellaneous crimes against society"
from 2016/17, and "Rape" becomes "Rape offences" from 2016/17. These are one
subgroup published under two names, and they are merged, so the series runs on
rather than stopping and restarting beside itself.

Two are changes of counting and are not merged. Within theft offences,
"Domestic burglary" and "Non-domestic burglary" carry rows from 2014/15 and
"Residential burglary" and "Non-residential burglary" from 2020/21, with rows
for all four in every year from 2020/21. Domestic and non-domestic describe
whose building it was; residential and non-residential describe what the
building is for. Also within theft offences, "Theft from a vehicle", "Theft of
a motor vehicle" and "Vehicle interference" run to 2019/20 and a single
"Vehicle offences" subgroup appears from 2020/21. Nothing in the published
tables establishes that the one is the sum of the three, so each published
subgroup is carried as published and the change is annotated. A subgroup series
that starts or stops part way through the period is a change of counting, not a
change of behaviour, and reading it as the latter is the main way this table
can mislead.

Every published spelling, and the label the site uses for it, is listed in
`etl/offence_subgroups.yml`. A group and subgroup pair that file does not list
stops the build, with the pair and its row count named. That matters more here
than for most columns: a subgroup quietly falling out of the mapping would show
on a chart as a slice slightly smaller than it should be, and no reader could
tell. Case and runs of whitespace are folded before the lookup, because neither
is meaning; anything beyond that is a different name and has to be mapped by a
person.

To regenerate the list, run `python etl/transform.py --survey`, or run the
Quarterly data refresh workflow with `survey_only` set, which does the same on
a runner without a 460 MB download.

## Fraud

Fraud reported to Action Fraud, Cifas and Financial Fraud UK is recorded
centrally rather than by police forces.

The consequence for the outcomes tables is stronger than expected. In the year
ending March 2026 the only fraud offence group present is "Fraud offences to
2012/13", every code in it is expired, and it carries no counts. The outcomes
tables therefore contain effectively no fraud, and excluding fraud changes
nothing in any measure built on them: the all fraud and the exclude fraud totals
for that year are identical to the unit.

The exclude fraud control is kept so that this can be seen rather than assumed,
and because fraud does affect the police force area crime tables, which supply
the denominator for the rate per 1,000 recorded crimes. It matters for that
measure and not for the share measures.

Rows attributed to Action Fraud, Cifas and Financial Fraud UK as if they were
forces are dropped at extract time and counted in `coverage.json`, so they are
never treated as a forty fifth force. None appeared in the year ending March
2026 outcomes file, which lists exactly 44 forces.

## Notes on the series

Each note below is held in `etl/annotations.yml`. Adding one is a change to that
file alone: it appears as a numbered footnote marker on every chart it touches
and in full here. The numbering is stable across the site.

<!-- INJECT:ANNOTATIONS -->

## What this dashboard cannot tell you

This section is the point of the dashboard as much as the charts are.

**Almost nothing about age.** The tables carry no age field. Cautions split into
youths and adults, because that distinction is built into outcome types 2 and 3,
and nothing else does. In 2025/26 the four types with no age marker were 82 per
cent of the out of court volume counted here, up from 58 per cent in 2014/15, so
no figure on this site apart from the youth share of cautions can be read as
being about adults or about children. The section on age above sets out why the
youth justice statistics cannot be used to fill the gap.

**Nothing about conditions.** There is no national record of what condition was
attached to a resolution. A conditional caution with a rehabilitative requirement
and one with no requirement at all are the same row in this data.

**Nothing about engagement or completion.** There is no national record of
whether the person turned up, took part, or finished. A diversionary activity
that was completed and one that was abandoned in the first week are
indistinguishable here.

**Nothing about consistency or proportionality.** The data carries no
information about the seriousness of the individual offence beyond its offence
code, nothing about the person's history, and nothing about the reasoning behind
the decision. Two forces with the same share may be making very different
decisions on very similar cases, and this data cannot separate those.

**Not every resolution reaches the Police National Computer.** Recording practice
varies, and informal resolutions in particular are not reliably held on the Police
National Computer. A resolution counted here may leave no trace in the record that
a later decision maker sees.

**No published outcome measure per force.** Ministry of Justice proven
reoffending statistics are built from court disposals and cautions, and exclude
the out of court resolutions that are not cautions. There is therefore no published
reoffending measure that covers the resolutions shown here, and no way to attach an
effectiveness figure to a force from published data.

**Recorded crime is not crime.** The denominator for the rate measure is
recorded crime, which reflects reporting and recording practice as well as
offending. Changes in recording practice move the denominator without anything
happening in the world.

**Comparison across the series is comparison across changing definitions.**
Offence codes are added and retired. Outcome 22 changed from voluntary to
compulsory recording. Some forces have withdrawn resolution types by policy. Each
of these is noted above, and each of them means a line on a chart can move for
reasons that have nothing to do with decision making.

Anything that would imply effectiveness, quality or consistency of decision
making is not on this site and should not be derived from it.

## Prison capacity (retired December 2026)

From August to December 2026 this site carried a page at `/capacity` which set
out to test a claim often made for out of court resolution: that using it more
would reduce prison demand. The page was retired on 9 December 2026 and replaced
by `/charges`. It is recorded here rather than deleted, because what it found is
the reason the replacement exists.

The page was built backwards on purpose. Rather than assert a saving, it let a
reader set a target in prison places and asked what volume of additional out of
court resolution would be needed to reach it. On its default assumptions,
removing 1,000 places from the prison population would have taken about 240,000
additional out of court resolutions a year. The whole annual volume at the time
was 226,300, so the answer was larger than the entire existing activity, and a
target of 1,000 places is itself around one per cent of the population.

Two of the calculator's five parameters had no published value at all, and the
page said so on each slider. One was the share of additionally diverted cases
whose sentence would otherwise have been immediate custody: nobody records the
counterfactual sentence for a diverted case. The other was the reduction in
reoffending between diversion and prosecution for comparable cases, for which no
causal estimate exists in England and Wales, because observed differences are
confounded by selection. A calculation with two unsourced inputs out of five is
not a finding, and presenting it as one would have been the error the rest of
this methodology exists to prevent.

The arithmetic has a plain cause. Most prosecutions do not end in imprisonment.
Fines are 77 per cent of sentencing, so the cases an out of court resolution
would most plausibly take out of court are overwhelmingly cases that would not
have occupied a prison place in the first place. Out of court resolution bears
on court demand, which is where those cases actually land, far more than it
bears on prison places. That is why the page that replaced it counts charges and
court caseload rather than prison places.

Sources for the figures above: out of court resolution volume, the fines share
of sentencing and immediate custody volumes from Ministry of Justice (2026)
*Criminal justice statistics quarterly: December 2025*; the prison population
from Ministry of Justice (2026) *Offender management statistics quarterly,
January to March 2026*. The 240,000 figure is arithmetic performed by the page
itself from those inputs and its default parameters, not a published estimate.

The page, its calculator, the weekly prison estate ingest at
`etl/prison_capacity.py` and the workflow that ran it are in the repository
history. The last commit carrying them is `c660a71`, of 9 December 2026.

## Validation

The build fails rather than shipping a wrong chart. `etl/validate.py` runs after
every extract and its report is written to `data/validation-report.json`. The
checks are:

- All 44 forces are present, and any force name in the source files that does not
  match the canonical list is reported rather than dropped in silence.
- Every outcome type from 1 to 22 appears in at least one financial year.
- No annual total is negative. Negative counts themselves are expected: where a
  force cancels or reclassifies a crime recorded in an earlier quarter, the
  adjustment is published as a negative, and those are carried through exactly
  as published so that the totals still reconcile with the bulletin. A quarterly
  figure can be negative where a correction exceeded the activity in that
  quarter, and that is reported. An annual total that is negative would mean
  corrections exceeding a whole year of activity, which is not a correction any
  more, and stops the build.
- Excluding fraud can produce a larger total than including it, where the fraud
  rows in a cell are negative corrections. That is reported with the size of the
  contribution rather than treated as an error.
- No key of force, financial year, quarter, offence code and outcome type repeats
  in a source file, which would double count.
- No derived table has more than one row for a key.
- The derived out of court total equals the sum of its components, the
  positive total equals charge plus those components, positive outcomes do not exceed
  all assigned outcomes, and excluding fraud never produces a larger total than
  including it.
- A movement of more than 40 per cent in a force series between consecutive years
  is flagged for a person to look at. It does not fail the build, because outcome
  22 becoming compulsory moved some forces by more than that, correctly.
- At least one national headline figure reconciles with a figure published in a
  Home Office bulletin, within a stated tolerance. The targets are held in
  `etl/reconciliation.yml` and come in two kinds. A target of kind `published`
  is read from a bulletin by a person, and is the only kind that can catch a
  misreading of what the data means, because it comes from outside the open data
  tables. A target of kind `recomputation` is the same source computed by a
  different route, such as a pivot table built by hand, which catches
  implementation error but shares any misunderstanding with the extract. A build
  on live data fails without at least one target of the first kind.
- A target names the edition of the source file it describes, because the Home
  Office revises and republishes them. The files for the years to March 2024,
  2025 and 2026 were all republished on 22 October 2026. Where the extract has
  read the edition a target describes, the two must agree exactly. Where it has
  read a later one, the target is stale and becomes a floor instead: on the
  recorded basis an outcome is counted against the quarter the offence was
  recorded, so a total for a year can only grow as investigations close, and a
  later edition reporting fewer outcomes than an earlier one is not something
  revision explains. Every run reports a stale target, because a build resting
  on floors has no exact external check and the figures should be refreshed from
  the current bulletin.
- Every offence group total equals the sum of its subgroups, for every force,
  financial year and count basis. This is the check that makes the subgroup
  table safe to publish. A subgroup renamed between editions, or two spellings
  merged by mistake, shows up here as a group whose parts no longer add up, and
  nothing else on the site would notice.
- The offence subgroup registry loads, and the number of published spellings
  and labels it maps is reported on every run, so a merge nobody intended is
  visible in the report.
- A target that covers a group of outcome types names them. The out of court set
  grew when outcomes 23 and 24 were added to it, and a target expressed as "the
  out of court total" would have quietly changed meaning. A figure means the
  types it was counted from.

<!-- INJECT:VALIDATION -->

## Rebuilding this from scratch

```
git clone <repository>
cd oocd-dashboard

# Python 3.11
uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"

# Extract, transform, validate. The first step reads gov.uk.
.venv/bin/python etl/fetch.py --dry-run     # check what was discovered
.venv/bin/python etl/fetch.py
.venv/bin/python etl/transform.py
.venv/bin/python etl/validate.py --check-urls

# Site
cd site && npm ci && npm run build
```

Running the extract without network access to gov.uk is not possible. To work on
the site without it, build against the synthetic fixtures:

```
.venv/bin/python etl/make_fixtures.py
.venv/bin/python etl/transform.py --data-root fixture
.venv/bin/python etl/validate.py --data-root fixture
cd site && npm run build
```

A build made from fixtures carries provenance `fixture`, and every page shows a
banner saying the figures are invented. It must not be published.

## References

British Transport Police (2026) *About us*. London: British Transport Police.

Ely, C. (2026) 'Beyond admission: could Outcome 22 & 23 become England and
Wales' version of "no contest"?', *Centre for Justice Innovation*, 28 April.

Home Office (2026) *Police recorded crime and outcomes open data tables*.
London: Home Office.

Home Office (2026) *Police recorded crime and outcomes open data tables user
guide*. London: Home Office.

Home Office (2026) *Official crime recording rules for front line officers and
staff 2026/27*. April update. London: Home Office.

Ministry of Justice (2026) *Criminal justice statistics quarterly*. London:
Ministry of Justice.

Ministry of Justice (2026) *Offender management statistics quarterly*. London:
Ministry of Justice.

Ministry of Justice (2026) *Proven reoffending statistics: definitions and
measurement*. London: Ministry of Justice.

Office of the Police and Crime Commissioner for West Yorkshire (2024) *Out of
court disposals*. Wakefield: West Yorkshire Police and Crime Commissioner.

The source URL for each note is listed with the note, and its verification state
is shown beside it.
