#!/usr/bin/env python3
"""Generate synthetic raw files, so the pipeline can be exercised offline.

The fixtures have the shape of the published files: the same headers, the same
44 forces, the same outcome types, the same two count columns. The numbers are
invented. They exist to prove that fetch, transform and validate work end to
end, and to let the site be built and reviewed before the real extract runs.

The manifest this writes records provenance "fixture". Every part of the
pipeline reads that field, validate.py flags it, and the site renders a banner
on every page saying the figures are not real. A build carrying fixture
provenance must not be published.

Usage:
    python etl/make_fixtures.py
    python etl/make_fixtures.py --years 2014 2026
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import zipfile
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    CANONICAL_FORCES,
    OUTCOME_LABELS,
    resolve_data_root,
    write_json,
)

PATHS = resolve_data_root("fixture")

# The published header wording and column order, taken from the year ending
# March 2026 file. Nothing in the ETL is positional, but the fixture matching the
# published file means a header change shows up in CI rather than in production.
OUTCOMES_HEADERS = [
    "Financial Year",
    "Financial Quarter",
    "Force Name",
    "Offence Code",
    "Offence Description",
    "Offence Group",
    "Offence Subgroup",
    "Offence code expired",
    "Outcome Type",
    "Outcome Description",
    "Outcome Group",
    "Outcomes for offences that were recorded in the quarter",
    "Outcomes for investigations closed in the quarter",
]

CRIME_HEADERS = [
    "Financial Year",
    "Financial Quarter",
    "Force Name",
    "Offence Group",
    "Offence Subgroup",
    "Number of Offences",
]

# A small offence structure, enough to exercise the fraud toggle and the
# expired code flag without generating a file too large to work with.
# Offence groups and subgroups are spelled as the published files spell them,
# so that every pair here has an entry in etl/offence_subgroups.yml and the
# fixture build exercises the registry rather than a parallel vocabulary.
OFFENCES = [
    ("008", "Violence with injury", "Violence against the person", "Violence with injury", False),
    ("105A", "Common assault", "Violence against the person", "Violence without injury", False),
    ("019", "Rape", "Sexual offences", "Rape offences", False),
    ("049", "Theft from the person", "Theft offences", "Theft from the person", False),
    ("046", "Shoplifting", "Theft offences", "Shoplifting", False),
    ("092D", "Possession of cannabis", "Drug offences", "Possession of drugs", False),
    ("NFIB1", "Banking and credit industry fraud", "Fraud offences to 2012/13",
     "Fraud offences to 2012/13", False),
    ("053", "Retired vehicle interference code", "Theft offences", "Vehicle offences", True),
]

# Subgroups the Home Office renamed part way through the series, as the earliest
# year each spelling appears in. The published files carry two of these and say
# nothing about either, so the fixture carries one: a build that cannot merge
# two spellings of one subgroup fails here rather than on live data.
SUBGROUP_SPELLINGS: dict[str, list[tuple[int, str]]] = {
    "Rape offences": [(0, "Rape"), (2016, "Rape offences")],
}


def subgroup_spelling(subgroup: str, year_start: int) -> str:
    """The spelling the published files used for this subgroup in this year."""
    spelling = subgroup
    for from_year, published in SUBGROUP_SPELLINGS.get(subgroup, []):
        if year_start >= from_year:
            spelling = published
    return spelling

OUTCOME_GROUPS = {
    0: "Not yet assigned an outcome",
    1: "Charged/Summonsed",
    11: "Evidential difficulties",
    12: "Evidential difficulties",
    13: "Evidential difficulties",
    14: "Evidential difficulties",
    17: "Evidential difficulties",
    19: "Investigation complete - no suspect identified",
    20: "Other agency dealing",
    21: "Evidential difficulties",
    2: "Out-of-court (formal)",
    3: "Out-of-court (formal)",
    4: "Taken into consideration",
    5: "Investigation complete - no suspect identified",
    6: "Out-of-court (formal)",
    7: "Out-of-court (informal)",
    8: "Out-of-court (informal)",
    9: "Evidential difficulties",
    10: "Evidential difficulties",
    15: "Evidential difficulties",
    16: "Evidential difficulties",
    18: "Investigation complete - no suspect identified",
    22: "Diversionary activity",
}

# Force size multipliers, so the fixture has a plausible spread rather than 44
# identical forces. Invented, and only used to shape fixture numbers.
FORCE_SCALE = {force: 0.4 + (index % 11) * 0.35 for index, force in enumerate(CANONICAL_FORCES)}
FORCE_SCALE["Metropolitan Police"] = 8.0
FORCE_SCALE["City of London"] = 0.15
FORCE_SCALE["British Transport Police"] = 0.6


def outcome_types_for(financial_year_start: int) -> list[int]:
    """Outcome 22 only exists from 2019/20, as in the real series."""
    # Type 0, not yet assigned an outcome, is present in the published files and
    # must never enter a total. Type 19 is absent from the year ending March
    # 2026 file, so the fixture leaves it out of recent years too.
    types = [0] + [t for t in range(1, 19)]
    if financial_year_start < 2020:
        types.append(19)
    types += [20, 21]
    if financial_year_start >= 2019:
        types.append(22)
    return types


def generate_outcomes(year_start: int, rng: random.Random) -> list[list[object]]:
    financial_year = f"{year_start}/{(year_start + 1) % 100:02d}"
    rows: list[list[object]] = []
    for force in CANONICAL_FORCES:
        scale = FORCE_SCALE[force]
        published_name = "London, City of" if force == "City of London" else force
        for quarter in (1, 2, 3, 4):
            for code, description, group, subgroup, expired in OFFENCES:
                if expired and year_start >= 2019:
                    continue
                if group.startswith("Fraud offences") and force == "British Transport Police":
                    continue
                for outcome_type in outcome_types_for(year_start):
                    # West Yorkshire operates a restricted resolution set, so the
                    # fixture reproduces that pattern and the annotation has
                    # something to sit against.
                    if force == "West Yorkshire" and outcome_type in (2, 3, 6, 7):
                        continue
                    base = {
                        1: 260, 2: 22, 3: 34, 4: 18, 5: 6, 6: 12, 7: 9, 8: 74,
                        9: 30, 10: 26, 11: 2, 12: 3, 13: 2, 14: 120, 15: 210,
                        16: 190, 17: 4, 18: 640, 19: 5, 20: 14, 21: 8, 22: 40,
                        0: 300,
                    }[outcome_type]
                    if outcome_type == 22 and year_start < 2021:
                        # Voluntary recording: most forces record nothing.
                        base = base if rng.random() < 0.35 else 0
                    if group.startswith("Fraud offences"):
                        base = int(base * 0.3)
                    closed = int(base * scale * rng.uniform(0.7, 1.3))
                    recorded = int(closed * rng.uniform(0.6, 0.95))

                    if outcome_type == 0:
                        # Type 0 has no closed count: an offence with no outcome
                        # yet cannot belong to a closed investigation. The
                        # published files write N/A here.
                        closed_cell: object = "N/A"
                        # A force that reclassifies more offences in a quarter
                        # than it records produces a small negative, as
                        # Humberside does in the year ending March 2026.
                        if force == "Humberside" and code == "049":
                            recorded = -quarter
                        recorded_cell: object = recorded
                    else:
                        closed_cell = closed
                        recorded_cell = recorded
                        if closed == 0 and recorded == 0:
                            continue

                    if expired:
                        # An expired code cannot take new recordings. The
                        # published files write this exact string.
                        recorded_cell = "N/A - Offence code expired"

                    # Greater Manchester did not supply data for part of
                    # 2019/20 after an IT change. The published files mark it
                    # "N/A - data not provided", which means missing rather
                    # than zero, and the fixture reproduces it so the handling
                    # is exercised in the tests.
                    if force == "Greater Manchester" and year_start == 2019 and quarter >= 2:
                        recorded_cell = "N/A - data not provided"
                        closed_cell = "N/A - data not provided"

                    rows.append(
                        [
                            financial_year,
                            f"Q{quarter}",
                            published_name,
                            code,
                            description,
                            group,
                            subgroup_spelling(subgroup, year_start),
                            # The published flag is a lower case x, not "Yes".
                            "x" if expired else None,
                            outcome_type,
                            OUTCOME_LABELS[outcome_type],
                            OUTCOME_GROUPS.get(outcome_type, "Other"),
                            recorded_cell,
                            closed_cell,
                        ]
                    )
    return rows


def generate_crime(year_start: int, rng: random.Random) -> list[list[object]]:
    financial_year = f"{year_start}/{(year_start + 1) % 100:02d}"
    rows: list[list[object]] = []
    for force in CANONICAL_FORCES:
        # The edition of 23 July 2026 carried no recorded crime figure for
        # British Transport Police after 2014/15. The republication of
        # 22 October 2026 restored it, but the fixture keeps the gap so the
        # site's handling of a force with no denominator is still exercised by
        # the tests rather than only if a real gap returns.
        if force == "British Transport Police" and year_start >= 2015:
            continue
        scale = FORCE_SCALE[force]
        for quarter in (1, 2, 3, 4):
            for _, _, group, subgroup, _ in OFFENCES:
                rows.append(
                    [
                        financial_year,
                        f"Q{quarter}",
                        force,
                        group,
                        subgroup_spelling(subgroup, year_start),
                        int(9000 * scale * rng.uniform(0.8, 1.2)),
                    ]
                )
    return rows


def write_csv(path: Path, headers: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def write_csv_zip(
    path: Path, members: list[tuple[str, list[str], list[list[object]]]]
) -> None:
    """Several CSVs inside an archive, the shape the real file is published in.

    The Criminal Justice Statistics data behind the interactive tools is a zip
    of CSVs, and the published archive holds three of them where one is
    wanted. A fixture written as a bare CSV, or as an archive of one member,
    would leave both the archive reading and the choice between members
    untested, and the fixture build is the only thing that exercises the
    reader before a quarterly refresh does.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for member, headers, rows in members:
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(headers)
            writer.writerows(rows)
            archive.writestr(member, buffer.getvalue())


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Ministry of Justice fixtures
# ---------------------------------------------------------------------------
#
# The Ministry's files are not reachable from the build container, so these
# stand in for them in every run of the Checks workflow. They have the shape
# the readers in etl/moj.py expect: the same column headings, the same
# dimensions, the same suppression marker, the same offence group and offence
# wording. The numbers are invented, and invented in a way nobody could mistake
# for the real ones: every count is a multiple of seven and in the hundreds,
# where the published figures run to tens of thousands and nothing about them
# is regular.

# Spelled as the refresh of 13 December 2026 found them in
# outcomes-by-offence-csvs.zip. The archive holds three tables and this is the
# one the panels read: one row per combination, a column for each count, and
# the tool's own filter and average columns beside them. The two tables the
# reader passes over are written into the fixture as well, because choosing
# between them is the part most likely to be wrong.
MOJ_COURT_HEADERS = [
    "Year ending June",
    "Month",
    "Defendant Type",
    "Police Force Area",
    "Offence Group",
    "HO Offence Code",
    "Sex",
    "Age Range",
    "Ethnicity",
    "Detailed Ethnicity",
    "Proceeded against",
    "Convicted",
    "Sentenced",
    "Immediate custody",
    "custody_rate_filter",
    "acsl_months",
]

MOJ_SENTENCE_OUTCOME_HEADERS = [
    "Year ending June",
    "Police Force Area",
    "Offence Group",
    "Sex",
    "Sentence Outcome",
    "Detailed Sentence Outcome",
    "Custodial Sentence Length",
    "Sentenced",
]

MOJ_COMPENSATION_HEADERS = [
    "Year ending June",
    "Police Force Area",
    "Offence Group",
    "Compensation Amount",
    "Ordered to pay compensation",
]

MOJ_RECEPTIONS_HEADERS = ["Offence group", "Sex", "Remand type"]
MOJ_SENTENCED_HEADERS = ["Offence group", "Sex"]
# The prison population data tool, as the refresh of 13 December 2026 found
# it: the long sheet behind the tool's pivot, with a column naming the view
# each row belongs to and one breakdown column whose meaning follows from it.
MOJ_POPULATION_HEADERS = [
    "view",
    "Establishment",
    "Sex",
    "Age / Custody / Offence / Ethnicity breakdown",
    "Date",
    "Population",
]

# Spelled as the published files spell them, because the readers match the
# theft definitions on these strings.
MOJ_OFFENCE_GROUPS = [
    ("04: Theft offences", ["46 Theft from Shops", "49 Other theft offences"]),
    ("01: Violence against the person", ["05 Assault"]),
    ("08: Drug offences", ["92 Possession of drugs"]),
]

#: The measure columns, in the order the fixture writes them. Each is a
#: heading in MOJ_COURT_HEADERS above and a scale below.
MOJ_MEASURES = [
    "Proceeded against",
    "Convicted",
    "Sentenced",
    "Immediate custody",
]

MOJ_SENTENCE_BANDS = [
    "01: Up to and including 1 month",
    "05: Over 6 months up to and including 9 months",
    "09: Over 18 months up to and including 2 years",
]

MOJ_SEXES = ["Female", "Male"]
MOJ_ESTABLISHMENTS = ["HMP Fixture North", "HMP Fixture South"]

# The dimensions the outcomes archive publishes that no panel reads. Two
# values each, so that the reader's summing out is exercised by the fixture
# build rather than only by the unit tests. Spelled as the published file
# spells them, numbered prefix and all.
MOJ_COURT_AGE_RANGES = ["03: 15 to 17", "05: 21 to 24"]
MOJ_COURT_MONTHS = ["03: September", "09: March"]
MOJ_COURT_FORCES = ["Avon and Somerset", "Lincolnshire"]
MOJ_COURT_DEFENDANTS = ["01: Person", "02: Companies, public bodies, etc."]
MOJ_COURT_ETHNICITIES = [("04: White", "13: White British")]

#: How many rows of the fixture carry each count, which is why the scales
#: below are an eighth of what one row would otherwise hold. Change either and
#: the fixture funnel changes size.
MOJ_COURT_COMBINATIONS = (
    len(MOJ_COURT_MONTHS) * len(MOJ_COURT_FORCES) * len(MOJ_COURT_DEFENDANTS)
    * len(MOJ_COURT_ETHNICITIES)
)


# Every invented count ends in 77. A column of figures all ending in the same
# two digits is unmistakable at a glance, which is the point: these must never
# be read as published figures. The magnitudes, unlike the digits, are chosen
# to be the right shape, because a step chart whose first bar is a thousand
# times the last tells you nothing about whether the chart works.
# The ranges do not overlap between court measures, so the invented funnel
# always descends. Overlapping ranges let convicted land above proceeded
# against, which draws a chart that rises and so hides a real fault.
MOJ_COUNT_SCALES = {
    # An eighth of what a single row held before, because the court fixture
    # now publishes each count across MOJ_COURT_COMBINATIONS rows of month,
    # force, defendant type and ethnicity. The totals the panels draw are
    # therefore about what they were.
    "Proceeded against": (13, 16),
    "Convicted": (10, 12),
    "Sentenced": (7, 9),
    "Immediate custody": (1, 2),
    "remand": (15, 20),
    "sentenced admissions": (35, 45),
    "population": (16, 22),
}


# Growth per period, by scale. Flat fixtures hid a whole class of fault: a
# panel about movement drew nothing to look at, and the wording that describes
# a rise or a fall was never put the other way round. These trends are not the
# real ones and are not meant to be. They exist so that every period carries a
# direction and the panels have something to attenuate.
MOJ_TREND_PER_PERIOD = {
    "Proceeded against": 0.06,
    "Convicted": 0.05,
    "Sentenced": 0.05,
    "Immediate custody": 0.07,
    "remand": 0.03,
    "sentenced admissions": 0.02,
    "population": 0.004,
}


def moj_count(rng: random.Random, scale: str, period_index: int = 0) -> int:
    """An invented count of roughly the right size, ending in 77.

    Every value ends in the same two digits. A column of figures all ending 77
    is unmistakable at a glance, which is the point: these must never be read
    as published figures.
    """
    low, high = MOJ_COUNT_SCALES[scale]
    base = rng.randint(low, high) * 100
    grown = base * (1 + MOJ_TREND_PER_PERIOD[scale] * period_index)
    return max(1, round(grown / 100)) * 100 + 77


def generate_moj_court(rng: random.Random, years: list[int]) -> list[list[object]]:
    """Prosecutions, convictions and sentences, as a column for each count."""
    rows: list[list[object]] = []
    offences = [
        (group, offence) for group, offences in MOJ_OFFENCE_GROUPS for offence in offences
    ]
    for year_index, year in enumerate(years):
        for group, offence in offences:
            for sex in MOJ_SEXES:
                for age in MOJ_COURT_AGE_RANGES:
                    for month in MOJ_COURT_MONTHS:
                        for force in MOJ_COURT_FORCES:
                            for defendant in MOJ_COURT_DEFENDANTS:
                                for ethnicity, detailed in MOJ_COURT_ETHNICITIES:
                                    rows.append(
                                        [
                                            f"Year ending June {year}",
                                            month,
                                            defendant,
                                            force,
                                            group,
                                            offence,
                                            sex,
                                            age,
                                            ethnicity,
                                            detailed,
                                        ]
                                        + [
                                            moj_count(rng, measure, year_index)
                                            for measure in MOJ_MEASURES
                                        ]
                                        # The tool's own filter flag and its
                                        # average sentence length. Both are
                                        # named in etl/moj_sources.py as
                                        # columns the reader skips, and the
                                        # fixture carries them so that the
                                        # skipping is exercised.
                                        + ["1", "4.2"]
                                    )
    return rows


def generate_moj_sentence_outcomes(
    rng: random.Random, years: list[int]
) -> list[list[object]]:
    """The archive's second table, which this reader does not read.

    It is in the fixture because the choice between the three tables is the
    part most likely to be wrong, and because this is the table that carries
    the custodial sentence length. Nothing on the site is built from it today:
    the length bands the panels would need are here, and what its sentence
    outcomes mean has not been established against the published file.
    """
    rows: list[list[object]] = []
    for year in years[-2:]:
        for group, _ in MOJ_OFFENCE_GROUPS:
            for outcome, detailed in (
                ("Immediate custody", "Standard Determinate Sentence"),
                ("Suspended sentence", "Suspended sentence"),
            ):
                for band in MOJ_SENTENCE_BANDS:
                    rows.append(
                        [
                            f"Year ending June {year}",
                            MOJ_COURT_FORCES[0],
                            group,
                            MOJ_SEXES[0],
                            outcome,
                            detailed,
                            band,
                            moj_count(rng, "Sentenced"),
                        ]
                    )
    return rows


def generate_moj_compensation(
    rng: random.Random, years: list[int]
) -> list[list[object]]:
    """The archive's third table, which this reader does not read either."""
    return [
        [
            f"Year ending June {year}",
            MOJ_COURT_FORCES[0],
            group,
            "03: Over £100 and up to and including £200",
            moj_count(rng, "Sentenced"),
        ]
        for year in years[-2:]
        for group, _ in MOJ_OFFENCE_GROUPS
    ]


def generate_moj_remand(
    rng: random.Random, periods: list[str]
) -> list[list[object]]:
    """A matrix: dimensions down the left, periods across the top."""
    rows: list[list[object]] = [MOJ_RECEPTIONS_HEADERS + periods]
    for group, _ in MOJ_OFFENCE_GROUPS:
        for sex in MOJ_SEXES:
            for remand_type in ("Untried", "Convicted unsentenced"):
                rows.append(
                    [group, sex, remand_type]
                    + [
                        moj_count(rng, "remand", index)
                        for index, _ in enumerate(periods)
                    ]
                )
    return rows


def generate_moj_sentenced(
    rng: random.Random, periods: list[str]
) -> list[list[object]]:
    rows: list[list[object]] = [MOJ_SENTENCED_HEADERS + periods]
    for group, _ in MOJ_OFFENCE_GROUPS:
        for sex in MOJ_SEXES:
            rows.append(
                [group, sex]
                + [
                    moj_count(rng, "sentenced admissions", index)
                    for index, _ in enumerate(periods)
                ]
            )
    return rows


def generate_moj_population(
    rng: random.Random, snapshots: list[str]
) -> list[list[object]]:
    """Prisoners held, in the shape the data tool publishes them.

    One long sheet behind the tool's pivot, holding every view the pivot
    offers one after another: a column names the view each row belongs to, and
    a single breakdown column holds whatever that view breaks down by. Only
    the rows of the offence group view are read, because the views are the
    same prisoners counted several ways.

    The two views here are not reconciled with each other. What the fixture
    exercises is the choosing of one, and a fixture that made the two agree
    would say something about the published file that has not been checked.

    One cell in each female row of the view that is read is withheld, as the
    published tool withholds any value of two or fewer. The reader must leave
    it out of the total rather than read it as zero.
    """
    rows: list[list[object]] = [MOJ_POPULATION_HEADERS]
    views = (
        ("a Establishment*Sex*Age band", MOJ_COURT_AGE_RANGES),
        ("c Establishment*Sex*Offence group", [group for group, _ in MOJ_OFFENCE_GROUPS]),
    )
    for view, breakdown in views:
        for establishment in MOJ_ESTABLISHMENTS:
            for sex in MOJ_SEXES:
                for index, snapshot in enumerate(snapshots):
                    for position, value in enumerate(breakdown):
                        suppressed = (
                            sex == "Female"
                            and view.endswith("Offence group")
                            and (index + position) % 5 == 2
                        )
                        rows.append(
                            [
                                view,
                                establishment,
                                sex,
                                value,
                                snapshot,
                                "[c]" if suppressed else moj_count(rng, "population", index),
                            ]
                        )
    return rows


def _moj_fixture_entry(
    path: Path, kind: str, title: str, period_kind: str, tables: list[str], now: str
) -> dict:
    """A manifest entry for one synthetic Ministry of Justice file.

    The real files are a CSV and three ODS workbooks of many sheets. A fixture
    is one CSV per table, which is why each entry names at most one table: the
    reader takes the whole file when a entry names none, and that is the CSV
    case either way.
    """
    return {
        "kind": kind,
        "filename": path.name,
        "title": title,
        "section": "Synthetic fixture, not published data",
        "financial_year": None,
        "financial_years": [],
        "period_kind": period_kind,
        "tables": tables,
        "landing_page": None,
        "url": None,
        "retrieved_at": now,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_of(path),
        "reused_local_copy": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs=2, type=int, default=[2014, 2025])
    parser.add_argument("--seed", type=int, default=20260826)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    first, last = args.years
    entries: list[dict] = []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for year_start in range(first, last + 1):
        label = f"{year_start}-{(year_start + 1) % 100:02d}"

        outcomes_path = PATHS.raw / f"fixture-outcomes-open-data-{label}.csv"
        write_csv(outcomes_path, OUTCOMES_HEADERS, generate_outcomes(year_start, rng))
        entries.append(
            {
                "kind": "outcomes_open_data",
                "filename": outcomes_path.name,
                "title": f"FIXTURE outcomes open data {year_start}/{(year_start + 1) % 100:02d}",
                "section": "Synthetic fixture, not published data",
                "financial_year": f"{year_start}/{(year_start + 1) % 100:02d}",
                "url": None,
                "retrieved_at": now,
                "size_bytes": outcomes_path.stat().st_size,
                "sha256": sha256_of(outcomes_path),
                "reused_local_copy": False,
            }
        )

        crime_path = PATHS.raw / f"fixture-pfa-crime-{label}.csv"
        write_csv(crime_path, CRIME_HEADERS, generate_crime(year_start, rng))
        entries.append(
            {
                "kind": "police_force_area_crime",
                "filename": crime_path.name,
                "title": f"FIXTURE police force area crime {year_start}/{(year_start + 1) % 100:02d}",
                "section": "Synthetic fixture, not published data",
                "financial_year": f"{year_start}/{(year_start + 1) % 100:02d}",
                "url": None,
                "retrieved_at": now,
                "size_bytes": crime_path.stat().st_size,
                "sha256": sha256_of(crime_path),
                "reused_local_copy": False,
            }
        )

    # The Ministry of Justice fixtures. Their periods are chosen so the panels
    # have the years they name: the court series needs the year ending June
    # four years before the latest, the receptions series needs a decade of
    # calendar years and the latest quarter against the same quarter a year
    # earlier, and the population series needs two June snapshots and the most
    # recent one.
    latest_court_year = last + 1
    court_years = list(range(latest_court_year - 11, latest_court_year + 1))
    court_path = PATHS.raw / "fixture-moj-cjsq-outcomes-by-offence.zip"
    write_csv_zip(
        court_path,
        [
            # Named as the published archive names its members, because which
            # member is read is matched on the name.
            (
                "pros_conv_sent_obo_new.csv",
                MOJ_COURT_HEADERS,
                generate_moj_court(rng, court_years),
            ),
            (
                "sentence_outcomes_obo_new.csv",
                MOJ_SENTENCE_OUTCOME_HEADERS,
                generate_moj_sentence_outcomes(rng, court_years),
            ),
            (
                "compensation_obo_new.csv",
                MOJ_COMPENSATION_HEADERS,
                generate_moj_compensation(rng, court_years),
            ),
        ],
    )
    entries.append(
        _moj_fixture_entry(
            court_path,
            "moj_cjsq_outcomes_by_offence",
            "FIXTURE Criminal Justice Statistics, outcomes by offence",
            "year_ending_june",
            ["pros_conv_sent"],
            now,
        )
    )

    annual_periods = [str(year) for year in range(last - 10, last + 1)]
    for table, generator in (
        ("2_A_8", generate_moj_remand),
        ("2_A_12", generate_moj_sentenced),
    ):
        path = PATHS.raw / f"fixture-moj-omsq-{table}-annual.csv"
        rows = generator(rng, annual_periods)
        write_csv(path, rows[0], rows[1:])
        entries.append(
            _moj_fixture_entry(
                path,
                "moj_omsq_receptions_annual",
                f"FIXTURE prison receptions, table {table}",
                "calendar_year",
                [table.replace("_", ".")],
                now,
            )
        )

    quarter_periods = [
        f"Apr to Jun {last}",
        f"Jul to Sep {last}",
        f"Oct to Dec {last}",
        f"Jan to Mar {last + 1}",
        f"Apr to Jun {last + 1}",
    ]
    for table, generator in (
        ("2_Q_7", generate_moj_remand),
        ("2_Q_9", generate_moj_sentenced),
    ):
        path = PATHS.raw / f"fixture-moj-omsq-{table}-quarterly.csv"
        rows = generator(rng, quarter_periods)
        write_csv(path, rows[0], rows[1:])
        entries.append(
            _moj_fixture_entry(
                path,
                "moj_omsq_receptions_quarterly",
                f"FIXTURE prison receptions by quarter, table {table}",
                "calendar_quarter",
                [table.replace("_", ".")],
                now,
            )
        )

    snapshots = [f"30 June {year}" for year in range(last - 10, last + 2)]
    snapshots.append(f"30 September {last + 1}")
    population_path = PATHS.raw / "fixture-moj-omsq-prison-population.csv"
    population_rows = generate_moj_population(rng, snapshots)
    write_csv(population_path, population_rows[0], population_rows[1:])
    entries.append(
        _moj_fixture_entry(
            population_path,
            "moj_omsq_prison_population",
            "FIXTURE prison population data tool",
            "snapshot_date",
            [],
            now,
        )
    )

    manifest = {
        "provenance": "fixture",
        "landing_page": None,
        "licence": "Not applicable, these numbers are invented",
        "attribution": (
            "SYNTHETIC FIXTURE DATA. These figures are generated by "
            "etl/make_fixtures.py to exercise the pipeline. They are not "
            "police recorded crime statistics and must not be published or "
            "cited."
        ),
        "generated_at": now,
        "earliest_financial_year_requested": first,
        "files": sorted(entries, key=lambda entry: entry["filename"]),
    }
    write_json(PATHS.manifest, manifest)

    print(f"Wrote {len(entries)} fixture files to {PATHS.raw}")
    print(f"Manifest written to {PATHS.manifest}")
    print("Provenance: fixture. A build carrying it must not be published.")
    print("Next: python etl/transform.py --data-root fixture")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
