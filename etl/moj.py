#!/usr/bin/env python3
"""Read the Ministry of Justice files into derived tables.

Three publications, four series, three different periods. Nothing here
reconciles them with each other or with the Home Office series: they count
different things, and the panels that use them say so on the page. What this
module does is turn each published table into tidy rows that carry their own
period, unit and source, so that a figure on the site can always be traced to
one table in one file.

Everything fails loudly. A header this module does not recognise, an offence
group it cannot classify, a cell it cannot read as a count: each stops the
build and names what it found. The alternative is a silent zero, and a silent
zero in a chart about people in prison is worse than no chart.

gov.uk is unreachable from the development container, so the real files are
read for the first time in the quarterly refresh. The readers are therefore
written against the published layouts as documented, and are deliberately
strict: the first refresh run either reproduces the reconciliation targets in
etl/reconciliation_moj.yml or stops and says which header it could not place.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import text_of, to_int  # noqa: E402
from moj_sources import SOURCES_BY_KIND, StackedViews, matches_table  # noqa: E402

# ---------------------------------------------------------------------------
# Definitions, fixed by the brief and repeated on the site
# ---------------------------------------------------------------------------

#: Offence group 04 in the Ministry's classification. Matched on the number
#: rather than the words, because editions have written it as "04: Theft
#: offences", "04 Theft Offences" and "Theft offences".
THEFT_GROUP_PATTERN = re.compile(r"(?:^|\b)0?4\b.*theft|^theft\s+offences$", re.IGNORECASE)

#: Offence 46, theft from shops. The published wording has been "46 Theft from
#: Shops" and "046 Theft from shops".
SHOPLIFTING_PATTERN = re.compile(r"\b0?46\b.*theft\s+from\s+shops|^theft\s+from\s+shops$", re.IGNORECASE)

#: Custodial sentence length bands 01 to 08 are twelve months or less.
SHORT_SENTENCE_BANDS = tuple(f"{band:02d}" for band in range(1, 9))

OFFENCE_SET_THEFT = "theft"
OFFENCE_SET_SHOPLIFTING = "shoplifting"
OFFENCE_SET_ALL = "all"

MEASURE_PROCEEDED = "proceeded_against"
MEASURE_CONVICTED = "convicted"
MEASURE_SENTENCED = "sentenced"
MEASURE_IMMEDIATE_CUSTODY = "immediate_custody"
MEASURE_SHORT_CUSTODY = "custody_12_months_or_less"

COURT_MEASURES = (
    MEASURE_PROCEEDED,
    MEASURE_CONVICTED,
    MEASURE_SENTENCED,
    MEASURE_IMMEDIATE_CUSTODY,
    MEASURE_SHORT_CUSTODY,
)

ADMISSION_REMAND_UNTRIED = "remand_untried"
ADMISSION_REMAND_CONVICTED_UNSENTENCED = "remand_convicted_unsentenced"
ADMISSION_IMMEDIATE_CUSTODIAL_SENTENCE = "immediate_custodial_sentence"

#: Published as [c] where a value is two or fewer. Excluded from every total,
#: never imputed, and counted so the page can say how many cells were dropped.
SUPPRESSED_MARKERS = {"[c]", "[z]", "[x]", "c", "z", ":", "..", "-", "~"}

SEX_ALL = "All"


class MojFormatError(ValueError):
    """A published file did not have the shape this module reads.

    Carries what was expected and what was found, because the person reading
    this message will not have the file in front of them: it is printed by a
    workflow run.
    """


class UnplacedColumns(MojFormatError):
    """Column headings this reader could not place, and where they were.

    The indices travel with the message so the caller, which has the rows and
    the heading does not, can say what those columns actually hold. A heading
    such as 'view' means nothing on its own and everything once its values are
    seen.
    """

    def __init__(self, message: str, columns: list[tuple[int, str]]):
        super().__init__(message)
        self.columns = columns


# ---------------------------------------------------------------------------
# Header vocabulary
# ---------------------------------------------------------------------------


def key(value: object) -> str:
    """The comparable form of a header or label: case and spacing are not meaning."""
    return re.sub(r"[^a-z0-9]+", " ", text_of(value).lower()).strip()


#: Two column names that are not dimensions of the data but of the file.
#:
#: The prison population data tool publishes one long sheet behind several
#: pivot views. Every row carries the view it belongs to, and one column holds
#: that view's breakdown: age band in the view that breaks down by age band,
#: offence group in the view that breaks down by offence group. The views are
#: the same prisoners counted several ways, so adding two of them together
#: counts the prison twice. The reader therefore keeps the rows of one named
#: view and reads its breakdown column as the dimension that view names. See
#: StackedViews and `views` in etl/moj_sources.py.
VIEW_COLUMN = "view"
BREAKDOWN_COLUMN = "breakdown"

#: Each dimension, and every spelling seen or plausibly used for it. A header
#: outside this vocabulary stops the build rather than being ignored, because
#: an ignored column is how a breakdown silently becomes a total.
DIMENSION_SYNONYMS: dict[str, tuple[str, ...]] = {
    "period": (
        "year", "year ending", "12 months ending", "period", "time period",
        "quarter", "year and quarter", "date", "as at", "snapshot date",
        # Outcomes by offence, December 2026: the column is headed "Year
        # ending June" and each cell reads "Year ending June 2017".
        "year ending june",
    ),
    "sex": ("sex", "gender", "sex of offender", "sex of prisoner"),
    # "Age range" is the outcomes archive's spelling. Its bands changed in
    # 2017 and it publishes both, as "06: 25+ (prior to 2017)" and "07: 25 to
    # 29 (2017 onwards)". The series below sum age out, so the two never meet.
    "age_group": (
        "age group", "age", "age band", "age group of offender", "age range",
    ),
    "offence_group": (
        "offence group", "offence type", "offence group description",
        "offence group name",
    ),
    "offence": (
        "offence", "detailed offence", "offence description", "offence code",
        "offence and description",
        # The outcomes archive names the offence by its Home Office code and
        # description in one cell: "04910 - Other stealing and unauthorised
        # taking". The shoplifting test reads the description, so the code in
        # front of it changes nothing.
        "ho offence code",
    ),
    "sentence_band": (
        "custodial sentence length", "sentence length", "sentence length band",
        "custodial sentence length band", "sentence length group",
    ),
    "remand_type": (
        "remand type", "type of remand", "custody type", "remand status",
        # Table 2.A.8 and table 2.Q.7, as published in December 2026.
        "remand custody type",
    ),
    "establishment": ("establishment", "prison", "establishment name"),
    # Published by the outcomes archive. None of the three series reads the
    # value of any of these: the court panels are national, by offence set and
    # sex. They are read and summed out, which is not the same as ignored, and
    # the reason is under SUMMED_OUT_DIMENSIONS.
    "force": ("police force area", "police force", "force area", "force"),
    "month": ("month",),
    "ethnicity": ("ethnicity",),
    "ethnicity_detailed": ("detailed ethnicity",),
    "defendant_type": ("defendant type",),
    "measure": (
        "measure", "outcome", "outcome of proceedings", "disposal",
        "sentence outcome", "measure name",
    ),
    VIEW_COLUMN: ("view",),
    BREAKDOWN_COLUMN: (
        # As the prison population data tool heads it, in the edition of 30
        # September 2026: "Age / Custody / Offence / Ethnicity breakdown".
        "age custody offence ethnicity breakdown", "breakdown",
    ),
    "count": (
        "count", "value", "number", "frequency", "total", "offenders",
        "defendants",
        # The prison population data tool's own name for its figure.
        "population",
    ),
}

DIMENSION_BY_HEADER = {
    key(spelling): dimension
    for dimension, spellings in DIMENSION_SYNONYMS.items()
    for spelling in spellings
}

#: Dimensions no series reads the value of.
#:
#: The three series below sum establishment and age group out: the panels
#: report prisoners held by offence set and sex, not by prison or by age. The
#: columns still have to be read, because a published table carries both the
#: parts and the total and dropping the total is the only thing standing
#: between the site and a doubled figure, but once that is known the value
#: itself is not needed. So the reader keeps whether each cell was a published
#: total for these, and adds the cells behind it together as it reads.
#:
#: That is what makes the prison population data tool readable at all. It is
#: published for every establishment and every age band, which is more cells
#: than a runner can hold as records, and it cost one quarterly refresh its
#: runner before this. Move a dimension out of this set and the reader starts
#: holding its cells apart again; read one of these by value in a series below
#: and the value will be one of the two words under this comment rather than
#: the name of a prison.
SUMMED_OUT_DIMENSIONS = frozenset(
    {
        "age_group",
        "establishment",
        # The outcomes archive is published by force, month, ethnicity and
        # defendant type as well. The court panels are national and annual,
        # so all four are summed out. Police force area is the one worth
        # knowing about: the file carries it, so a force level court series
        # is possible, and nothing on the site claims one today.
        "force",
        "month",
        "ethnicity",
        "ethnicity_detailed",
        "defendant_type",
    }
)

#: What a summed out dimension's value becomes. Only is_total() is ever asked
#: of either, and each answers the way the cells behind it did.
PUBLISHED_TOTAL = "Total"
PART_OF_A_TOTAL = "A part"

#: Measure names as the published files write them, mapped to our own.
MEASURE_SYNONYMS: dict[str, str] = {
    key("proceeded against"): MEASURE_PROCEEDED,
    key("proceedings"): MEASURE_PROCEEDED,
    key("prosecuted"): MEASURE_PROCEEDED,
    key("convicted"): MEASURE_CONVICTED,
    key("convictions"): MEASURE_CONVICTED,
    key("found guilty"): MEASURE_CONVICTED,
    key("sentenced"): MEASURE_SENTENCED,
    key("total sentenced"): MEASURE_SENTENCED,
    key("immediate custody"): MEASURE_IMMEDIATE_CUSTODY,
    key("immediate custodial sentence"): MEASURE_IMMEDIATE_CUSTODY,
    key("sentenced to immediate custody"): MEASURE_IMMEDIATE_CUSTODY,
}

ADMISSION_SYNONYMS: dict[str, str] = {
    key("untried"): ADMISSION_REMAND_UNTRIED,
    key("remand untried"): ADMISSION_REMAND_UNTRIED,
    key("untried prisoners"): ADMISSION_REMAND_UNTRIED,
    key("convicted unsentenced"): ADMISSION_REMAND_CONVICTED_UNSENTENCED,
    key("remand convicted unsentenced"): ADMISSION_REMAND_CONVICTED_UNSENTENCED,
    key("convicted but unsentenced"): ADMISSION_REMAND_CONVICTED_UNSENTENCED,
    key("immediate custodial sentence"): ADMISSION_IMMEDIATE_CUSTODIAL_SENTENCE,
    key("sentenced"): ADMISSION_IMMEDIATE_CUSTODIAL_SENTENCE,
}


# ---------------------------------------------------------------------------
# Cells and periods
# ---------------------------------------------------------------------------


@dataclass
class Suppression:
    """How many cells were published as suppressed, and where."""

    count: int = 0
    examples: list[str] = field(default_factory=list)

    def record(self, where: str) -> None:
        self.count += 1
        if len(self.examples) < 10:
            self.examples.append(where)


def read_count(value: object, where: str, suppression: Suppression) -> int | None:
    """A published cell as a count, or None when it was suppressed.

    None is not zero and is never treated as zero. A suppressed cell means the
    value is two or fewer and was withheld; adding it as zero would understate
    a total and adding it as two would invent a figure.
    """
    text = text_of(value).strip()
    if text == "" or text.lower() in SUPPRESSED_MARKERS:
        suppression.record(where)
        return None
    return to_int(text)


YEAR_RE = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")

#: "Q2 2026" and "2026 Q2", the two orders the published tables use.
EXPLICIT_QUARTER_RE = re.compile(
    r"(?:(Q[1-4])\D{0,3}(\d{4}))|(?:(\d{4})\D{0,3}(Q[1-4]))", re.IGNORECASE
)

#: A month, in full or abbreviated, anywhere before a four digit year:
#: "April to June 2026", "Apr-Jun 2026", "30 September 2026".
MONTH_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b", re.IGNORECASE
)

MONTH_NUMBERS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

MONTH_NAMES = {
    1: "January", 2: "February", 3: "March", 4: "April", 5: "May", 6: "June",
    7: "July", 8: "August", 9: "September", 10: "October", 11: "November",
    12: "December",
}

#: A quarter is named by the month it starts in, which is how the receptions
#: tables head their columns.
QUARTER_OF_MONTH = {1: "Q1", 2: "Q1", 3: "Q1", 4: "Q2", 5: "Q2", 6: "Q2",
                    7: "Q3", 8: "Q3", 9: "Q3", 10: "Q4", 11: "Q4", 12: "Q4"}


def parse_period(label: object, period_kind: str) -> tuple[str, str] | None:
    """Turn a column heading into (period id, period label), or None.

    The id sorts chronologically as a string, because every chart on this site
    orders periods by that id rather than by position in the file.
    """
    text = text_of(label).strip()
    if not text:
        return None

    if period_kind == "year_ending_june":
        match = YEAR_RE.search(text)
        if not match:
            return None
        year = match.group(0)
        return year, f"year ending June {year}"

    if period_kind == "calendar_year":
        match = YEAR_RE.search(text)
        if not match:
            return None
        year = match.group(0)
        return year, year

    if period_kind == "calendar_quarter":
        explicit = EXPLICIT_QUARTER_RE.search(text)
        if explicit:
            groups = [g for g in explicit.groups() if g]
            qtr = next(g.upper() for g in groups if re.fullmatch(r"[Qq][1-4]", g))
            year = next(g for g in groups if re.fullmatch(r"\d{4}", g))
            return f"{year}{qtr}", f"{qtr} {year}"
        year_match = YEAR_RE.search(text)
        month_match = MONTH_RE.search(text)
        if year_match and month_match:
            # The first month named is the one the quarter starts in: the
            # column heading "April to June 2026" is Q2, not Q3.
            number = MONTH_NUMBERS[month_match.group(1).lower()[:3]]
            return (
                f"{year_match.group(0)}{QUARTER_OF_MONTH[number]}",
                f"{QUARTER_OF_MONTH[number]} {year_match.group(0)}",
            )
        return None

    if period_kind == "snapshot_date":
        year_match = YEAR_RE.search(text)
        if not year_match:
            return None
        year = year_match.group(0)
        month_match = MONTH_RE.search(text)
        if month_match:
            number = MONTH_NUMBERS[month_match.group(1).lower()[:3]]
            return f"{year}-{number:02d}", f"{MONTH_NAMES[number]} {year}"
        return year, year

    raise MojFormatError(f"Unknown period kind {period_kind!r}")


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def offence_sets(offence_group: str, offence: str) -> tuple[str, ...]:
    """Which of the three offence sets a published row belongs to.

    A row can be in two of them: a shoplifting row is also a theft row and is
    also part of all offences. The sets are built by summing rows, so a row
    that belongs to two sets is added to both, and nothing is double counted
    inside one set.
    """
    sets = [OFFENCE_SET_ALL]
    if THEFT_GROUP_PATTERN.search(offence_group or ""):
        sets.append(OFFENCE_SET_THEFT)
    if SHOPLIFTING_PATTERN.search(offence or ""):
        sets.append(OFFENCE_SET_SHOPLIFTING)
        if OFFENCE_SET_THEFT not in sets:
            # Theft from shops sits inside offence group 04 in every edition.
            # If an edition ever files it elsewhere, the brief's definition of
            # theft would no longer contain shoplifting and the panel would
            # show a part larger than its whole.
            raise MojFormatError(
                f"{offence!r} reads as shoplifting but its offence group "
                f"{offence_group!r} does not read as theft offences. The two "
                "definitions in docs/METHODOLOGY.md no longer nest."
            )
    return tuple(sets)


def normalise_sex(value: object) -> str:
    text = text_of(value).strip()
    if not text:
        return SEX_ALL
    lowered = text.lower()
    if lowered in {"all", "total", "all persons", "persons", "both", "all sexes"}:
        return SEX_ALL
    if lowered.startswith("f"):
        return "Female"
    if lowered.startswith("m"):
        return "Male"
    # "Not known" and "Other" are published and are neither female nor male.
    # They are kept under their own label so that a share of female admissions
    # has a denominator that adds up.
    return text.title()


def short_sentence_band(value: object) -> bool:
    """Is this sentence length band twelve months or less?

    Bands are published with a leading number, "01: Up to and including 1
    month" through to "08: Over 12 months up to and including 18 months" in
    some editions. The brief fixes the rule as bands 01 to 08, so the number is
    what is read, and a band with no readable number stops the build.
    """
    text = text_of(value).strip()
    match = re.match(r"\s*(\d{1,2})", text)
    if not match:
        raise MojFormatError(
            f"Sentence length band {text!r} carries no leading band number, so "
            "it cannot be placed inside or outside twelve months or less."
        )
    return f"{int(match.group(1)):02d}" in SHORT_SENTENCE_BANDS


# ---------------------------------------------------------------------------
# Reading a published sheet
# ---------------------------------------------------------------------------


@dataclass
class Record:
    """The published cells that share one period and one set of dimensions.

    Usually one cell. A published table carries columns this reader does not
    keep, such as the age band on a prison table, and every cell that differs
    only in those is added together as the sheet is read rather than held as a
    record of its own and added later. The three series below sum those
    dimensions out in any case, so the figures are the same either way, and
    the memory a sheet costs follows the number of combinations the site uses
    rather than the number of cells the Ministry published. The prison
    population data tool is published cell by cell for every establishment and
    age band, and reading it a record at a time cost a quarterly refresh its
    runner.

    `cells` and `suppressed` carry what the count of records used to say: how
    many published cells are behind this figure, and how many of them were
    [c].
    """

    period: str
    period_label: str
    dimensions: dict[str, str]
    value: int | None
    cells: int = 1
    suppressed: int = 0


def classify_headers(
    headers: list[object], period_kind: str, where: str, ignore: tuple[str, ...] = ()
) -> tuple[dict[int, str], dict[int, tuple[str, str]], int | None, dict[int, str]]:
    """Place every column: a dimension, a period, the count, a measure, or an error.

    Returns (dimensions by index, periods by index, count index, measures by
    index, as the file heads them). A measure column is a count under the name
    of what it counts: the outcomes archive heads one column "Proceeded
    against" and the next "Convicted" rather than carrying a measure column
    and one count.

    `ignore` names columns this source publishes that are not data: the
    outcomes tool's own filter flags, and averages it has already worked out.
    Each is named in etl/moj_sources.py with its reason, because the whole
    point of the rule below is that nothing is skipped quietly.

    A column this vocabulary does not know stops the build. That is the whole
    point: a published table that gains a column, or renames one, changes what
    its rows mean, and a reader that skipped the unknown column would carry on
    producing numbers that are quietly about something else.
    """
    dimensions: dict[int, str] = {}
    periods: dict[int, tuple[str, str]] = {}
    count_index: int | None = None
    measures: dict[int, str] = {}
    unknown: list[tuple[int, str]] = []
    ignored = {key(name) for name in ignore}

    for index, header in enumerate(headers):
        text = text_of(header).strip()
        if not text:
            continue
        if key(text) in ignored:
            continue
        name = DIMENSION_BY_HEADER.get(key(text))
        if name == "count":
            count_index = index
            continue
        if name:
            dimensions[index] = name
            continue
        if key(text) in MEASURE_SYNONYMS:
            # The published heading, not our name for it. Every series below
            # reads the measure from the row and normalises it there, so a
            # measure column and a measure column heading reach them by the
            # same path and an unused measure is reported the same way.
            measures[index] = text
            continue
        parsed = parse_period(text, period_kind)
        if parsed:
            periods[index] = parsed
            continue
        unknown.append((index, text))

    if unknown:
        raise UnplacedColumns(
            f"{where}: {len(unknown)} column heading(s) could not be placed: "
            + "; ".join(repr(text) for _, text in unknown)
            + ". Every column has to be a dimension this reader knows, a "
            "period, or the count. Add the spelling to DIMENSION_SYNONYMS in "
            "etl/moj.py if it is a dimension already read here, and work out "
            "what the column means before adding anything else.",
            unknown,
        )
    if not dimensions and not periods:
        raise MojFormatError(f"{where}: no column headings were found at all.")
    if measures and count_index is not None:
        raise MojFormatError(
            f"{where}: the sheet has both a count column and "
            f"{len(measures)} column(s) named after a measure. One of them is "
            "counting something this reader cannot name, and adding the two "
            "together would double the figure."
        )
    if measures and periods:
        raise MojFormatError(
            f"{where}: the sheet has periods across the top and "
            f"{len(measures)} column(s) named after a measure. A cell cannot "
            "be in both at once."
        )
    if measures and "measure" in dimensions.values():
        raise MojFormatError(
            f"{where}: the sheet has a measure column and "
            f"{len(measures)} column(s) named after a measure."
        )
    return dimensions, periods, count_index, measures


def _what_those_columns_hold(
    rows, columns: list[tuple[int, str]], depth: int = 200, show: int = 6
) -> str:
    """A few of the values under each heading that could not be placed.

    Read from the rows that follow the heading, which the caller has not
    consumed yet. Nothing here can fail the build any harder than it has
    already failed, so a file too broken to read past its heading row says so
    and the original message stands.
    """
    seen: dict[str, list[str]] = {text: [] for _, text in columns}
    try:
        for row_number, row in enumerate(rows):
            if row_number >= depth:
                break
            cells = list(row)
            for index, text in columns:
                if index >= len(cells):
                    continue
                value = text_of(cells[index]).strip()
                if value and value not in seen[text] and len(seen[text]) < show:
                    seen[text].append(value)
    except Exception as error:  # noqa: BLE001 - a diagnostic, not a decision
        return f"\n\nThe rows under those headings could not be read either: {error}"

    lines = [
        f"  {text!r}: " + (", ".join(repr(value) for value in values) or "every cell empty")
        for _, text in columns
        for values in [seen[text]]
    ]
    return (
        f"\n\nWhat those columns hold, from the first {depth} rows:\n"
        + "\n".join(lines)
    )


def read_sheet(
    rows,
    period_kind: str,
    where: str,
    suppression: Suppression,
    views: StackedViews | None = None,
    ignore: tuple[str, ...] = (),
) -> list[Record]:
    """One sheet as records, in any of the three published shapes.

    The Ministry publishes all three. A long sheet has one row per combination
    and a count column. A matrix has dimensions down the left and periods
    across the top. A sheet of measure columns has one row per combination and
    a column per measure, headed with what it counts. Which one a sheet is
    follows from its headings rather than from which file it came from, so an
    edition that changes shape is read rather than mis-read.

    `views` reads one view of a sheet that stacks several; `ignore` names the
    columns this source publishes that are not data. Both are declared in
    etl/moj_sources.py.

    The sheet is read a row at a time and cells that share a period and every
    dimension this reader keeps are added together as they are read, so a
    table published for every establishment and age band costs what the series
    uses rather than what the Ministry published. See Record.
    """
    iterator = iter(rows)
    opening: list[list[object]] = []
    headers: list[object] | None = None
    for row in iterator:
        cells = list(row)
        if len(opening) < 4:
            opening.append(cells)
        if any(DIMENSION_BY_HEADER.get(key(cell)) for cell in cells):
            headers = cells
            break

    if headers is None:
        raise MojFormatError(
            f"{where}: no row carries a column heading this reader knows. The "
            f"first rows were: "
            + "; ".join(repr([text_of(cell) for cell in row][:6]) for row in opening)
        )

    try:
        dimensions, periods, count_index, measures = classify_headers(
            headers, period_kind, where, ignore
        )
    except UnplacedColumns as error:
        # The rows are here and the vocabulary is not, so this is the only
        # place that can say what the unknown columns hold. A refresh is the
        # only run that sees these files and it takes a quarter of an hour, so
        # the failure answers the next question rather than leaving it.
        raise MojFormatError(str(error) + _what_those_columns_hold(iterator, error.columns))

    order = [dimensions[index] for index in sorted(dimensions)]

    if (VIEW_COLUMN in order) != (views is not None):
        raise MojFormatError(
            f"{where}: the sheet has a {VIEW_COLUMN!r} column but no view was "
            "asked for. Several views of the same prisoners are stacked in "
            "one sheet and adding two of them together counts the prison "
            "twice, so `views` in etl/moj_sources.py has to say which one to "
            "read."
            if views is None
            else f"{where}: a view was asked for but the sheet has no "
            f"{VIEW_COLUMN!r} column. Its columns are: "
            + ", ".join(order)
            + ". Check the workbook and update `views` in etl/moj_sources.py."
        )
    if views is not None:
        if BREAKDOWN_COLUMN not in order:
            raise MojFormatError(
                f"{where}: the view {views.wanted!r} was asked for but the "
                f"sheet has no breakdown column. Its columns are: "
                + ", ".join(order)
                + "."
            )
        if views.breakdown in order:
            raise MojFormatError(
                f"{where}: the view {views.wanted!r} breaks down by "
                f"{views.breakdown!r} and the sheet already has a column of "
                "that name. One of them would overwrite the other, so which "
                "is which has to be settled before the sheet is read."
            )
        # From here the breakdown column is the dimension this view breaks
        # down by, and the view column has done its work.
        order = [
            views.breakdown if name == BREAKDOWN_COLUMN else name
            for name in order
            if name != VIEW_COLUMN
        ]

    if measures:
        order = order + ["measure"]

    summed_out = [name for name in order if name in SUMMED_OUT_DIMENSIONS]
    views_seen: list[str] = []

    # Keyed by period and by the dimensions in header order, which is the same
    # order for every row of the sheet, so the key costs a tuple rather than a
    # sort.
    folded: dict[tuple, Record] = {}

    def add(period: str, label: str, values: dict[str, str], value: int | None) -> None:
        bucket = (period, tuple(values[name] for name in order))
        record = folded.get(bucket)
        if record is None:
            folded[bucket] = Record(
                period=period,
                period_label=label,
                # Copied, because a sheet of measure columns reuses one row's
                # values for every measure on it.
                dimensions=dict(values),
                value=value,
                cells=1,
                suppressed=1 if value is None else 0,
            )
            return
        record.cells += 1
        if value is None:
            record.suppressed += 1
        elif record.value is None:
            record.value = value
        else:
            record.value += value

    for row_number, row in enumerate(iterator, start=1):
        cells = list(row) + [None] * (len(headers) - len(row))
        values = {name: text_of(cells[index]).strip() for index, name in dimensions.items()}
        if not any(values.values()):
            continue

        if views is not None:
            found = values.pop(VIEW_COLUMN)
            if not matches_table(found, views.wanted):
                if found and found not in views_seen and len(views_seen) < 20:
                    views_seen.append(found)
                continue
            values[views.breakdown] = values.pop(BREAKDOWN_COLUMN)

        # After the emptiness test, which is about the published row, and
        # before the key is built, which is what does the adding together.
        for name in summed_out:
            values[name] = (
                PUBLISHED_TOTAL if is_total(values[name]) else PART_OF_A_TOTAL
            )

        if count_index is not None or measures:
            parsed = parse_period(values.get("period", ""), period_kind)
            if not parsed:
                raise MojFormatError(
                    f"{where}: row {row_number} has no readable period. Its "
                    f"period column held {values.get('period', '')!r}."
                )
            period, label = parsed
            if count_index is not None:
                add(
                    period,
                    label,
                    values,
                    read_count(
                        cells[count_index], f"{where} row {row_number}", suppression
                    ),
                )
                continue
            for index, measure_name in measures.items():
                # One row, one record per measure column. `values` is reused
                # and Record copies it.
                values["measure"] = measure_name
                add(
                    period,
                    label,
                    values,
                    read_count(
                        cells[index],
                        f"{where} row {row_number} {measure_name}",
                        suppression,
                    ),
                )
            continue

        for index, (period, label) in periods.items():
            add(
                period,
                label,
                values,
                read_count(
                    cells[index], f"{where} row {row_number} {label}", suppression
                ),
            )

    if not folded:
        if views is not None:
            raise MojFormatError(
                f"{where}: no row belongs to the view {views.wanted!r}. The "
                "views in the sheet are: "
                + (", ".join(repr(name) for name in views_seen) or "none at all")
                + ". Update `views` in etl/moj_sources.py to one of them, and "
                "check what its breakdown column holds before reading it."
            )
        raise MojFormatError(f"{where}: the sheet carried headings but no data rows.")
    return list(folded.values())


def sheets_wanted(
    read_sheets, path: Path, tables: tuple[str, ...]
) -> Iterator[tuple[str, Iterator[list[object]]]]:
    """The sheets of a workbook that hold the tables we asked for.

    A file with no table list is read whole, which is the CSV case. A file with
    a table list must yield every table named: a missing one stops the build
    and lists the sheets that were there, because a renamed sheet is how a
    panel silently loses a series.

    Each sheet is handed on as it is reached and its rows are left as they
    came, so a sheet is read a row at a time by whoever asked for it rather
    than held whole here first. The prison population data tool has more rows
    than a build runner can hold, and holding them was the reason a quarterly
    refresh lost its runner. The check for a missing table therefore comes at
    the end, once every sheet has been offered.
    """
    seen: list[str] = []
    matched: set[str] = set()

    for name, rows in read_sheets(path):
        seen.append(str(name))
        if not tables:
            yield str(name), rows
            continue
        hits = [wanted for wanted in tables if matches_table(name, wanted)]
        if hits:
            matched.update(hits)
            yield str(name), rows

    missing = [wanted for wanted in tables if wanted not in matched]
    if missing:
        raise MojFormatError(
            f"{path.name}: tables {', '.join(missing)} are not in the file. "
            f"Its sheets are: {', '.join(seen)}. Table numbering changes "
            "between editions, so check the bulletin and update `tables` in "
            "etl/moj_sources.py."
        )


# ---------------------------------------------------------------------------
# Totals and parts
# ---------------------------------------------------------------------------

TOTAL_LABELS = {"", "all", "total", "all offences", "all ages", "all persons",
                "persons", "both", "all sexes", "all types", "all establishments",
                "england and wales", "total all offences",
                # For the dimensions the outcomes archive publishes that no
                # series reads. None of these spellings has been seen in these
                # files, which publish a fact table for a pivot tool and may
                # carry no total row at all. They are here because a total row
                # read as a part is how a figure silently doubles, and the only
                # other thing standing between that and the site is the
                # reconciliation targets in etl/reconciliation_moj.yml.
                "all police force areas", "all forces", "all force areas",
                "all months", "all ethnicities", "all defendant types",
                "all age ranges", "all age groups", "all defendants"}


def is_total(value: str) -> bool:
    return key(value) in {key(label) for label in TOTAL_LABELS}


def drop_published_totals(records: list[Record], dimension: str) -> list[Record]:
    """Remove a published subtotal row when its parts are in the same table.

    Published tables carry both. Summing the parts and the total together is
    the most common way to double a figure without noticing, and it does not
    announce itself: the chart simply shows twice the truth. So where a
    dimension has any real value, rows carrying its total are dropped and the
    total is recomputed from the parts. Where the dimension has only totals,
    they are the data and are kept.
    """
    has_parts = any(
        not is_total(record.dimensions.get(dimension, "")) for record in records
    )
    if not has_parts:
        return records
    return [
        record
        for record in records
        if not is_total(record.dimensions.get(dimension, ""))
    ]


def _sum(values: list[int | None]) -> int | None:
    """Sum what was published. All suppressed means no figure, not zero."""
    present = [value for value in values if value is not None]
    return sum(present) if present else None


# ---------------------------------------------------------------------------
# The three series
# ---------------------------------------------------------------------------


def build_court_outcomes(records: list[Record], unused_measures: dict[str, int]) -> list[dict]:
    """Defendants proceeded against, convicted, sentenced and sent to custody.

    One row per period, offence set, sex and measure. Age group is summed out
    here and kept in the coverage report: the panels do not use it, and
    carrying an unused dimension into the site would be four times the rows for
    nothing. The brief asks for sex, and sex is kept.
    """
    for dimension in (
        "offence",
        "age_group",
        "sex",
        "force",
        "month",
        "ethnicity",
        "ethnicity_detailed",
        "defendant_type",
    ):
        records = drop_published_totals(records, dimension)

    # The sentence length band rule is applied only to the rows that carry a
    # band. Applied to the whole table it would delete every row of every other
    # measure at once, because a proceeded against row has no band and would
    # read as a published total across bands. That mistake removes four of the
    # five measures and leaves a chart that still draws.
    is_custody = (
        lambda record: MEASURE_SYNONYMS.get(key(record.dimensions.get("measure", "")))
        == MEASURE_IMMEDIATE_CUSTODY
    )
    custody = drop_published_totals([r for r in records if is_custody(r)], "sentence_band")
    records = [r for r in records if not is_custody(r)] + custody

    buckets: dict[tuple[str, str, str, str, str], list[int | None]] = {}
    for record in records:
        measure_name = MEASURE_SYNONYMS.get(key(record.dimensions.get("measure", "")))
        if measure_name is None:
            label = record.dimensions.get("measure", "")
            if label:
                unused_measures[label] = unused_measures.get(label, 0) + record.cells
            continue

        sets = offence_sets(
            record.dimensions.get("offence_group", ""),
            record.dimensions.get("offence", ""),
        )
        sex = normalise_sex(record.dimensions.get("sex", ""))
        band = record.dimensions.get("sentence_band", "")

        measures = [measure_name]
        if measure_name == MEASURE_IMMEDIATE_CUSTODY and band:
            # The same cell is both an immediate custody count and, when its
            # band is twelve months or less, part of the shorter total. It is
            # added to both, and the two are never added to each other.
            if short_sentence_band(band):
                measures.append(MEASURE_SHORT_CUSTODY)

        for offence_set in sets:
            for measure in measures:
                for sex_key in {sex, SEX_ALL}:
                    bucket = (record.period, record.period_label, offence_set, sex_key, measure)
                    buckets.setdefault(bucket, []).append(record.value)

    return [
        {
            "period": period,
            "period_label": label,
            "offence_set": offence_set,
            "sex": sex,
            "measure": measure,
            "value": _sum(values),
        }
        for (period, label, offence_set, sex, measure), values in sorted(buckets.items())
    ]


def build_admissions(
    records: list[Record], admission_kinds: tuple[str, ...]
) -> list[dict]:
    """Prison admissions, on remand and under an immediate custodial sentence.

    `admission_kinds` says what the table counts. A remand table carries a
    remand type column and is split by it; a sentenced admissions table carries
    no such column and every row is one admission type.
    """
    for dimension in ("offence", "sex", "remand_type"):
        records = drop_published_totals(records, dimension)

    buckets: dict[tuple[str, str, str, str, str], list[int | None]] = {}
    for record in records:
        sets = offence_sets(
            record.dimensions.get("offence_group", ""),
            record.dimensions.get("offence", ""),
        )
        sex = normalise_sex(record.dimensions.get("sex", ""))
        remand_type = record.dimensions.get("remand_type", "")
        if remand_type:
            admission = ADMISSION_SYNONYMS.get(key(remand_type))
            if admission is None:
                raise MojFormatError(
                    f"Remand type {remand_type!r} is not one this reader knows. "
                    "The panel reports untried and convicted unsentenced "
                    "admissions separately, so a third type has to be placed "
                    "by hand rather than folded into one of them."
                )
            admissions = (admission,)
        else:
            admissions = admission_kinds

        for offence_set in sets:
            for admission in admissions:
                for sex_key in {sex, SEX_ALL}:
                    bucket = (
                        record.period,
                        record.period_label,
                        offence_set,
                        sex_key,
                        admission,
                    )
                    buckets.setdefault(bucket, []).append(record.value)

    return [
        {
            "period": period,
            "period_label": label,
            "offence_set": offence_set,
            "sex": sex,
            "admission_type": admission,
            "value": _sum(values),
        }
        for (period, label, offence_set, sex, admission), values in sorted(buckets.items())
    ]


def build_population(records: list[Record], suppression: Suppression) -> list[dict]:
    """Prisoners held on one day, by offence set and sex.

    Establishments are summed out. Every custody type is included, remand as
    well as sentenced, which is why this series is larger than the sentenced
    population reported elsewhere. Suppressed cells are excluded and counted,
    so a total here is a total of what was published rather than an estimate of
    what was held.
    """
    for dimension in ("offence", "sex", "establishment"):
        records = drop_published_totals(records, dimension)

    buckets: dict[tuple[str, str, str, str], list[int | None]] = {}
    dropped: dict[tuple[str, str, str, str], int] = {}
    for record in records:
        sets = offence_sets(
            record.dimensions.get("offence_group", ""),
            record.dimensions.get("offence", ""),
        )
        sex = normalise_sex(record.dimensions.get("sex", ""))
        for offence_set in sets:
            for sex_key in {sex, SEX_ALL}:
                bucket = (record.period, record.period_label, offence_set, sex_key)
                buckets.setdefault(bucket, []).append(record.value)
                if record.suppressed:
                    dropped[bucket] = dropped.get(bucket, 0) + record.suppressed

    _ = suppression
    return [
        {
            "period": period,
            "period_label": label,
            "offence_set": offence_set,
            "sex": sex,
            "value": _sum(values),
            "suppressed_cells": dropped.get((period, label, offence_set, sex), 0),
        }
        for (period, label, offence_set, sex), values in sorted(buckets.items())
    ]


# ---------------------------------------------------------------------------
# Putting the files together
# ---------------------------------------------------------------------------

#: What each table counts, by the identifier the bulletin gives it. A remand
#: table carries its own remand type column and is split by it, so the kinds
#: here are only used for a table that has no such column.
TABLE_ADMISSION_KINDS: dict[str, tuple[str, ...]] = {
    "2.A.8": (ADMISSION_REMAND_UNTRIED, ADMISSION_REMAND_CONVICTED_UNSENTENCED),
    "2.Q.7": (ADMISSION_REMAND_UNTRIED, ADMISSION_REMAND_CONVICTED_UNSENTENCED),
    "2.A.12": (ADMISSION_IMMEDIATE_CUSTODIAL_SENTENCE,),
    "2.Q.9": (ADMISSION_IMMEDIATE_CUSTODIAL_SENTENCE,),
}

TABLE_NAMES = {
    "moj_court_outcomes": "Court outcomes for theft and shoplifting",
    "moj_prison_admissions": "Prison admissions on remand and under sentence",
    "moj_prison_population": "Prisoners held, by offence set and sex",
}


def _admission_kinds_for(sheet_name: str) -> tuple[str, ...]:
    for table, kinds in TABLE_ADMISSION_KINDS.items():
        if matches_table(sheet_name, table):
            return kinds
    raise MojFormatError(
        f"Sheet {sheet_name!r} matched a wanted table but this reader does not "
        "know what that table counts. Add it to TABLE_ADMISSION_KINDS."
    )


def _what_the_file_holds(read_sheets, path: Path, values: bool = False) -> str:
    """Every sheet or archive member in a file, with its headings.

    A workbook that fails on its first sheet says nothing about the rest of
    itself, and the archives the Ministry publishes hold several tables where
    only one is wanted. Reading the names again costs a second open of the
    file, which is nothing next to the quarter of an hour a refresh takes to
    say anything at all.

    With `values`, a few of the figures or labels under each heading come too.
    That is how the log says what the tables this reader passed over are made
    of, which is the question a refresh otherwise leaves for the next one.
    """
    if not path.exists():
        return ""
    try:
        held = []
        for name, rows in read_sheets(path):
            held.append(f"  {name}: " + (_sheet_outline(rows, values) or "no headings"))
    except Exception as error:  # noqa: BLE001 - a diagnostic, not a decision
        return f"\n\n{path.name}: its sheets could not be listed either: {error}"
    if not held:
        return f"\n\n{path.name} holds no sheet at all."
    return f"\n\n{path.name} holds:\n" + "\n".join(held)


def _sheet_outline(
    rows, values: bool, depth: int = 8, columns: int = 30, show: int = 3, under: int = 40
) -> str:
    """What a sheet this reader did not read is made of.

    The outcomes archive holds three tables and only one is wanted. Which one
    cannot be told from its name, and the names of its columns do not always
    settle it either, so the headings come with a few of the values under them.
    """
    try:
        headings: list[str] = []
        for row_number, row in enumerate(rows):
            if row_number >= depth:
                return ""
            cells = [text_of(cell).strip() for cell in row]
            filled = [cell for cell in cells if cell]
            if len(filled) >= 2:
                headings = [cell for cell in cells][:columns]
                break
        else:
            return ""
        if not values:
            return ", ".join(repr(cell) for cell in headings if cell)

        seen: list[list[str]] = [[] for _ in headings]
        for row_number, row in enumerate(rows):
            if row_number >= under:
                break
            cells = list(row)
            for index, _ in enumerate(headings):
                if index >= len(cells):
                    continue
                value = text_of(cells[index]).strip()
                if value and value not in seen[index] and len(seen[index]) < show:
                    seen[index].append(value)
        return "; ".join(
            f"{heading!r} ({', '.join(repr(value) for value in seen[index]) or 'empty'})"
            for index, heading in enumerate(headings)
            if heading
        )
    except Exception:  # noqa: BLE001 - a diagnostic, not a decision
        return ""


def _read_file(
    entry: dict,
    raw_dir: Path,
    read_sheets,
    tables: dict[str, list[dict]],
    log: list[str],
    suppression: Suppression,
    unused_measures: dict[str, int],
) -> dict:
    """One file named in the manifest, read into the tables it contributes to.

    Adds to the run's accumulators and returns the file's coverage record.
    Anything it cannot read raises MojFormatError, which the caller collects
    rather than letting it stop the pass.
    """
    kind = entry.get("kind", "")
    path = raw_dir / entry["filename"]
    if not path.exists():
        raise MojFormatError(
            f"{entry['filename']} is named in the manifest but is not in "
            f"{raw_dir}. Run etl/fetch.py --only moj."
        )
    period_kind = entry.get("period_kind") or ""
    wanted = tuple(entry.get("tables") or ())
    sheets_read: list[str] = []

    # The manifest carries what a file is and where it came from. How to read
    # it is a property of the series rather than of the download, so the view
    # and the ignored columns are looked up from the descriptor by kind: a
    # manifest written before either existed still reads.
    source = SOURCES_BY_KIND.get(kind)
    views = source.views if source else None
    ignore = source.ignore if source else ()

    for sheet_name, rows in sheets_wanted(read_sheets, path, wanted):
        sheets_read.append(sheet_name)
        where = f"{entry['filename']} [{sheet_name}]"
        records = read_sheet(rows, period_kind, where, suppression, views, ignore)
        cells = sum(record.cells for record in records)
        log.append(f"{where}: {cells} published cells in {len(records)} combinations")

        if kind == "moj_cjsq_outcomes_by_offence":
            tables["moj_court_outcomes"].extend(
                build_court_outcomes(records, unused_measures)
            )
        elif kind in ("moj_omsq_receptions_annual", "moj_omsq_receptions_quarterly"):
            tables["moj_prison_admissions"].extend(
                build_admissions(records, _admission_kinds_for(sheet_name))
            )
        elif kind == "moj_omsq_prison_population":
            tables["moj_prison_population"].extend(
                build_population(records, suppression)
            )
        else:
            raise MojFormatError(
                f"{where}: manifest kind {kind!r} is not one this reader "
                "handles."
            )

    if path.suffix.lower() == ".zip" and wanted:
        # An archive of tables is a file whose members this reader chooses
        # between, and the choice is the thing most likely to be wrong. So
        # every run says what the members it passed over are made of, rather
        # than leaving that to a failure a quarter of an hour into the next
        # one.
        log.append(
            f"{entry['filename']}: read {', '.join(sheets_read)} of"
            + _what_the_file_holds(read_sheets, path, values=True)
        )

    return {
        "filename": entry["filename"],
        "kind": kind,
        "period_kind": period_kind,
        "tables": list(wanted),
        "sheets_read": sheets_read,
        "url": entry.get("url"),
        "sha256": entry.get("sha256"),
    }


def process(entries: list[dict], raw_dir: Path, read_sheets) -> tuple[dict[str, list[dict]], dict]:
    """Read every Ministry of Justice file named in the manifest.

    Returns the derived tables and a coverage report. Absent files are not an
    error: the Ministry series was added in December 2026, and a build made
    from a manifest written before that has none of them. It is a missing
    panel on one page, reported as such, rather than a failed build of the
    whole site.
    """
    tables: dict[str, list[dict]] = {
        "moj_court_outcomes": [],
        "moj_prison_admissions": [],
        "moj_prison_population": [],
    }
    suppression = Suppression()
    unused_measures: dict[str, int] = {}
    read: list[dict] = []
    log: list[str] = []

    problems: list[str] = []
    for entry in sorted(entries, key=lambda item: item["filename"]):
        try:
            read.append(
                _read_file(
                    entry,
                    raw_dir,
                    read_sheets,
                    tables,
                    log,
                    suppression,
                    unused_measures,
                )
            )
        except MojFormatError as error:
            problems.append(
                str(error) + _what_the_file_holds(read_sheets, raw_dir / entry["filename"])
            )

    if problems:
        # Every file that failed, not the first of them. A quarterly refresh
        # is the only run that sees the published files, and the files are
        # read in one pass, so stopping at the first means one workbook hides
        # what the other three would have said and costs a whole run to learn
        # it.
        heading = (
            f"{len(problems)} of the {len(entries)} Ministry of Justice files "
            "could not be read:"
            if len(problems) > 1
            else "A Ministry of Justice file could not be read:"
        )
        raise MojFormatError(heading + "\n\n" + "\n\n".join(problems))

    coverage = {
        "files": read,
        "suppressed_cells": suppression.count,
        "suppressed_examples": suppression.examples,
        "measures_present_but_unused": dict(sorted(unused_measures.items())),
        "row_counts": {name: len(rows) for name, rows in tables.items()},
        "log": log,
    }
    return tables, coverage
