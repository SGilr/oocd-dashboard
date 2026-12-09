"""The offence subgroup table, and the gates that keep it honest.

A subgroup table is the one derived table where a silent failure is invisible
to a reader. A missing outcome type shows up as a series that vanishes from a
chart; a subgroup that the registry does not list, or that two spellings split
in two, shows up as a slice that is simply a bit smaller than it should be.
Nobody reading the chart can tell.

So two things are pinned here. A subgroup the registry does not list stops the
build, rather than falling into "other". And the subgroups of every offence
group add up to that group exactly, for every force, year and count basis.
"""

import csv
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import (  # noqa: E402
    COUNT_BASES,
    SUBGROUP_REGISTRY_PATH,
    load_subgroup_registry,
    subgroup_key,
)
from transform import Aggregator, build_tables, process_outcomes_file  # noqa: E402
from validate import Report, check_subgroups_sum_to_groups  # noqa: E402

HEADER = [
    "Financial Year",
    "Financial Quarter",
    "Force Name",
    "Offence Code",
    "Offence Group",
    "Offence Subgroup",
    "Outcome Type",
    "Number of outcomes for offences that were recorded in the quarter",
    "Number of outcomes for investigations that were closed in the quarter",
]

# A registry small enough to reason about, carrying the one thing the real file
# has to carry: two published spellings of a single subgroup.
LABELS = {
    (subgroup_key("Theft offences"), subgroup_key("Shoplifting")): "Shoplifting",
    (subgroup_key("Theft offences"), subgroup_key("Shop lifting")): "Shoplifting",
    (subgroup_key("Theft offences"), subgroup_key("Bicycle theft")): "Bicycle theft",
    (subgroup_key("Fraud offences"), subgroup_key("Fraud: NFIB")): "Fraud: NFIB",
}


def write_rows(path: Path, rows: list[list[object]]) -> Path:
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(rows)
    return path


def row(group, subgroup, outcome_type, recorded, closed, fy="2025/26", force="Kent"):
    return [fy, 1, force, "049", group, subgroup, outcome_type, recorded, closed]


def run(tmp_path, rows, labels=None):
    aggregator = Aggregator(subgroup_labels=LABELS if labels is None else labels)
    process_outcomes_file(write_rows(tmp_path / "outcomes.csv", rows), aggregator, [])
    return aggregator


class TestTheRegistry:
    """The shipped registry, and what the loader refuses."""

    def test_the_shipped_registry_loads(self):
        registry = load_subgroup_registry()
        assert registry["labels"], "the registry maps no subgroups"
        assert registry["version"] is not None
        assert registry["last_reviewed"]

    def test_every_offence_group_in_the_live_table_is_in_the_registry(self):
        """The registry has to cover the groups the published data carries.

        Read from the committed derived table rather than named here, so a new
        offence group arriving in a future edition fails this test rather than
        passing a list someone forgot to update.
        """
        table = Path(__file__).resolve().parents[2] / "data/processed/force_offence_year.csv"
        if not table.exists():
            pytest.skip("no live derived tables in this checkout")
        with table.open(encoding="utf-8") as handle:
            live = {row["offence_group"] for row in csv.DictReader(handle)}
        registered = {group for group, _ in load_subgroup_registry()["labels"]}
        missing = sorted(group for group in live if subgroup_key(group) not in registered)
        assert not missing, f"offence groups with no subgroup entry: {missing}"

    def test_case_and_spacing_are_not_a_different_subgroup(self):
        registry = load_subgroup_registry(SUBGROUP_REGISTRY_PATH)
        group, subgroup = next(iter(registry["labels"]))
        assert registry["labels"][(group, subgroup)] == registry["labels"][
            (subgroup_key(f"  {group.upper()} "), subgroup_key(f" {subgroup.title()}  "))
        ]

    def test_a_group_with_no_subgroups_is_refused(self, tmp_path):
        path = tmp_path / "subgroups.yml"
        path.write_text(yaml.safe_dump({"version": 1, "groups": {"Theft offences": {}}}))
        with pytest.raises(ValueError, match="lists no subgroups"):
            load_subgroup_registry(path)

    def test_a_pair_with_no_label_is_refused(self, tmp_path):
        path = tmp_path / "subgroups.yml"
        path.write_text(
            yaml.safe_dump({"version": 1, "groups": {"Theft offences": {"Shoplifting": None}}})
        )
        with pytest.raises(ValueError, match="no label"):
            load_subgroup_registry(path)

    def test_one_spelling_with_two_labels_is_refused(self, tmp_path):
        """Case folding makes these one key, so the file would otherwise pick
        whichever came last and lose the other label without a word."""
        path = tmp_path / "subgroups.yml"
        path.write_text(
            "version: 1\n"
            "groups:\n"
            "  Theft offences:\n"
            "    Shoplifting: Shoplifting\n"
            "    shoplifting: Shop theft\n"
        )
        with pytest.raises(ValueError, match="listed twice"):
            load_subgroup_registry(path)

    def test_an_empty_registry_is_refused(self, tmp_path):
        path = tmp_path / "subgroups.yml"
        path.write_text(yaml.safe_dump({"version": 1, "groups": {}}))
        with pytest.raises(ValueError, match="no offence groups"):
            load_subgroup_registry(path)


class TestAnUnmappedSubgroupStopsTheBuild:
    def test_an_unmapped_subgroup_is_counted_and_not_absorbed(self, tmp_path):
        aggregator = run(
            tmp_path,
            [
                row("Theft offences", "Shoplifting", 1, 5, 7),
                row("Theft offences", "Theft from a shop", 1, 2, 3),
            ],
        )
        assert dict(aggregator.unknown_subgroups) == {
            ("Theft offences", "Theft from a shop"): 1
        }
        # It is in no subgroup row, which is why the build has to stop.
        labels = {key[3] for key in aggregator.subgroup}
        assert labels == {"Shoplifting"}
        # The offence group table still has it, so the sums would not agree.
        assert aggregator.offence[("Kent", "2025/26", "Theft offences")]["closed"][
            "charge"
        ] == 10

    def test_a_missing_subgroup_value_is_unmapped_rather_than_blank(self, tmp_path):
        aggregator = run(tmp_path, [row("Theft offences", "", 1, 5, 7)])
        assert dict(aggregator.unknown_subgroups) == {("Theft offences", ""): 1}
        assert not aggregator.subgroup

    def test_the_same_subgroup_under_a_different_group_is_unmapped(self, tmp_path):
        """Subgroup names are not unique across groups, so the pair is the key."""
        aggregator = run(tmp_path, [row("Robbery", "Shoplifting", 1, 5, 7)])
        assert dict(aggregator.unknown_subgroups) == {("Robbery", "Shoplifting"): 1}


class TestVariantSpellingsMerge:
    def test_two_published_spellings_become_one_row(self, tmp_path):
        aggregator = run(
            tmp_path,
            [
                row("Theft offences", "Shoplifting", 1, 5, 7),
                row("Theft offences", "Shop lifting", 1, 2, 3, fy="2025/26"),
            ],
        )
        assert not aggregator.unknown_subgroups
        cell = aggregator.subgroup[("Kent", "2025/26", "Theft offences", "Shoplifting")]
        assert cell["closed"]["all"]["charge"] == 10
        assert cell["recorded"]["all"]["charge"] == 7

    def test_trailing_space_is_the_same_subgroup(self, tmp_path):
        aggregator = run(tmp_path, [row("Theft offences", "Shoplifting  ", 1, 5, 7)])
        assert not aggregator.unknown_subgroups
        assert ("Kent", "2025/26", "Theft offences", "Shoplifting") in aggregator.subgroup


class TestTheCountsThemselves:
    def test_charge_and_out_of_court_are_split_by_outcome_type(self, tmp_path):
        aggregator = run(
            tmp_path,
            [
                row("Theft offences", "Shoplifting", 1, 10, 20),
                row("Theft offences", "Shoplifting", 8, 1, 2),
                row("Theft offences", "Shoplifting", 22, 3, 4),
                # Type 4, taken into consideration, accompanies a prosecution
                # rather than replacing one, and is in neither measure.
                row("Theft offences", "Shoplifting", 4, 100, 200),
            ],
        )
        cell = aggregator.subgroup[("Kent", "2025/26", "Theft offences", "Shoplifting")]
        assert cell["closed"]["all"] == {"charge": 20, "oocd": 6}
        assert cell["recorded"]["all"] == {"charge": 10, "oocd": 4}

    def test_a_fraud_subgroup_is_in_all_but_not_in_ex_fraud(self, tmp_path):
        aggregator = run(
            tmp_path,
            [
                row("Fraud offences", "Fraud: NFIB", 1, 10, 20),
                row("Theft offences", "Shoplifting", 1, 1, 2),
            ],
        )
        fraud = aggregator.subgroup[("Kent", "2025/26", "Fraud offences", "Fraud: NFIB")]
        assert fraud["closed"]["all"]["charge"] == 20
        assert fraud["closed"]["ex_fraud"]["charge"] == 0
        theft = aggregator.subgroup[("Kent", "2025/26", "Theft offences", "Shoplifting")]
        assert theft["closed"]["ex_fraud"]["charge"] == 2


class TestTheTable:
    def test_a_row_of_zeros_is_dropped(self, tmp_path):
        aggregator = run(
            tmp_path,
            [
                row("Theft offences", "Shoplifting", 1, 5, 7),
                row("Theft offences", "Bicycle theft", 1, 0, 0),
            ],
        )
        table = build_tables(aggregator)["force_offence_subgroup_year"]
        assert [entry["offence_subgroup"] for entry in table] == ["Shoplifting"]

    def test_dropping_zero_rows_cannot_change_a_group_total(self, tmp_path):
        """The property that makes dropping them safe, stated as a test."""
        aggregator = run(
            tmp_path,
            [
                row("Theft offences", "Shoplifting", 1, 5, 7),
                row("Theft offences", "Bicycle theft", 1, 0, 0),
                row("Theft offences", "Bicycle theft", 8, 0, 0),
            ],
        )
        tables = build_tables(aggregator)
        group = next(
            entry
            for entry in tables["force_offence_year"]
            if entry["offence_group"] == "Theft offences"
        )
        for basis in COUNT_BASES:
            for measure in ("oocd", "charge"):
                assert group[f"{basis}_{measure}"] == sum(
                    entry[f"{basis}_all_{measure}"]
                    for entry in tables["force_offence_subgroup_year"]
                    if entry["offence_group"] == "Theft offences"
                )

    def test_the_columns_follow_the_force_year_convention(self, tmp_path):
        aggregator = run(tmp_path, [row("Theft offences", "Shoplifting", 1, 5, 7)])
        entry = build_tables(aggregator)["force_offence_subgroup_year"][0]
        assert list(entry) == [
            "force",
            "slug",
            "fy",
            "offence_group",
            "offence_subgroup",
            "closed_all_oocd",
            "closed_all_charge",
            "closed_ex_fraud_oocd",
            "closed_ex_fraud_charge",
            "recorded_all_oocd",
            "recorded_all_charge",
            "recorded_ex_fraud_oocd",
            "recorded_ex_fraud_charge",
        ]


class TestTheValidationGate:
    """check_subgroups_sum_to_groups has to fail on each way the sums can part."""

    @staticmethod
    def tables(group_oocd=10, group_charge=20, parts=((5, 10), (5, 10))):
        return {
            "force_offence_year": {
                "rows": [
                    {
                        "force": "Kent",
                        "slug": "kent",
                        "fy": "2025/26",
                        "offence_group": "Theft offences",
                        **{
                            f"{basis}_oocd": group_oocd for basis in COUNT_BASES
                        },
                        **{
                            f"{basis}_charge": group_charge for basis in COUNT_BASES
                        },
                    }
                ]
            },
            "force_offence_subgroup_year": {
                "rows": [
                    {
                        "force": "Kent",
                        "slug": "kent",
                        "fy": "2025/26",
                        "offence_group": "Theft offences",
                        "offence_subgroup": name,
                        **{
                            f"{basis}_{variant}_oocd": oocd if variant == "all" else 0
                            for basis in COUNT_BASES
                            for variant in ("all", "ex_fraud")
                        },
                        **{
                            f"{basis}_{variant}_charge": charge if variant == "all" else 0
                            for basis in COUNT_BASES
                            for variant in ("all", "ex_fraud")
                        },
                    }
                    for name, (oocd, charge) in (
                        (f"Subgroup {index}", part) for index, part in enumerate(parts)
                    )
                ]
            },
        }

    def test_matching_sums_pass(self):
        report = Report()
        check_subgroups_sum_to_groups(self.tables(), report)
        assert not report.failures
        assert report.notes

    def test_a_lost_subgroup_fails(self):
        report = Report()
        check_subgroups_sum_to_groups(self.tables(parts=((5, 10),)), report)
        assert report.failures
        assert "do not equal the sum of their subgroups" in report.failures[0]["detail"]

    def test_a_double_counted_subgroup_fails(self):
        report = Report()
        check_subgroups_sum_to_groups(
            self.tables(parts=((5, 10), (5, 10), (5, 10))), report
        )
        assert report.failures

    def test_a_subgroup_whose_group_has_no_row_fails(self):
        tables = self.tables()
        tables["force_offence_year"]["rows"][0]["offence_group"] = "Robbery"
        report = Report()
        check_subgroups_sum_to_groups(tables, report)
        assert report.failures

    def test_a_missing_table_fails_rather_than_passing_quietly(self):
        report = Report()
        check_subgroups_sum_to_groups({"force_offence_year": {"rows": []}}, report)
        assert report.failures
