"""Tests for asset discovery on the landing page.

The landing page markup is not under our control, so discovery is a pure
function over the page HTML and is tested against a saved shape of it. When the
Home Office changes the page, this test is where the change shows up.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from fetch import (  # noqa: E402
    KIND_FORCE_AREA_CRIME,
    KIND_OUTCOMES,
    KIND_USER_GUIDE,
    discover_assets,
    select_assets,
)

BASE = "https://assets.publishing.service.gov.uk/media/abc123/"

PAGE = f"""
<html><body>
<h1>Police recorded crime and outcomes open data tables</h1>
<p>Last updated 23 July 2026</p>

<h2>Outcomes open data</h2>
<section class="gem-c-attachment">
  <h3 class="gem-c-attachment__title">
    <a href="{BASE}outcomes-open-data-2014-15.csv">Outcomes open data year ending March 2015</a>
  </h3>
</section>
<section class="gem-c-attachment">
  <h3 class="gem-c-attachment__title">
    <a href="{BASE}outcomes-open-data-2025-26.xlsx">Outcomes open data year ending March 2026</a>
  </h3>
</section>

<h2>Police force area data tables</h2>
<section class="gem-c-attachment">
  <h3 class="gem-c-attachment__title">
    <a href="{BASE}prc-pfa-mar2026.csv">Police force area crime data to March 2026</a>
  </h3>
</section>

<h2>User guide</h2>
<section class="gem-c-attachment">
  <h3 class="gem-c-attachment__title">
    <a href="{BASE}open-data-user-guide.ods">Open data tables user guide</a>
  </h3>
</section>

<h2>Related</h2>
<p><a href="/government/statistics/crime-outcomes">A page, not a file</a></p>
<p><a href="{BASE}community-safety-partnership-2026.csv">Community safety partnership open data</a></p>
</body></html>
"""


def by_kind(assets, kind):
    return [asset for asset in assets if asset.kind == kind]


class TestDiscovery:
    def test_finds_every_data_file_and_no_html_pages(self):
        assets = discover_assets(PAGE)
        assert len(assets) == 5
        assert all(asset.url.startswith("https://") for asset in assets)

    def test_classifies_the_outcomes_series(self):
        outcomes = by_kind(discover_assets(PAGE), KIND_OUTCOMES)
        assert len(outcomes) == 2
        assert {asset.financial_year for asset in outcomes} == {"2014/15", "2025/26"}

    def test_classifies_the_force_area_crime_tables(self):
        crime = by_kind(discover_assets(PAGE), KIND_FORCE_AREA_CRIME)
        assert [asset.filename for asset in crime] == ["prc-pfa-mar2026.csv"]

    def test_classifies_the_user_guide(self):
        guide = by_kind(discover_assets(PAGE), KIND_USER_GUIDE)
        assert len(guide) == 1

    def test_resolves_relative_urls_against_the_landing_page(self):
        page = '<a href="/media/x/outcomes-open-data-2020-21.csv">Outcomes 2020/21</a>'
        asset = discover_assets(page)[0]
        assert asset.url.startswith("https://www.gov.uk/media/")

    def test_reads_a_financial_year_written_without_a_separator(self):
        page = '<a href="/x/outcomes201819.csv">Outcomes open data 201819</a>'
        assert discover_assets(page)[0].financial_year == "2018/19"

    def test_deduplicates_repeated_links(self):
        page = PAGE + f'<a href="{BASE}outcomes-open-data-2014-15.csv">again</a>'
        assert len(discover_assets(page)) == 5


class TestSelection:
    def test_drops_files_outside_the_three_kinds_we_use(self):
        selected = select_assets(discover_assets(PAGE), from_year=2014)
        assert len(selected) == 4
        assert "community-safety-partnership-2026.csv" not in {
            asset.filename for asset in selected
        }

    def test_respects_the_earliest_year_requested(self):
        selected = select_assets(discover_assets(PAGE), from_year=2020)
        outcomes = by_kind(selected, KIND_OUTCOMES)
        assert [asset.financial_year for asset in outcomes] == ["2025/26"]

    def test_keeps_an_outcomes_file_whose_year_cannot_be_read(self):
        page = '<a href="/x/outcomes-latest.csv">Outcomes open data, latest</a>'
        selected = select_assets(discover_assets(page), from_year=2014)
        assert len(selected) == 1
        assert selected[0].financial_year is None


class TestPublishedLinkTitles:
    """The exact titles the landing page carried on 23 July 2026.

    The published titles name the year a financial year ends in, which none of
    the original parsing handled, so every outcomes file came back undated and
    the earliest year filter silently did nothing.
    """

    REAL_TITLES = [
        ("Outcomes open data, year ending March 2026", "2025/26"),
        ("Outcomes open data, year ending March 2025", "2024/25"),
        ("Outcomes open data year ending March 2018", "2017/18"),
        ("Outcomes open data year ending March 2015", "2014/15"),
    ]

    @pytest.mark.parametrize("title,expected", REAL_TITLES)
    def test_year_ending_march_maps_to_a_financial_year(self, title, expected):
        from fetch import financial_years_covered

        assert financial_years_covered(title) == (expected,)

    def test_the_pre_2014_archive_is_read_as_a_range(self):
        from fetch import financial_years_covered

        covered = financial_years_covered(
            "Outcomes open data year ending March 2006 to year ending March 2014"
        )
        assert covered[0] == "2005/06"
        assert covered[-1] == "2013/14"
        assert len(covered) == 9

    def test_the_pre_2014_archive_is_not_selected(self):
        # It is published as ODS, which the transform does not read, and it is
        # wholly before the period this dashboard covers.
        page = (
            '<a href="/x/prc-outcomes-2006-2014.ods">Outcomes open data year '
            "ending March 2006 to year ending March 2014</a>"
        )
        assert select_assets(discover_assets(page), from_year=2014) == []

    def test_a_file_that_ends_inside_the_period_is_kept(self):
        page = (
            '<a href="/x/prc-outcomes.xlsx">Outcomes open data year ending '
            "March 2006 to year ending March 2016</a>"
        )
        assert len(select_assets(discover_assets(page), from_year=2014)) == 1

    def test_force_area_tables_are_classified_without_the_word_crime(self):
        page = (
            '<a href="/x/prc-pfa-mar2026.csv">Police force area data tables, '
            "year ending March 2026</a>"
        )
        assert discover_assets(page)[0].kind == KIND_FORCE_AREA_CRIME


class TestForceAreaTableTitles:
    """The exact titles of the police force area tables on the landing page.

    They are titled three different ways, none of which matches the outcomes
    series, and all four files are ODS.
    """

    def test_the_current_file_is_open_ended(self):
        from fetch import OPEN_ENDED, financial_years_covered

        covered = financial_years_covered(
            "Police recorded crime open data Police Force Area tables, year "
            "ending March 2013 onwards"
        )
        assert covered[0] == "2012/13"
        assert OPEN_ENDED in covered

    def test_a_title_without_the_word_ending_still_reads(self):
        from fetch import financial_years_covered

        covered = financial_years_covered(
            "Police recorded crime open data Police Force Area tables from "
            "March 2008 to March 2012"
        )
        assert covered[0] == "2007/08"
        assert covered[-1] == "2011/12"

    def test_only_the_current_force_area_file_is_selected(self):
        page = "".join(
            f'<a href="/x/{name}">{title}</a>'
            for name, title in [
                ("pfa-current.ods", "Police recorded crime open data Police Force Area tables, year ending March 2013 onwards"),
                ("pfa-2008.ods", "Police recorded crime open data Police Force Area tables from March 2008 to March 2012"),
                ("pfa-2003.ods", "Police recorded crime open data Police Force Area tables from year ending March 2003 to year ending March 2007"),
            ]
        )
        selected = select_assets(discover_assets(page), from_year=2014)
        assert [asset.filename for asset in selected] == ["pfa-current.ods"]

    def test_the_vawg_subcode_file_is_not_taken(self):
        # It is neither the outcomes series nor a force area crime table, and
        # nothing on the site uses it.
        page = (
            '<a href="/x/vawg.ods">Police recorded crime subcodes for selected '
            "VAWG offences, from year ending March 2021 to year ending March "
            "2026</a>"
        )
        assert select_assets(discover_assets(page), from_year=2014) == []


class TestRollingYearFiles:
    """A year ending June, September or December overlaps the financial years."""

    def test_a_year_ending_june_outcomes_file_is_passed_over(self):
        from fetch import KIND_OTHER, _classify

        kind, reason = _classify("Outcomes open data, year ending June 2026")
        assert kind == KIND_OTHER
        assert "rolling year ending June" in reason

    def test_a_year_ending_march_outcomes_file_is_still_taken(self):
        from fetch import KIND_OUTCOMES, _classify

        kind, _ = _classify("Outcomes open data, year ending March 2026")
        assert kind == KIND_OUTCOMES

    def test_september_and_december_are_passed_over_too(self):
        from fetch import KIND_OTHER, _classify

        for month in ("September", "December"):
            kind, _ = _classify(f"Outcomes open data, year ending {month} 2026")
            assert kind == KIND_OTHER
