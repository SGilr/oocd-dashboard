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
    KIND_OMSQ_RECEPTIONS_ANNUAL,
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
                ["Offence group", "Sex", "Ethnicity", "Count"],
                "calendar_year",
                "a sheet",
            )

    def test_the_error_names_every_unplaceable_heading(self):
        with pytest.raises(MojFormatError) as caught:
            classify_headers(
                ["Offence group", "Ethnicity", "Disposal venue"],
                "calendar_year",
                "a sheet",
            )
        assert "Ethnicity" in str(caught.value)
        assert "Disposal venue" in str(caught.value)

    def test_a_long_table_is_placed(self):
        dimensions, periods, count = classify_headers(
            ["Year", "Offence group", "Measure", "Count"], "year_ending_june", "a sheet"
        )
        assert dimensions[1] == "offence_group"
        assert dimensions[2] == "measure"
        assert count == 3

    def test_a_matrix_table_is_placed(self):
        dimensions, periods, count = classify_headers(
            ["Offence group", "Sex", "2024", "2025"], "calendar_year", "a sheet"
        )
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
            sheets_wanted(read_sheets, Path("omsq.ods"), ("2.A.8", "2.A.12"))
        assert "2.A.12" in str(caught.value)
        assert "Contents" in str(caught.value)

    def test_a_file_with_no_table_list_is_read_whole(self):
        def read_sheets(_path):
            yield "anything", [["a"]]

        assert len(sheets_wanted(read_sheets, Path("cjsq.csv"), ())) == 1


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
