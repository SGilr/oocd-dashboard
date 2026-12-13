"""Tests for the Ministry of Justice readers.

gov.uk is unreachable from the build container, so no real Ministry file is
ever read here. These tests prove the parts that decide what a published cell
means: how a period heading is read, which offence sets a row belongs to, what
happens to a suppressed cell, and whether an unfamiliar column stops the build
instead of being skipped. The reconciliation targets in
etl/reconciliation_moj.yml are the other half, and they run against the real
files in the refresh.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import moj  # noqa: E402
from moj import (  # noqa: E402
    MojFormatError,
    Record,
    Suppression,
    _sum,
    build_court_outcomes,
    classify_headers,
    drop_published_totals,
    offence_sets,
    parse_period,
    read_count,
    read_sheet,
    sheets_wanted,
)
from moj_sources import (  # noqa: E402
    KIND_CJSQ_OUTCOMES_BY_OFFENCE,
    KIND_OMSQ_PRISON_POPULATION,
    KIND_OMSQ_RECEPTIONS_ANNUAL,
    KIND_OMSQ_RECEPTIONS_QUARTERLY,
    MATCHED,
    MOJ_SOURCES,
    discover,
    explain,
    matches_table,
    table_key,
)


def _source(kind):
    for source in MOJ_SOURCES:
        if source.kind == kind:
            return source
    raise AssertionError(f"{kind} is not in MOJ_SOURCES")


class TestPeriods:
    @pytest.mark.parametrize(
        "label,kind,expected",
        [
            ("Year ending June 2022", "year_ending_june", ("2022", "year ending June 2022")),
            ("2021", "calendar_year", ("2021", "2021")),
            ("Apr to Jun 2026", "calendar_quarter", ("2026Q2", "Q2 2026")),
            ("April to June 2025", "calendar_quarter", ("2025Q2", "Q2 2025")),
            ("Q2 2026", "calendar_quarter", ("2026Q2", "Q2 2026")),
            ("2025 Q4", "calendar_quarter", ("2025Q4", "Q4 2025")),
            ("30 September 2026", "snapshot_date", ("2026-09", "September 2026")),
            ("30 June 2022", "snapshot_date", ("2022-06", "June 2022")),
        ],
    )
    def test_published_headings(self, label, kind, expected):
        assert parse_period(label, kind) == expected

    def test_a_heading_that_is_not_a_period_is_not_forced_into_one(self):
        assert parse_period("Offence group", "calendar_year") is None
        assert parse_period("", "calendar_year") is None

    def test_quarter_ids_sort_chronologically_as_strings(self):
        """Every chart orders periods by the id, not by position in the file."""
        labels = ["2025 Q4", "Q1 2026", "Apr to Jun 2026", "2025 Q3"]
        ids = [parse_period(label, "calendar_quarter")[0] for label in labels]
        assert sorted(ids) == ["2025Q3", "2025Q4", "2026Q1", "2026Q2"]

    def test_a_quarter_is_named_by_the_month_it_starts_in(self):
        assert parse_period("Jul to Sep 2026", "calendar_quarter") == ("2026Q3", "Q3 2026")


class TestSuppression:
    def test_a_suppressed_cell_is_not_zero(self):
        suppression = Suppression()
        assert read_count("[c]", "a cell", suppression) is None
        assert suppression.count == 1

    def test_an_empty_cell_is_recorded_too(self):
        suppression = Suppression()
        assert read_count("", "a cell", suppression) is None
        assert suppression.count == 1

    def test_a_published_count_is_read(self):
        suppression = Suppression()
        assert read_count("1,234", "a cell", suppression) == 1234
        assert suppression.count == 0

    def test_a_total_of_suppressed_cells_is_not_published_rather_than_zero(self):
        assert _sum([None, None]) is None

    def test_a_total_ignores_the_suppressed_part(self):
        assert _sum([10, None, 5]) == 15

    def test_a_published_zero_stays_zero(self):
        assert _sum([0]) == 0


class TestOffenceSets:
    def test_a_theft_row_is_theft_and_all(self):
        assert offence_sets("04: Theft offences", "49 Other theft offences") == (
            "all",
            "theft",
        )

    def test_a_shoplifting_row_is_also_a_theft_row(self):
        assert offence_sets("04: Theft offences", "46 Theft from Shops") == (
            "all",
            "theft",
            "shoplifting",
        )

    def test_another_group_is_only_all(self):
        assert offence_sets("02: Violence against the person", "8 Wounding") == ("all",)

    def test_shoplifting_outside_a_theft_group_stops_the_build(self):
        """A part cannot sit outside its whole without the panel lying."""
        with pytest.raises(MojFormatError, match="no longer nest"):
            offence_sets("05: Criminal damage", "46 Theft from Shops")


class TestHeaders:
    def test_a_column_this_reader_does_not_know_stops_the_build(self):
        with pytest.raises(MojFormatError, match="could not be placed"):
            classify_headers(
                ["Offence group", "Sex", "Disposal venue", "Count"],
                "calendar_year",
                "a sheet",
            )

    def test_the_error_names_every_unplaceable_heading(self):
        with pytest.raises(MojFormatError) as caught:
            classify_headers(
                ["Offence group", "Court tier", "Disposal venue"],
                "calendar_year",
                "a sheet",
            )
        assert "Court tier" in str(caught.value)
        assert "Disposal venue" in str(caught.value)

    def test_a_long_table_is_placed(self):
        dimensions, periods, count, measures = classify_headers(
            ["Year", "Offence group", "Measure", "Count"], "year_ending_june", "a sheet"
        )
        assert measures == {}
        assert dimensions[1] == "offence_group"
        assert dimensions[2] == "measure"
        assert count == 3

    def test_a_matrix_table_is_placed(self):
        dimensions, periods, count, measures = classify_headers(
            ["Offence group", "Sex", "2024", "2025"], "calendar_year", "a sheet"
        )
        assert measures == {}
        assert count is None
        assert [periods[2], periods[3]] == [("2024", "2024"), ("2025", "2025")]

    def test_an_empty_sheet_stops_the_build(self):
        with pytest.raises(MojFormatError, match="no column headings"):
            classify_headers(["", ""], "calendar_year", "a sheet")


class TestSheetShapes:
    def test_a_long_sheet_reads_one_record_per_row(self):
        suppression = Suppression()
        records = read_sheet(
            [
                ["Offence group", "Sex", "Year", "Count"],
                ["04: Theft offences", "Female", "Year ending June 2026", "120"],
            ],
            "year_ending_june",
            "a sheet",
            suppression,
        )
        assert len(records) == 1
        assert records[0].value == 120
        assert records[0].period == "2026"
        assert records[0].dimensions["sex"] == "Female"

    def test_a_matrix_sheet_reads_one_record_per_cell(self):
        suppression = Suppression()
        records = read_sheet(
            [
                ["Offence group", "Sex", "2024", "2025"],
                ["04: Theft offences", "Female", "10", "[c]"],
            ],
            "calendar_year",
            "a sheet",
            suppression,
        )
        assert [record.period for record in records] == ["2024", "2025"]
        assert [record.value for record in records] == [10, None]
        assert suppression.count == 1

    def test_a_sheet_with_no_heading_this_reader_knows_stops_the_build(self):
        with pytest.raises(MojFormatError, match="no row carries a column heading"):
            read_sheet([["a", "b"], ["1", "2"]], "calendar_year", "a sheet", Suppression())


def record(value=1, **dimensions):
    return Record(period="2026", period_label="2026", dimensions=dimensions, value=value)


class TestPublishedTotals:
    def test_a_published_total_is_dropped_when_its_parts_are_present(self):
        records = [
            record(sex="Female"),
            record(sex="Male"),
            record(sex="All"),
        ]
        kept = drop_published_totals(records, "sex")
        assert sorted(item.dimensions["sex"] for item in kept) == ["Female", "Male"]

    def test_totals_are_the_data_when_there_are_no_parts(self):
        records = [record(sex="All"), record(sex="All")]
        assert drop_published_totals(records, "sex") == records

    def test_a_missing_dimension_counts_as_a_total(self):
        records = [record(sex="Female"), record()]
        kept = drop_published_totals(records, "sex")
        assert len(kept) == 1


class TestCourtOutcomes:
    def test_the_sentence_band_rule_only_touches_immediate_custody(self):
        """The mistake this guards against drew a chart that still looked fine.

        Rows for measures other than immediate custody carry no sentence band.
        Applying the band rule to all of them read the blank band as a
        published total across bands, dropped every one of those rows, and
        left a chart with one measure in it rather than five.
        """
        records = [
            record(
                value=100,
                offence_group="04: Theft offences",
                offence="49 Other theft offences",
                sex="All",
                measure="Proceeded against",
                sentence_band="",
            ),
            record(
                value=40,
                offence_group="04: Theft offences",
                offence="49 Other theft offences",
                sex="All",
                measure="Convicted",
                sentence_band="",
            ),
            record(
                value=10,
                offence_group="04: Theft offences",
                offence="49 Other theft offences",
                sex="All",
                measure="Immediate custody",
                sentence_band="01: Up to and including 1 month",
            ),
        ]
        rows = build_court_outcomes(records, {})
        measures = {
            row["measure"]
            for row in rows
            if row["offence_set"] == "theft" and row["sex"] == "All"
        }
        assert "proceeded_against" in measures
        assert "convicted" in measures
        assert "immediate_custody" in measures

    def test_short_sentences_are_counted_inside_immediate_custody(self):
        records = [
            record(
                value=7,
                offence_group="04: Theft offences",
                offence="49 Other theft offences",
                sex="All",
                measure="Immediate custody",
                sentence_band=band,
            )
            for band in ("01: Up to and including 1 month", "12: Over 10 years")
        ]
        rows = build_court_outcomes(records, {})
        found = {
            row["measure"]: row["value"]
            for row in rows
            if row["offence_set"] == "theft" and row["sex"] == "All"
        }
        assert found["immediate_custody"] == 14
        assert found["custody_12_months_or_less"] == 7


class TestTableNames:
    def test_separators_do_not_decide_a_match(self):
        """Editions write the same table as 2.A.8 and as Table 2_A_8."""
        assert matches_table("Table 2_A_8", "2.A.8")
        assert matches_table("2.A.8", "2.A.8")
        assert table_key("2.A.8") == table_key("2_a_8")

    def test_a_different_table_does_not_match(self):
        assert not matches_table("Table 2_A_9", "2.A.8")

    def test_a_missing_table_stops_the_build_and_lists_what_was_there(self):
        def read_sheets(_path):
            yield "Contents", [["a"]]
            yield "Table 2_A_8", [["b"]]

        with pytest.raises(MojFormatError) as caught:
            # Consumed, because the sheets are handed on as they are reached
            # and the check for a missing one comes after the last of them.
            list(sheets_wanted(read_sheets, Path("omsq.ods"), ("2.A.8", "2.A.12")))
        assert "2.A.12" in str(caught.value)
        assert "Contents" in str(caught.value)

    def test_a_file_with_no_table_list_is_read_whole(self):
        def read_sheets(_path):
            yield "anything", [["a"]]

        assert len(list(sheets_wanted(read_sheets, Path("cjsq.csv"), ()))) == 1


class TestDiscovery:
    """The landing page gives one file per publication, or the run stops."""

    def test_every_title_pattern_has_to_match(self):
        source = MOJ_SOURCES[0]
        html = '<a href="/one.csv" class="govuk-link">Some other table</a>'
        assert discover(html, source) == []

    def test_the_matching_file_is_found(self):
        source = _source(KIND_OMSQ_RECEPTIONS_ANNUAL)
        html = '<a href="/receptions-2025.ods">Prison receptions 2025</a>'
        found = discover(html, source)
        assert len(found) == 1
        assert found[0].url.endswith("/receptions-2025.ods")

    def test_an_excluded_token_rules_a_file_out(self):
        """The page lists releases and recalls beside the receptions file."""
        source = _source(KIND_OMSQ_RECEPTIONS_ANNUAL)
        html = '<a href="/releases-2025.ods">Prison releases 2025, receptions</a>'
        assert discover(html, source) == []

    def test_another_extension_is_not_taken(self):
        source = _source(KIND_OMSQ_RECEPTIONS_ANNUAL)
        html = '<a href="/receptions-2025.pdf">Prison receptions 2025</a>'
        assert discover(html, source) == []

    def test_the_cjsq_csv_is_taken_and_the_tool_beside_it_is_not(self):
        """The page carries the tool, the data behind it, and both archives."""
        source = _source(KIND_CJSQ_OUTCOMES_BY_OFFENCE)
        html = (
            '<a href="/a.xlsx">Outcomes by Offence data tool: June 2026</a>'
            '<a href="/b.csv">Data behind interactive tools: Outcomes by '
            'Offence June 2026 (csv)</a>'
            '<a href="/c.csv">Data behind interactive tools: Outcomes by '
            'offence 2010-2016</a>'
            '<a href="/d.xlsx">Outcomes by Offence data tool: 2010 to 2016</a>'
        )
        found = discover(html, source)
        assert [asset.filename for asset in found] == ["b.csv"]

    def test_the_report_gives_a_reason_for_every_file_passed_over(self):
        """A listing of titles says nothing matched, not which test failed."""
        source = _source(KIND_CJSQ_OUTCOMES_BY_OFFENCE)
        html = (
            '<a href="/a.xlsx">Outcomes by Offence data tool: June 2026</a>'
            '<a href="/b.csv">Data behind interactive tools: Outcomes by '
            'Offence June 2026 (csv)</a>'
            '<a href="/c.csv">Data behind interactive tools: Outcomes by '
            'offence 2010-2016</a>'
            '<a href="/e.csv">Remands data tool: June 2026</a>'
        )
        verdicts = {c.filename: c.verdict for c in explain(html, source)}
        assert verdicts["b.csv"] == MATCHED
        assert ".xlsx is not a format this source takes" in verdicts["a.xlsx"]
        assert '"2010"' in verdicts["c.csv"]
        assert "no match for" in verdicts["e.csv"]

    def test_the_report_covers_a_page_where_nothing_matched(self):
        source = _source(KIND_OMSQ_RECEPTIONS_ANNUAL)
        html = '<a href="/one.ods">Prison releases 2025</a>'
        candidates = explain(html, source)
        assert len(candidates) == 1
        assert candidates[0].verdict != MATCHED
        assert discover(html, source) == []


# The files each publication page carried on 13 December 2026, as the refresh
# run reported them. Most of these links have no text of their own, so the
# filename is all a matcher has to go on, and a descriptor written for prose
# matches nothing. Keeping the real names here means a change to a descriptor
# is checked against what is published rather than against an invented page.
CJSQ_PAGE = (
    "offence-group-classification-june-2026.ods",
    "overview-tables-June-2026.ods",
    "out-of-court-resolutions-data-tool-june-2026.xlsx",
    "outcomes-by-offence-data-tool-June-2026.xlsx",
    "magistrates-data-tool-June-2026.xlsx",
    "crown-court-data-tool-June-2026.xlsx",
    "remands-data-tool-June-2026.xlsx",
    "all-offence-data-tool-June-2026.xlsx",
    "out-of-court-resolutions.zip",
    "outcomes-by-offence-csvs.zip",
    "magistrates_court_csvs.zip",
    "crown_court_csvs.zip",
    "remands_csvs.zip",
    "all_offence_june_2026.zip",
    "Outcomes-by-Offence-data-tool-2010-2016.xlsx",
    "Magistrates-court-tool-2010-2016.xlsx",
    "Crown-court-tool-2010-2016.xlsx",
    "Remands-data-tool-2012-2016.xlsx",
    "All-offences-tool-2010-2016.xlsx",
    "Outcomes_by_Offence_2010_2016.zip",
    "Magistrates_court_2010_2016.zip",
    "Crown_Court_2010_2016.zip",
    "Remands_2012_2016.zip",
    "all_offence_2010_2016.zip",
)

OMSQ_OCT_TO_DEC_2025_PAGE = (
    "prison-population-31-Mar-2026.ods",
    "Prison_Population_data_tool_2026-03-31.xlsx",
    "prison-receptions-Oct-to-Dec-2025.ods",
    "prison-releases-Oct-to-Dec-2025.ods",
    "prison-adjudications-Oct-to-Dec-2025.ods",
    "prison-recalls-Oct-to-Dec-2025.ods",
    "probation-Oct-to-Dec-2025.ods",
    "prison-receptions-2025.ods",
    "prison-releases-2025.ods",
    "prison-adjudications-2025.ods",
    "prison-recalls-2025.ods",
    "probation-2025.ods",
    "CSV.zip",
)

OMSQ_APR_TO_JUN_2026_PAGE = (
    "prison-population-30-Sept-2026.ods",
    "Prison_Population_data_tool_2026-09-30.xlsx",
    "prison-receptions-Apr-to-June-2026.ods",
    "prison-releases-Apr-to-June-2026.ods",
    "prison-adjudications-Apr-to-June-2026.ods",
    "licence-recalls-Apr-to-Jun-2026.ods",
    "probation-Apr-to-Jun-2026.ods",
    "CSV.zip",
)


def _page(filenames):
    """A page of attachment links carrying no text, as gov.uk serves them."""
    return "".join(
        f'<a href="https://assets.publishing.service.gov.uk/media/abc/{name}"></a>'
        for name in filenames
    )


class TestPublishedPages:
    """Each descriptor takes exactly one file from the page it names."""

    def test_the_cjsq_csv_archive_is_taken(self):
        found = discover(_page(CJSQ_PAGE), _source(KIND_CJSQ_OUTCOMES_BY_OFFENCE))
        assert [asset.filename for asset in found] == ["outcomes-by-offence-csvs.zip"]

    def test_the_annual_receptions_file_is_taken_not_the_quarter(self):
        """Both are called prison receptions and both carry 2025."""
        found = discover(
            _page(OMSQ_OCT_TO_DEC_2025_PAGE), _source(KIND_OMSQ_RECEPTIONS_ANNUAL)
        )
        assert [asset.filename for asset in found] == ["prison-receptions-2025.ods"]

    def test_the_quarterly_receptions_file_is_taken(self):
        found = discover(
            _page(OMSQ_APR_TO_JUN_2026_PAGE), _source(KIND_OMSQ_RECEPTIONS_QUARTERLY)
        )
        assert [asset.filename for asset in found] == [
            "prison-receptions-Apr-to-June-2026.ods"
        ]

    def test_the_population_data_tool_is_taken_not_the_published_tables(self):
        """The panels need the establishment by sex by offence group sheet."""
        found = discover(
            _page(OMSQ_APR_TO_JUN_2026_PAGE), _source(KIND_OMSQ_PRISON_POPULATION)
        )
        assert [asset.filename for asset in found] == [
            "Prison_Population_data_tool_2026-09-30.xlsx"
        ]

    def test_a_pattern_spelled_for_prose_would_match_no_filename(self):
        """Why this failed twice: the separator is a hyphen, not a space."""
        import re as _re

        prose = _re.compile(r"outcomes\s+by\s+offence", _re.IGNORECASE)
        assert prose.search("outcomes-by-offence-csvs.zip") is None
        found = discover(_page(CJSQ_PAGE), _source(KIND_CJSQ_OUTCOMES_BY_OFFENCE))
        assert len(found) == 1


class TestZipOfCsvs:
    """The Criminal Justice Statistics data arrives as a zip of CSVs."""

    @staticmethod
    def _archive(tmp_path, members):
        import zipfile

        path = tmp_path / "outcomes-by-offence-csvs.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name, text in members.items():
                archive.writestr(name, text)
        return path

    def test_a_member_reads_as_a_sheet_named_after_it(self, tmp_path):
        import transform

        path = self._archive(
            tmp_path, {"outcomes_by_offence.csv": "Offence,Count\n04: Theft offences,10\n"}
        )
        sheets = [(name, list(rows)) for name, rows in transform._sheets_of(path)]
        assert sheets == [
            ("outcomes_by_offence", [["Offence", "Count"], ["04: Theft offences", "10"]])
        ]

    def test_several_members_are_all_offered(self, tmp_path):
        """So the sheet is chosen where sheets are chosen, and fails there."""
        import transform

        path = self._archive(tmp_path, {"a.csv": "x\n1\n", "b.csv": "y\n2\n"})
        assert [name for name, _ in transform._sheets_of(path)] == ["a", "b"]

    def test_an_archive_with_no_csv_says_what_was_in_it(self, tmp_path):
        import transform

        path = self._archive(tmp_path, {"readme.txt": "nothing here"})
        with pytest.raises(ValueError, match="readme.txt"):
            list(transform._sheets_of(path))


class TestReadingEveryFile:
    """One unreadable workbook must not hide the state of the others.

    The published files are only ever seen by the quarterly refresh, which
    takes about nine minutes, so a reader that stops at the first failure
    reports one sheet name per run. These four files are read in one pass and
    the pass reports all of them.
    """

    SHEETS = {
        "a-receptions.xlsx": [
            (
                "Table 2.A.8",
                [
                    ["Offence group", "Sex", "Year", "Count"],
                    ["04: Theft offences", "Female", "2025", "120"],
                ],
            )
        ],
        "b-population.xlsx": [("PT", [["anything"]]), ("PT Data", [["anything"]])],
    }

    def _entries(self, tmp_path, *entries):
        for entry in entries:
            (tmp_path / entry["filename"]).write_bytes(b"")
        return list(entries)

    def _read_sheets(self, path):
        return self.SHEETS.get(path.name, [])

    def test_both_missing_sheets_are_named_in_one_error(self, tmp_path):
        entries = self._entries(
            tmp_path,
            {
                "filename": "a-receptions.xlsx",
                "kind": KIND_OMSQ_RECEPTIONS_ANNUAL,
                "period_kind": "calendar_year",
                "tables": ["2.A.99"],
            },
            {
                "filename": "b-population.xlsx",
                "kind": KIND_OMSQ_PRISON_POPULATION,
                "period_kind": "snapshot_date",
                "tables": ["No Such Sheet"],
            },
        )
        with pytest.raises(MojFormatError) as caught:
            moj.process(entries, tmp_path, self._read_sheets)
        message = str(caught.value)
        assert "2 of the 2 Ministry of Justice files" in message
        assert "a-receptions.xlsx: tables 2.A.99" in message
        assert "b-population.xlsx: tables No Such Sheet" in message
        assert "Its sheets are: PT, PT Data" in message

    def test_one_failure_reads_as_one_failure(self, tmp_path):
        entries = self._entries(
            tmp_path,
            {
                "filename": "b-population.xlsx",
                "kind": KIND_OMSQ_PRISON_POPULATION,
                "period_kind": "snapshot_date",
                "tables": ["No Such Sheet"],
            },
        )
        with pytest.raises(MojFormatError, match="A Ministry of Justice file"):
            moj.process(entries, tmp_path, self._read_sheets)

    def test_a_file_that_reads_does_not_appear_in_the_error(self, tmp_path):
        entries = self._entries(
            tmp_path,
            {
                "filename": "a-receptions.xlsx",
                "kind": KIND_OMSQ_RECEPTIONS_ANNUAL,
                "period_kind": "calendar_year",
                "tables": ["2.A.8"],
            },
            {
                "filename": "b-population.xlsx",
                "kind": KIND_OMSQ_PRISON_POPULATION,
                "period_kind": "snapshot_date",
                "tables": ["No Such Sheet"],
            },
        )
        with pytest.raises(MojFormatError) as caught:
            moj.process(entries, tmp_path, self._read_sheets)
        message = str(caught.value)
        assert "1 of the 2" in message or "A Ministry of Justice file" in message
        assert "a-receptions.xlsx" not in message

    def test_a_missing_file_is_collected_like_any_other_failure(self, tmp_path):
        entries = [
            {
                "filename": "never-downloaded.xlsx",
                "kind": KIND_OMSQ_RECEPTIONS_ANNUAL,
                "period_kind": "calendar_year",
                "tables": [],
            },
            {
                "filename": "b-population.xlsx",
                "kind": KIND_OMSQ_PRISON_POPULATION,
                "period_kind": "snapshot_date",
                "tables": ["No Such Sheet"],
            },
        ]
        (tmp_path / "b-population.xlsx").write_bytes(b"")
        with pytest.raises(MojFormatError) as caught:
            moj.process(entries, tmp_path, self._read_sheets)
        message = str(caught.value)
        assert "never-downloaded.xlsx is named in the manifest" in message
        assert "b-population.xlsx: tables No Such Sheet" in message

    def test_the_wanted_population_sheet_is_the_data_behind_the_pivot(self):
        """A pivot table cannot be read back from the file, its data can."""
        source = _source(KIND_OMSQ_PRISON_POPULATION)
        assert source.tables == ("PT Data",)
        assert matches_table("PT Data", "PT Data")
        assert not matches_table("PT", "PT Data")


class TestSummingOutAsItReads:
    """Cells that differ only in a dimension no series reads are added up.

    The prison population data tool is published for every establishment and
    every age band. Held one record per cell it is more than a build runner
    can carry, which is how a quarterly refresh came to lose its runner after
    53 minutes. The reader adds those cells together as it reads them, and
    these tests say that doing so moves no figure.
    """

    ESTABLISHMENTS = [f"HMP Example {index}" for index in range(8)]
    AGES = ["15-17", "18-20", "21-24", "25-29"]
    OFFENCES = ["05: Theft offences", "01: Violence against the person"]
    SEXES = ["Female", "Male"]
    PERIODS = ["30 June 2025", "30 June 2026"]

    def _matrix(self, suppress=()):
        """A population shaped sheet: dimensions down, periods across."""
        rows = [["Establishment", "Sex", "Age group", "Offence group", *self.PERIODS]]
        counter = 0
        for establishment in self.ESTABLISHMENTS:
            for sex in self.SEXES:
                for age in self.AGES:
                    for offence in self.OFFENCES:
                        counter += 1
                        cells = []
                        for index in range(len(self.PERIODS)):
                            cells.append("[c]" if counter in suppress else str(counter + index))
                        rows.append([establishment, sex, age, offence, *cells])
        return rows

    @staticmethod
    def _read(rows):
        return read_sheet(iter(rows), "snapshot_date", "a sheet", Suppression())

    def test_a_sheet_is_held_as_combinations_rather_than_cells(self):
        rows = self._matrix()
        cells = (len(rows) - 1) * len(self.PERIODS)
        records = self._read(rows)
        assert cells == 256
        # Sex and offence group are read by the series and stay apart; the
        # eight establishments and four age bands do not, and fold into one.
        assert len(records) == len(self.SEXES) * len(self.OFFENCES) * len(self.PERIODS)
        assert sum(record.cells for record in records) == cells

    def test_the_built_rows_are_the_same_either_way(self, monkeypatch):
        rows = self._matrix()
        records = self._read(rows)
        folded = moj.build_population(records, Suppression())
        monkeypatch.setattr(moj, "SUMMED_OUT_DIMENSIONS", frozenset())
        held_apart = self._read(rows)
        # The comparison is worth nothing unless the second read really does
        # hold every cell as its own record.
        assert len(held_apart) == sum(record.cells for record in records)
        assert moj.build_population(held_apart, Suppression()) == folded
        assert any(row["value"] for row in folded)

    def test_suppressed_cells_are_counted_the_same_either_way(self, monkeypatch):
        rows = self._matrix(suppress={1, 2, 3, 17})
        folded = moj.build_population(self._read(rows), Suppression())
        monkeypatch.setattr(moj, "SUMMED_OUT_DIMENSIONS", frozenset())
        unfolded = moj.build_population(self._read(rows), Suppression())
        assert folded == unfolded
        assert sum(row["suppressed_cells"] for row in folded) > 0

    def test_a_published_total_row_still_goes(self):
        """The whole reason these columns are read at all."""
        rows = self._matrix()
        parts = moj.build_population(self._read(rows), Suppression())
        with_total = self._matrix()
        for sex in self.SEXES:
            for offence in self.OFFENCES:
                with_total.append(
                    ["All establishments", sex, "All ages", offence, "99999", "99999"]
                )
        assert moj.build_population(self._read(with_total), Suppression()) == parts

    def test_a_long_sheet_folds_the_same_way(self, monkeypatch):
        """The Criminal Justice extract is long rather than a matrix."""
        rows = [["Year", "Sex", "Age group", "Offence", "Measure", "Count"]]
        for age in self.AGES:
            for sex in self.SEXES:
                rows.append([
                    "Year ending June 2026", sex, age, "Shoplifting", "Convicted", "10",
                ])
        records = self._read(rows)
        assert len(records) == len(self.SEXES)
        assert sum(record.cells for record in records) == len(self.AGES) * len(self.SEXES)
        folded = build_court_outcomes(records, {})
        monkeypatch.setattr(moj, "SUMMED_OUT_DIMENSIONS", frozenset())
        assert build_court_outcomes(self._read(rows), {}) == folded


class TestSayingWhatWasFound:
    """A failed read has to answer the next question, not just raise.

    A refresh is the only run that sees the published files and it takes about
    a quarter of an hour, so "'Court tier' could not be placed" alone costs a
    run to learn what that column holds.
    """

    PAGE = [
        ["Date", "Court tier", "Age / Custody breakdown", "Sex", "Population"],
        ["30 June 2026", "Offence", "05: Theft offences", "Male", "1234"],
        ["30 June 2026", "Offence", "01: Violence against the person", "Female", "234"],
        ["30 June 2026", "Age", "21-24", "Male", "999"],
    ]

    def test_the_values_under_an_unplaced_heading_are_shown(self):
        with pytest.raises(MojFormatError) as caught:
            read_sheet(iter(self.PAGE), "snapshot_date", "a sheet", Suppression())
        message = str(caught.value)
        assert "could not be placed" in message
        assert "What those columns hold" in message
        assert "'Offence', 'Age'" in message
        assert "'05: Theft offences'" in message

    def test_the_count_and_the_dimensions_it_knows_are_not_listed(self):
        """Population is the count and Sex is a dimension, so neither is asked about."""
        with pytest.raises(MojFormatError) as caught:
            read_sheet(iter(self.PAGE), "snapshot_date", "a sheet", Suppression())
        message = str(caught.value)
        assert "'Population'" not in message
        assert "'Sex'" not in message

    def test_only_a_few_values_are_shown(self):
        rows = [["Court tier", "Sex", "Count"]]
        rows += [[f"value {index}", "Male", "1"] for index in range(50)]
        with pytest.raises(MojFormatError) as caught:
            read_sheet(iter(rows), "calendar_year", "a sheet", Suppression())
        message = str(caught.value)
        assert message.count("'value ") == 6
        assert "'value 6'" not in message

    def test_a_column_that_is_empty_says_so(self):
        rows = [["Court tier", "Sex", "Count"], ["", "Male", "1"]]
        with pytest.raises(MojFormatError, match="every cell empty"):
            read_sheet(iter(rows), "calendar_year", "a sheet", Suppression())

    def test_a_failed_file_lists_its_sheets(self, tmp_path):
        """Which matters most for an archive, where only one member is wanted."""

        def read_sheets(_path):
            yield "sentence_outcomes_obo_new", [
                ["Court tier", "Sex", "Count"],
                ["x", "Male", "1"],
            ]
            yield "outcomes_obo_new", [["Sex", "Count"], ["Male", "1"]]

        (tmp_path / "outcomes-by-offence-csvs.zip").write_bytes(b"")
        entries = [
            {
                "filename": "outcomes-by-offence-csvs.zip",
                "kind": KIND_CJSQ_OUTCOMES_BY_OFFENCE,
                "period_kind": "year_ending_june",
                "tables": [],
            }
        ]
        with pytest.raises(MojFormatError) as caught:
            moj.process(entries, tmp_path, read_sheets)
        message = str(caught.value)
        assert "sentence_outcomes_obo_new" in message
        assert "outcomes-by-offence-csvs.zip holds:" in message
        assert "outcomes_obo_new" in message


class TestSpellingsFoundInDecember2026:
    """Headings the published files turned out to carry."""

    def test_remand_custody_type_is_the_remand_type(self):
        assert moj.DIMENSION_BY_HEADER[moj.key("Remand custody type")] == "remand_type"

    def test_population_is_the_count(self):
        assert moj.DIMENSION_BY_HEADER[moj.key("Population")] == "count"

    def test_the_outcomes_archive_spellings_are_placed(self):
        """Every heading the run of 13 December 2026 reported as unplaceable.

        Each is placed from what the run printed under it: "Year ending June
        2017" is a period, "03: 15 to 17" an age band, "Lincolnshire" a force.
        """
        placed = {
            "Year ending June": "period",
            "Month": "month",
            "Defendant Type": "defendant_type",
            "Age Range": "age_group",
            "Ethnicity": "ethnicity",
            "Detailed Ethnicity": "ethnicity_detailed",
            "Police Force Area": "force",
            "HO Offence Code": "offence",
        }
        for heading, dimension in placed.items():
            assert moj.DIMENSION_BY_HEADER[moj.key(heading)] == dimension

    def test_the_period_in_a_cell_is_read_as_well_as_in_a_heading(self):
        assert parse_period("Year ending June 2017", "year_ending_june") == (
            "2017",
            "year ending June 2017",
        )

    def test_the_population_tool_breakdown_column_is_placed(self):
        assert (
            moj.DIMENSION_BY_HEADER[
                moj.key("Age / Custody / Offence / Ethnicity breakdown")
            ]
            == moj.BREAKDOWN_COLUMN
        )


class TestMeasureColumns:
    """A column per measure, which is how the outcomes archive publishes.

    The archive heads one column "Proceeded against" and the next "Convicted"
    rather than carrying a measure column and one count. Read as a long sheet
    those headings are unknown columns, which is how the refresh of 13
    December 2026 failed.
    """

    WIDE = [
        [
            "Year ending June",
            "Police Force Area",
            "Offence Group",
            "HO Offence Code",
            "Sex",
            "Proceeded against",
            "Convicted",
            "Immediate custody",
        ],
        [
            "Year ending June 2026",
            "Lincolnshire",
            "04: Theft offences",
            "04611 - Theft from shops",
            "Male",
            "900",
            "700",
            "100",
        ],
    ]

    def test_one_row_becomes_one_record_per_measure(self):
        records = read_sheet(iter(self.WIDE), "year_ending_june", "a sheet", Suppression())
        found = {record.dimensions["measure"]: record.value for record in records}
        assert found == {
            "Proceeded against": 900,
            "Convicted": 700,
            "Immediate custody": 100,
        }
        assert {record.period for record in records} == {"2026"}

    def test_the_measures_reach_the_derived_table(self):
        records = read_sheet(iter(self.WIDE), "year_ending_june", "a sheet", Suppression())
        rows = build_court_outcomes(records, {})
        theft = {
            row["measure"]: row["value"]
            for row in rows
            if row["offence_set"] == "theft" and row["sex"] == "All"
        }
        assert theft == {
            "proceeded_against": 900,
            "convicted": 700,
            "immediate_custody": 100,
        }

    def test_a_measure_this_reader_does_not_know_stops_the_build(self):
        with pytest.raises(MojFormatError, match="could not be placed"):
            classify_headers(
                ["Year", "Offence group", "Proceeded against", "Bound over"],
                "year_ending_june",
                "a sheet",
            )

    def test_a_count_column_and_a_measure_column_together_stop_the_build(self):
        with pytest.raises(MojFormatError, match="double the figure"):
            classify_headers(
                ["Year", "Offence group", "Convicted", "Count"],
                "year_ending_june",
                "a sheet",
            )

    def test_a_measure_column_and_a_measure_dimension_together_stop_the_build(self):
        with pytest.raises(MojFormatError, match="named after a measure"):
            classify_headers(
                ["Year", "Measure", "Convicted"], "year_ending_june", "a sheet"
            )

    def test_measure_columns_under_periods_across_the_top_stop_the_build(self):
        with pytest.raises(MojFormatError, match="cannot be in both"):
            classify_headers(
                ["Offence group", "Convicted", "2025"], "calendar_year", "a sheet"
            )

    def test_the_published_heading_is_what_reaches_the_series(self):
        """The record carries the file's spelling; the series normalises it.

        A measure column and a measure column heading therefore reach the
        series by the same path, so an edition that renames a measure is
        reported the same way whichever shape it publishes.
        """
        records = read_sheet(
            iter(
                [
                    ["Year ending June", "Offence Group", "Sentenced to immediate custody"],
                    ["Year ending June 2026", "04: Theft offences", "70"],
                ]
            ),
            "year_ending_june",
            "a sheet",
            Suppression(),
        )
        assert records[0].dimensions["measure"] == "Sentenced to immediate custody"
        rows = build_court_outcomes(records, {})
        assert {row["measure"] for row in rows} == {"immediate_custody"}


class TestStackedViews:
    """One sheet holding several views of the same prisoners.

    The prison population data tool publishes the long sheet behind its pivot,
    and that sheet holds every view the pivot offers. Adding two of them
    together counts the prison twice.
    """

    SHEET = [
        ["view", "Establishment", "Sex", "Age / Custody / Offence / Ethnicity breakdown",
         "Date", "Population"],
        ["a Establishment*Sex*Age band", "HMP A", "Male", "21 to 24", "30 June 2026", "10"],
        ["a Establishment*Sex*Age band", "HMP A", "Male", "25 to 29", "30 June 2026", "20"],
        ["c Establishment*Sex*Offence group", "HMP A", "Male", "04: Theft offences",
         "30 June 2026", "40"],
        ["c Establishment*Sex*Offence group", "HMP A", "Female", "04: Theft offences",
         "30 June 2026", "5"],
    ]

    VIEW = moj.StackedViews(wanted="Establishment*Sex*Offence group", breakdown="offence_group")

    def test_only_the_rows_of_the_wanted_view_are_read(self):
        records = read_sheet(
            iter(self.SHEET), "snapshot_date", "a sheet", Suppression(), self.VIEW
        )
        assert sum(record.value for record in records) == 45
        assert {record.dimensions["offence_group"] for record in records} == {
            "04: Theft offences"
        }

    def test_the_view_column_does_not_reach_the_records(self):
        records = read_sheet(
            iter(self.SHEET), "snapshot_date", "a sheet", Suppression(), self.VIEW
        )
        assert all(moj.VIEW_COLUMN not in record.dimensions for record in records)
        assert all(moj.BREAKDOWN_COLUMN not in record.dimensions for record in records)

    def test_the_letter_in_front_of_the_view_does_not_have_to_be_known(self):
        """Matched by containment, as a table identifier is."""
        records = read_sheet(
            iter(self.SHEET), "snapshot_date", "a sheet", Suppression(), self.VIEW
        )
        assert records

    def test_a_stacked_sheet_with_no_view_asked_for_stops_the_build(self):
        with pytest.raises(MojFormatError, match="counts the prison twice"):
            read_sheet(iter(self.SHEET), "snapshot_date", "a sheet", Suppression())

    def test_a_view_asked_for_where_the_sheet_has_none_stops_the_build(self):
        with pytest.raises(MojFormatError, match="no 'view' column"):
            read_sheet(
                iter(
                    [
                        ["Establishment", "Sex", "Date", "Population"],
                        ["HMP A", "Male", "30 June 2026", "10"],
                    ]
                ),
                "snapshot_date",
                "a sheet",
                Suppression(),
                self.VIEW,
            )

    def test_a_view_that_matches_nothing_lists_the_views_that_are_there(self):
        asked = moj.StackedViews(wanted="Establishment*Sex*Ethnicity", breakdown="ethnicity")
        with pytest.raises(MojFormatError) as caught:
            read_sheet(
                iter(self.SHEET), "snapshot_date", "a sheet", Suppression(), asked
            )
        message = str(caught.value)
        assert "'a Establishment*Sex*Age band'" in message
        assert "'c Establishment*Sex*Offence group'" in message

    def test_a_breakdown_that_collides_with_a_column_stops_the_build(self):
        sheet = [
            ["view", "Offence group", "Age / Custody / Offence / Ethnicity breakdown",
             "Date", "Population"],
            ["c Establishment*Sex*Offence group", "04: Theft offences",
             "04: Theft offences", "30 June 2026", "10"],
        ]
        with pytest.raises(MojFormatError, match="overwrite the other"):
            read_sheet(iter(sheet), "snapshot_date", "a sheet", Suppression(), self.VIEW)

    def test_the_prison_population_source_names_the_view_it_reads(self):
        source = next(
            source
            for source in MOJ_SOURCES
            if source.kind == KIND_OMSQ_PRISON_POPULATION
        )
        assert source.views is not None
        assert source.views.breakdown == "offence_group"


class TestColumnsNamedAsSkipped:
    """The outcomes tool's own filter flags and the averages it worked out."""

    def test_a_named_column_is_skipped(self):
        dimensions, _, count, measures = classify_headers(
            ["Year", "Offence group", "Convicted", "acsl_months"],
            "year_ending_june",
            "a sheet",
            ignore=("acsl_months",),
        )
        assert count is None
        assert list(measures.values()) == ["Convicted"]
        assert 3 not in dimensions

    def test_a_column_not_named_still_stops_the_build(self):
        with pytest.raises(MojFormatError, match="could not be placed"):
            classify_headers(
                ["Year", "Offence group", "Convicted", "acsl_months"],
                "year_ending_june",
                "a sheet",
                ignore=("custody_rate_filter",),
            )

    def test_the_outcomes_source_names_what_it_skips(self):
        source = next(
            source
            for source in MOJ_SOURCES
            if source.kind == KIND_CJSQ_OUTCOMES_BY_OFFENCE
        )
        assert "acsl_months" in source.ignore
        assert source.tables == ("pros_conv_sent",)


class TestWhatTheOtherTablesHold:
    """Every run says what the archive members it passed over are made of."""

    def test_the_outline_carries_headings_and_values(self):
        def read_sheets(_path):
            yield "pros_conv_sent_obo_new", iter(
                [["Year ending June", "Convicted"], ["Year ending June 2026", "900"]]
            )
            yield "sentence_outcomes_obo_new", iter(
                [
                    ["Custodial Sentence Length", "Sentenced"],
                    ["01: Up to and including 1 month", "70"],
                    ["01: Up to and including 1 month", "80"],
                ]
            )

        outline = moj._what_the_file_holds(read_sheets, Path(__file__), values=True)
        assert "sentence_outcomes_obo_new" in outline
        assert "'Custodial Sentence Length'" in outline
        assert "'01: Up to and including 1 month'" in outline

    def test_a_failure_lists_the_headings_without_the_values(self):
        def read_sheets(_path):
            yield "compensation_obo_new", iter([["Compensation Amount", "Count"]])

        outline = moj._what_the_file_holds(read_sheets, Path(__file__))
        assert "'Compensation Amount'" in outline
