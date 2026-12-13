#!/usr/bin/env python3
"""The Ministry of Justice publications this dashboard reads, and how to find them.

The Home Office source is one landing page listing one series. The Ministry of
Justice side is three publications with four series between them, each on its
own page, each released on its own cycle. Keeping the descriptors here rather
than in fetch.py means the list of what we take from the Ministry, and the
reason for each, is readable in one screen.

Nothing in this module touches the network. Discovery is a pure function over
page HTML so it can be exercised against a saved copy of a page, which matters
because gov.uk is not reachable from the build container: the only run that
sees the real pages is the quarterly refresh on GitHub Actions.

Periods differ between the three publications and are never reconciled here.
Criminal Justice Statistics Quarterly counts years ending in June. Prison
receptions count calendar years and calendar quarters. The prison population is
a snapshot on one day. Every derived row carries its own period label so a
reader is never shown two of them as though they were the same year.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse

# Kinds. These are written into data/manifest.json and read by etl/moj.py, so
# they are part of the contract between fetch and transform.
KIND_CJSQ_OUTCOMES_BY_OFFENCE = "moj_cjsq_outcomes_by_offence"
KIND_OMSQ_RECEPTIONS_ANNUAL = "moj_omsq_receptions_annual"
KIND_OMSQ_RECEPTIONS_QUARTERLY = "moj_omsq_receptions_quarterly"
KIND_OMSQ_PRISON_POPULATION = "moj_omsq_prison_population"

MOJ_KINDS = (
    KIND_CJSQ_OUTCOMES_BY_OFFENCE,
    KIND_OMSQ_RECEPTIONS_ANNUAL,
    KIND_OMSQ_RECEPTIONS_QUARTERLY,
    KIND_OMSQ_PRISON_POPULATION,
)

DATA_EXTENSIONS = (".csv", ".zip", ".ods", ".xlsx")


@dataclass(frozen=True)
class StackedViews:
    """One view of a sheet that stacks several pivot views in one long table.

    The prison population data tool publishes a pivot and the long sheet
    behind it. That sheet holds every view the pivot offers, one after
    another, with a column naming the view each row belongs to and a single
    breakdown column whose meaning follows from the view: age band in the view
    that breaks down by age band, offence group in the view that breaks down
    by offence group. The views are the same prisoners counted several ways,
    so a reader that took them all would count the prison once per view.
    """

    #: The view to read. Matched by containment, as a table identifier is, so
    #: the letter an edition puts in front of the name need not be known.
    wanted: str
    #: The dimension this view's breakdown column holds.
    breakdown: str


@dataclass(frozen=True)
class MojSource:
    """One publication page, and the single file wanted from it."""

    kind: str
    landing_page: str
    #: Every pattern must match for the file to be taken, against the title
    #: and filename reduced to lower case words by _searchable below. Write
    #: them with single spaces: the thing being matched is usually a filename
    #: such as outcomes-by-offence-csvs.zip, and a pattern spelled for prose
    #: matches none of them.
    #:
    #: A single loose pattern picks up neighbours. The CJSQ page lists a data
    #: tool, the data behind it, and an archive of both for earlier years, and
    #: all of them say "outcomes by offence"; the receptions page carries the
    #: year and the quarter under almost the same name.
    title_patterns: tuple[re.Pattern[str], ...]
    #: A token in a title that rules the file out whatever else it says.
    excludes: tuple[tuple[str, str], ...]
    extensions: tuple[str, ...]
    #: What the series is, for the manifest and for the methodology page.
    description: str
    #: How the derived rows label their period, so the site can say it.
    period_kind: str
    #: Table identifiers wanted from a multi-table workbook, as the bulletin
    #: writes them. Editions have used dots, underscores and spaces, so they
    #: are matched loosely by table_key below.
    tables: tuple[str, ...] = ()
    #: For a sheet that stacks several pivot views, which view to read.
    views: StackedViews | None = None
    #: Columns this source publishes that are not a dimension, a period or a
    #: count, and are therefore skipped. Each is named here rather than
    #: matched by a pattern: an unknown column stops the build on purpose, and
    #: the only thing that should get past that is a column someone has looked
    #: at and written down.
    ignore: tuple[str, ...] = ()
    notes: str = ""


def _patterns(*parts: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(part, re.IGNORECASE) for part in parts)


# The 2010 to 2016 archive carries the same series under the same words, and
# taking it would add years the panels do not use and a different file layout.
CJSQ_EXCLUDES = (
    ("2010", "archive of earlier years, a different file layout"),
    ("archive", "archive of earlier years"),
    ("pivot", "spreadsheet tool rather than the data behind it"),
)

# The receptions workbook and the population tool both live on pages that list
# a dozen other workbooks. Each is identified by the words in its own title.
OMSQ_EXCLUDES = (
    ("licence recall", "recall series, not receptions"),
    ("probation", "probation caseload, not prison"),
    ("release", "releases, not receptions"),
)


MOJ_SOURCES: tuple[MojSource, ...] = (
    MojSource(
        kind=KIND_CJSQ_OUTCOMES_BY_OFFENCE,
        landing_page=(
            "https://www.gov.uk/government/statistics/"
            "criminal-justice-statistics-quarterly-june-2026"
        ),
        title_patterns=_patterns(r"outcomes by offence"),
        excludes=CJSQ_EXCLUDES,
        extensions=(".csv", ".zip"),
        description=(
            "Criminal Justice Statistics Quarterly, data behind the Outcomes by "
            "Offence tool: defendants proceeded against, convicted, sentenced "
            "and sentenced to immediate custody, by offence, sex and age group."
        ),
        period_kind="year_ending_june",
        tables=("pros_conv_sent",),
        ignore=(
            # The tool's own filter flags, which say which rows each view of
            # the tool shows rather than counting anything.
            "custody_rate_filter",
            "acsl_filter",
            "avg_fine_filter_persons",
            "avg_fine_filter_companies",
            # Figures the tool has already worked out from the counts beside
            # them. An average cannot be added to another average, and a sum
            # of money is not a count of defendants.
            "acsl_months",
            "fine_amount_persons",
            "fine_amount_companies",
        ),
        notes=(
            "The CSV is taken rather than the spreadsheet tool. The tool holds "
            "its data in a Power Pivot model, which openpyxl cannot read, so a "
            "figure taken from it could not be rebuilt from the file we keep. "
            "The archive holds three tables: prosecutions, convictions and "
            "sentences, which is the one read here; sentence outcomes, which "
            "breaks the sentences down by type and length; and compensation. "
            "Reading more than one of them would count the same defendants "
            "twice."
        ),
    ),
    MojSource(
        kind=KIND_OMSQ_RECEPTIONS_ANNUAL,
        landing_page=(
            "https://www.gov.uk/government/statistics/"
            "offender-management-statistics-quarterly-october-to-december-2025"
        ),
        title_patterns=_patterns(r"receptions 2025"),
        excludes=OMSQ_EXCLUDES,
        extensions=(".ods", ".xlsx"),
        description=(
            "Offender management statistics quarterly, prison receptions 2025: "
            "remand admissions by remand type, sex and offence group, and "
            "immediate custodial sentence admissions by sex and offence group."
        ),
        period_kind="calendar_year",
        tables=("2.A.8", "2.A.12"),
    ),
    MojSource(
        kind=KIND_OMSQ_RECEPTIONS_QUARTERLY,
        landing_page=(
            "https://www.gov.uk/government/statistics/"
            "offender-management-statistics-quarterly-april-to-june-2026"
        ),
        title_patterns=_patterns(r"receptions [a-z]+ to [a-z]+ 2026"),
        excludes=OMSQ_EXCLUDES,
        extensions=(".ods", ".xlsx"),
        description=(
            "Offender management statistics quarterly, prison receptions April "
            "to June 2026: the same two series by quarter."
        ),
        period_kind="calendar_quarter",
        tables=("2.Q.7", "2.Q.9"),
    ),
    MojSource(
        kind=KIND_OMSQ_PRISON_POPULATION,
        landing_page=(
            "https://www.gov.uk/government/statistics/"
            "offender-management-statistics-quarterly-april-to-june-2026"
        ),
        title_patterns=_patterns(r"population data tool"),
        excludes=OMSQ_EXCLUDES,
        extensions=(".ods", ".xlsx", ".zip"),
        description=(
            "Offender management statistics quarterly, prison population data "
            "tool: prisoners held by establishment, sex and offence group, "
            "quarterly. Every custody type, remand included."
        ),
        period_kind="snapshot_date",
        tables=("PT Data",),
        views=StackedViews(
            wanted="Establishment*Sex*Offence group",
            breakdown="offence_group",
        ),
        notes=(
            "The workbook holds a pivot table and the data behind it. The data "
            "sheet is the one read: a pivot is a view of figures held "
            "elsewhere in the file, and openpyxl cannot read one back. That "
            "sheet stacks every view the pivot offers, so only the rows of the "
            "view named above are read: the views are the same prisoners "
            "counted several ways. Values of two or fewer are published as [c] "
            "and are excluded, never imputed, so a total here is a total of "
            "what was published."
        ),
    ),
)

SOURCES_BY_KIND = {source.kind: source for source in MOJ_SOURCES}


@dataclass
class MojAsset:
    """One downloadable file matched on a publication page."""

    kind: str
    url: str
    title: str
    filename: str
    landing_page: str
    reason: str = ""
    tables: tuple[str, ...] = field(default_factory=tuple)


def table_key(name: object) -> str:
    """The comparable form of a table identifier.

    The bulletin writes 2.A.8 and the workbook has called the same sheet
    2_A_8 and "Table 2 A 8" in different editions. Separators are not meaning,
    so they are dropped and the rest is compared in lower case.
    """
    return re.sub(r"[^a-z0-9]+", "", str(name).lower())


def _searchable(text: str) -> str:
    """Title and filename reduced to lower case words.

    Most links on these pages carry no prose at all: the text available to a
    matcher is outcomes-by-offence-csvs.zip or Prison_Population_data_tool_
    2026-09-30.xlsx. Hyphens, underscores and dots are separators rather than
    meaning, exactly as they are in a sheet name, so they are turned into
    spaces and the rest is matched in lower case. A descriptor can then be
    written in readable words and still match a filename.
    """
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def matches_table(sheet_name: object, wanted: str) -> bool:
    """Is this sheet the table we want?

    Compared by containment rather than equality, because a sheet is often
    named "Table 2_A_8" or "2_A_8 Remand receptions" rather than the bare
    identifier.
    """
    return table_key(wanted) in table_key(sheet_name)


MATCHED = "matched"


@dataclass(frozen=True)
class MojCandidate:
    """One data file on a publication page, and why it was taken or passed over.

    Every file is reported, including those this source's extensions rule out,
    because the usual reason a descriptor stops matching is that the publisher
    moved the series from one file format to another.
    """

    title: str
    filename: str
    url: str
    verdict: str


def _candidates(html: str, source: MojSource) -> list[MojCandidate]:
    """Judge every data file on the page against one descriptor.

    One pass, used by both discover and explain, so the report can never
    disagree with the selection it is explaining.
    """
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    seen: set[str] = set()
    judged: list[MojCandidate] = []

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not href or href.startswith(("#", "mailto:", "javascript:")):
            continue
        url = urljoin(source.landing_page, href)
        path = urlparse(url).path
        if not path.lower().endswith(DATA_EXTENSIONS):
            continue
        if url in seen:
            continue
        seen.add(url)

        title = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
        filename = Path(path).name
        haystack = _searchable(f"{title} {filename}")

        suffix = Path(path.lower()).suffix
        excluded = next((pair for pair in source.excludes if pair[0] in haystack), None)
        unmatched = [
            pattern.pattern
            for pattern in source.title_patterns
            if not pattern.search(haystack)
        ]

        if suffix not in source.extensions:
            verdict = (
                f"{suffix} is not a format this source takes "
                f"({', '.join(source.extensions)})"
            )
        elif excluded is not None:
            verdict = f'the word "{excluded[0]}" rules it out: {excluded[1]}'
        elif unmatched:
            verdict = "no match for " + ", ".join(unmatched)
        else:
            verdict = MATCHED

        judged.append(
            MojCandidate(title=title or filename, filename=filename, url=url, verdict=verdict)
        )

    return judged


def discover(html: str, source: MojSource) -> list[MojAsset]:
    """Every file on one publication page that matches one source descriptor.

    Pure over the HTML. Returns matches only; what was passed over, and the
    test each one failed, is reported by explain below, so a page that changes
    its wording shows up as "nothing matched" with the reason beside every
    file that was there.
    """
    return [
        MojAsset(
            kind=source.kind,
            url=candidate.url,
            title=candidate.title,
            filename=candidate.filename,
            landing_page=source.landing_page,
            reason=source.description,
            tables=source.tables,
        )
        for candidate in _candidates(html, source)
        if candidate.verdict == MATCHED
    ]


def explain(html: str, source: MojSource) -> list[MojCandidate]:
    """Every data file on the page with the verdict this descriptor gave it.

    This is what a failed discovery prints. Listing the titles alone says that
    none of them matched but not which test they failed, and the difference
    between a reworded title, a new file format and an exclusion catching more
    than it should is the whole of the fix.
    """
    return _candidates(html, source)
