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
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import text_of, to_int  # noqa: E402
from moj_sources import matches_table  # noqa: E402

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


# ---------------------------------------------------------------------------
# Header vocabulary
# ---------------------------------------------------------------------------


def key(value: object) -> str:
    """The comparable form of a header or label: case and spacing are not meaning."""
    return re.sub(r"[^a-z0-9]+", " ", text_of(value).lower()).strip()


#: Each dimension, and every spelling seen or plausibly used for it. A header
#: outside this vocabulary stops the build rather than being ignored, because
#: an ignored column is how a breakdown silently becomes a total.
DIMENSION_SYNONYMS: dict[str, tuple[str, ...]] = {
    "period": (
        "year", "year ending", "12 months ending", "period", "time period",
        "quarter", "year and quarter", "date", "as at", "snapshot date",
    ),
    "sex": ("sex", "gender", "sex of offender", "sex of prisoner"),
    "age_group": ("age group", "age", "age band", "age group of offender"),
    "offence_group": (
        "offence group", "offence type", "offence group description",
        "offence group name",
    ),
    "offence": (
        "offence", "detailed offence", "offence description", "offence code",
        "offence and description",
    ),
    "sentence_band": (
        "custodial sentence length", "sentence length", "sentence length band",
        "custodial sentence length band", "sentence length group",
    ),
    "remand_type": ("remand type", "type of remand", "custody type", "remand status"),
    "establishment": ("establishment", "prison", "establishment name"),
    "measure": (
        "measure", "outcome", "outcome of proceedings", "disposal",
        "sentence outcome", "measure name",
    ),
    "count": ("count", "value", "number", "frequency", "total", "offenders", "defendants"),
}

DIMENSION_BY_HEADER = {
    key(spelling): dimension
    for dimension, spellings in DIMENSION_SYNONYMS.items()
    for spelling in spellings
}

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
    """One published cell, with every dimension that described it."""

    period: str
    period_label: str
    dimensions: dict[str, str]
    value: int | None


def classify_headers(
    headers: list[object], period_kind: str, where: str
) -> tuple[dict[int, str], dict[int, tuple[str, str]], int | None]:
    """Place every column: a dimension, a period, the count, or an error.

    Returns (dimensions by index, periods by index, count index).

    A column this vocabulary does not know stops the build. That is the whole
    point: a published table that gains a column, or renames one, changes what
    its rows mean, and a reader that skipped the unknown column would carry on
    producing numbers that are quietly about something else.
    """
    dimensions: dict[int, str] = {}
    periods: dict[int, tuple[str, str]] = {}
    count_index: int | None = None
    unknown: list[str] = []

    for index, header in enumerate(headers):
        text = text_of(header).strip()
        if not text:
            continue
        name = DIMENSION_BY_HEADER.get(key(text))
        if name == "count":
            count_index = index
            continue
        if name:
            dimensions[index] = name
            continue
        parsed = parse_period(text, period_kind)
        if parsed:
            periods[index] = parsed
            continue
        unknown.append(text)

    if unknown:
        raise MojFormatError(
            f"{where}: {len(unknown)} column heading(s) could not be placed: "
            + "; ".join(repr(item) for item in unknown)
            + ". Every column has to be a dimension this reader knows, a "
            "period, or the count. Add the spelling to DIMENSION_SYNONYMS in "
            "etl/moj.py if it is a dimension already read here, and work out "
            "what the column means before adding anything else."
        )
    if not dimensions and not periods:
        raise MojFormatError(f"{where}: no column headings were found at all.")
    return dimensions, periods, count_index


def read_sheet(
    rows, period_kind: str, where: str, suppression: Suppression
) -> list[Record]:
    """Every cell of one sheet as a Record, in either published shape.

    The Ministry publishes both shapes. The Criminal Justice CSVs are long: one
    row per combination, with a count column. The prison tables are matrices:
    dimensions down the left, periods across the top. Which one a sheet is
    follows from whether it has a count column, not from which file it came
    from, so an edition that changes shape is read rather than mis-read.
    """
    materialised = [list(row) for row in rows]
    header_index: int | None = None
    for index, row in enumerate(materialised):
        if any(DIMENSION_BY_HEADER.get(key(cell)) for cell in row):
            header_index = index
            break
    if header_index is None:
        raise MojFormatError(
            f"{where}: no row carries a column heading this reader knows. The "
            f"first rows were: "
            + "; ".join(
                repr([text_of(cell) for cell in row][:6]) for row in materialised[:4]
            )
        )

    headers = materialised[header_index]
    dimensions, periods, count_index = classify_headers(headers, period_kind, where)

    records: list[Record] = []
    for row_number, row in enumerate(materialised[header_index + 1 :], start=1):
        cells = list(row) + [None] * (len(headers) - len(row))
        values = {name: text_of(cells[index]).strip() for index, name in dimensions.items()}
        if not any(values.values()):
            continue

        if count_index is not None:
            parsed = parse_period(values.get("period", ""), period_kind)
            if not parsed:
                raise MojFormatError(
                    f"{where}: row {row_number} has no readable period. Its "
                    f"period column held {values.get('period', '')!r}."
                )
            period, label = parsed
            records.append(
                Record(
                    period=period,
                    period_label=label,
                    dimensions=values,
                    value=read_count(
                        cells[count_index], f"{where} row {row_number}", suppression
                    ),
                )
            )
            continue

        for index, (period, label) in periods.items():
            records.append(
                Record(
                    period=period,
                    period_label=label,
                    dimensions=values,
                    value=read_count(
                        cells[index], f"{where} row {row_number} {label}", suppression
                    ),
                )
            )

    if not records:
        raise MojFormatError(f"{where}: the sheet carried headings but no data rows.")
    return records


def sheets_wanted(
    read_sheets, path: Path, tables: tuple[str, ...]
) -> list[tuple[str, list[list[object]]]]:
    """The sheets of a workbook that hold the tables we asked for.

    A file with no table list is read whole, which is the CSV case. A file with
    a table list must yield every table named: a missing one stops the build
    and lists the sheets that were there, because a renamed sheet is how a
    panel silently loses a series.
    """
    found: list[tuple[str, list[list[object]]]] = []
    seen: list[str] = []
    for name, rows in read_sheets(path):
        seen.append(str(name))
        if not tables:
            found.append((str(name), [list(row) for row in rows]))
            continue
        if any(matches_table(name, wanted) for wanted in tables):
            found.append((str(name), [list(row) for row in rows]))

    if tables:
        missing = [
            wanted
            for wanted in tables
            if not any(matches_table(name, wanted) for name, _ in found)
        ]
        if missing:
            raise MojFormatError(
                f"{path.name}: tables {', '.join(missing)} are not in the file. "
                f"Its sheets are: {', '.join(seen)}. Table numbering changes "
                "between editions, so check the bulletin and update `tables` in "
                "etl/moj_sources.py."
            )
    return found


# ---------------------------------------------------------------------------
# Totals and parts
# ---------------------------------------------------------------------------

TOTAL_LABELS = {"", "all", "total", "all offences", "all ages", "all persons",
                "persons", "both", "all sexes", "all types", "all establishments",
                "england and wales", "total all offences"}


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
    for dimension in ("offence", "age_group", "sex"):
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
                unused_measures[label] = unused_measures.get(label, 0) + 1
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
                if record.value is None:
                    dropped[bucket] = dropped.get(bucket, 0) + 1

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
    sheets = sheets_wanted(read_sheets, path, wanted)

    for sheet_name, rows in sheets:
        where = f"{entry['filename']} [{sheet_name}]"
        records = read_sheet(rows, period_kind, where, suppression)
        log.append(f"{where}: {len(records)} published cells")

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

    return {
        "filename": entry["filename"],
        "kind": kind,
        "period_kind": period_kind,
        "tables": list(wanted),
        "sheets_read": [name for name, _ in sheets],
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
            problems.append(str(error))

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
