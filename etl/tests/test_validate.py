"""Tests that the build gates actually fire.

A validation script that never fails is worse than none, because it reads as
assurance. These tests break the derived tables on purpose and check that the
right gate catches it.
"""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import CANONICAL_FORCES, COUNT_BASES, OOCD_TYPES, OUTCOME_LABELS  # noqa: E402
from validate import (  # noqa: E402
    Report,
    check_forces,
    check_negative_counts,
    check_outcome_type_coverage,
    check_provenance,
    check_totals_reconcile,
    check_year_on_year,
)

FRAUD_VARIANTS = ("all", "ex_fraud")


def make_row(force="Kent", fy="2020/21", oocd_counts=None, charge=100, other=500):
    """Build one internally consistent derived row."""
    oocd_counts = oocd_counts or dict.fromkeys(OOCD_TYPES, 10)
    row = {"force": force, "slug": force.lower(), "fy": fy, "q": 1}
    for basis in COUNT_BASES:
        for variant in FRAUD_VARIANTS:
            prefix = f"{basis}_{variant}_"
            oocd_total = 0
            for outcome_type in OOCD_TYPES:
                value = oocd_counts[outcome_type]
                row[f"{prefix}t{outcome_type}"] = value
                oocd_total += value
            row[f"{prefix}t1"] = charge
            row[f"{prefix}oocd"] = oocd_total
            row[f"{prefix}positive"] = oocd_total + charge
            row[f"{prefix}assigned"] = oocd_total + charge + other
    return row


def tables_from(rows, name="force_year"):
    empty = {"meta": {}, "rows": []}
    tables = {
        key: dict(empty)
        for key in (
            "force_quarter",
            "force_year",
            "national_quarter",
            "national_year",
            "force_offence_year",
        )
    }
    tables[name] = {"meta": {}, "rows": rows}
    return tables


class TestTotalsReconcile:
    def test_consistent_rows_pass(self):
        report = Report()
        check_totals_reconcile(tables_from([make_row()]), report)
        assert report.failures == []

    def test_out_of_court_total_that_does_not_match_its_components_fails(self):
        row = make_row()
        row["closed_all_oocd"] += 7
        report = Report()
        check_totals_reconcile(tables_from([row]), report)
        assert any(f["check"] == "totals_reconcile" for f in report.failures)

    def test_positive_total_missing_the_charge_comparator_fails(self):
        row = make_row()
        row["closed_all_positive"] -= row["closed_all_t1"]
        report = Report()
        check_totals_reconcile(tables_from([row]), report)
        assert report.failures

    def test_positive_outcomes_exceeding_all_assigned_fails(self):
        row = make_row(other=0)
        row["closed_all_assigned"] = row["closed_all_positive"] - 1
        report = Report()
        check_totals_reconcile(tables_from([row]), report)
        assert report.failures


class TestForceCoverage:
    def test_all_forty_four_pass(self):
        report = Report()
        check_forces({"forces": list(CANONICAL_FORCES)}, report)
        assert report.failures == []

    def test_a_missing_force_fails(self):
        report = Report()
        check_forces({"forces": list(CANONICAL_FORCES[:-1])}, report)
        assert report.failures
        assert "British Transport Police" in report.failures[0]["missing"]

    def test_an_unrecognised_force_name_fails_rather_than_being_dropped(self):
        report = Report()
        check_forces(
            {"forces": list(CANONICAL_FORCES), "unknown_force_names": {"Ambridge": 12}},
            report,
        )
        assert any(f["check"] == "force_names" for f in report.failures)


class TestOutcomeTypeCoverage:
    @staticmethod
    def _all_types(year_for_new: str = "2024/25") -> dict:
        from common import OUTCOME_FIRST_YEAR

        return {
            str(t): [year_for_new if t in OUTCOME_FIRST_YEAR else "2020/21"]
            for t in OUTCOME_LABELS
        }

    def test_all_types_pass(self):
        report = Report()
        check_outcome_type_coverage({"outcome_type_years": self._all_types()}, report)
        assert report.failures == []

    def test_deferred_prosecution_types_are_not_flagged_before_they_exist(self):
        # Data ending in 2023/24 cannot contain outcomes 23 or 24, so their
        # absence is expected and must not raise a flag on every refresh.
        years = {str(t): ["2023/24"] for t in OUTCOME_LABELS if t not in (23, 24)}
        report = Report()
        check_outcome_type_coverage({"outcome_type_years": years}, report)
        assert report.failures == []
        flagged = [f for f in report.flags if f["check"] == "outcome_type_coverage"]
        assert not any("23" in str(f.get("missing")) for f in flagged)

    def test_deferred_prosecution_counts_before_their_first_year_fail(self):
        # A count under 23 or 24 before the published tables carry them means a
        # column has been misread. The boundary follows the data, which carries
        # them from 2024/25, not the counting rules, which introduce them from
        # April 2026.
        years = self._all_types(year_for_new="2023/24")
        report = Report()
        check_outcome_type_coverage({"outcome_type_years": years}, report)
        assert any("before 2024/25" in f["detail"] for f in report.failures)

    def test_deferred_prosecution_counts_in_2024_25_are_accepted(self):
        # The 22 October 2026 republication put them there.
        years = self._all_types(year_for_new="2024/25")
        report = Report()
        check_outcome_type_coverage({"outcome_type_years": years}, report)
        assert report.failures == []

    def test_a_missing_outcome_type_fails(self):
        years = {str(t): ["2020/21"] for t in OUTCOME_LABELS if t != 7}
        report = Report()
        check_outcome_type_coverage({"outcome_type_years": years}, report)
        assert report.failures


class TestNegativeCounts:
    """Negative counts are published corrections, not corruption.

    A force that cancels or reclassifies a crime recorded in an earlier quarter
    produces a negative adjustment, and the Home Office publishes it. Failing on
    those would mean the build could never pass on real data. The line is drawn
    at where the negative lands.
    """

    def test_negative_source_rows_are_flagged_not_failed(self):
        report = Report()
        check_negative_counts(
            {"negative_count_rows": 798, "negative_counts_by_force_year": {"Kent|2014/15": 3}},
            tables_from([]),
            report,
        )
        assert report.failures == []
        assert any("published corrections" in flag["detail"] for flag in report.flags)

    def test_a_negative_quarterly_cell_is_flagged_not_failed(self):
        row = make_row()
        row["q"] = 1
        row["closed_all_t6"] = -2
        report = Report()
        check_negative_counts({}, tables_from([row], name="force_quarter"), report)
        assert report.failures == []
        assert any("quarterly cells are negative" in flag["detail"] for flag in report.flags)

    def test_a_negative_annual_total_fails(self):
        # Corrections exceeding a whole year of activity are not corrections.
        row = make_row()
        row.pop("q")
        row["closed_all_oocd"] = -1
        report = Report()
        check_negative_counts({}, tables_from([row], name="force_year"), report)
        assert report.failures

    def test_negatives_inside_outcome_type_zero_are_only_noted(self):
        report = Report()
        check_negative_counts({"negative_count_rows_excluded": 4009}, tables_from([]), report)
        assert report.failures == [] and report.flags == []
        assert any("never enters a derived total" in n["detail"] for n in report.notes)


class TestYearOnYear:
    def test_a_large_move_is_flagged_not_failed(self):
        rows = [
            make_row(fy="2020/21", oocd_counts=dict.fromkeys(OOCD_TYPES, 100)),
            make_row(fy="2021/22", oocd_counts=dict.fromkeys(OOCD_TYPES, 400)),
        ]
        report = Report()
        check_year_on_year(tables_from(rows), report)
        assert report.failures == []
        assert len(report.flags) == 1
        assert report.flags[0]["change_pct"] == 300.0

    def test_a_small_series_is_not_flagged(self):
        rows = [
            make_row(fy="2020/21", oocd_counts=dict.fromkeys(OOCD_TYPES, 1)),
            make_row(fy="2021/22", oocd_counts=dict.fromkeys(OOCD_TYPES, 8)),
        ]
        report = Report()
        check_year_on_year(tables_from(rows), report)
        assert report.flags == []

    def test_a_modest_move_is_not_flagged(self):
        rows = [
            make_row(fy="2020/21", oocd_counts=dict.fromkeys(OOCD_TYPES, 100)),
            make_row(fy="2021/22", oocd_counts=dict.fromkeys(OOCD_TYPES, 110)),
        ]
        report = Report()
        check_year_on_year(tables_from(rows), report)
        assert report.flags == []


class TestProvenance:
    def test_live_data_passes_without_a_flag(self):
        report = Report()
        check_provenance({"provenance": "home_office_open_data"}, report)
        assert report.failures == [] and report.flags == []

    def test_fixture_data_is_flagged_so_it_cannot_be_published_unnoticed(self):
        report = Report()
        check_provenance({"provenance": "fixture"}, report)
        assert report.flags and report.failures == []

    def test_an_unrecognised_provenance_fails(self):
        report = Report()
        check_provenance({"provenance": "somewhere"}, report)
        assert report.failures


class TestFraudCorrections:
    """Excluding fraud can raise a total, and that is not an error.

    Fraud rows carrying negative corrections mean the all fraud total is lower
    than the excluding fraud total. Failing on that would mean the build could
    never pass on real data.
    """

    def test_a_larger_total_excluding_fraud_is_flagged_not_failed(self):
        row = make_row()
        row["closed_ex_fraud_assigned"] = row["closed_all_assigned"] + 1
        report = Report()
        check_totals_reconcile(tables_from([row]), report)
        assert report.failures == []
        assert any("negative corrections" in flag["detail"] for flag in report.flags)

    def test_the_flag_reports_the_size_of_the_correction(self):
        row = make_row()
        row["closed_ex_fraud_assigned"] = row["closed_all_assigned"] + 7
        report = Report()
        check_totals_reconcile(tables_from([row]), report)
        flag = next(f for f in report.flags if "negative corrections" in f["detail"])
        assert "-7" in flag["detail"]

    def test_components_still_have_to_add_up(self):
        # Corrections do not excuse a total that does not equal its parts.
        row = make_row()
        row["closed_all_oocd"] += 3
        report = Report()
        check_totals_reconcile(tables_from([row]), report)
        assert report.failures


class TestVintageAwareReconciliation:
    """A bulletin figure describes one edition of one file.

    The Home Office revises and republishes the outcomes files. The targets were
    pinned to figures from the July 2026 bulletin, on the recorded basis, for the
    most recent year, at a hundredth of a per cent. That is the one number in the
    dataset guaranteed to move, because on the recorded basis outcomes keep being
    attributed back to the quarter the offence was recorded as investigations
    close. The check failed on the 22 October 2026 republication for a reason
    that was not an error.
    """

    @staticmethod
    def _manifest(filename: str) -> dict:
        return {
            "provenance": "home_office_open_data",
            "files": [
                {
                    "kind": "outcomes_open_data",
                    "financial_year": "2025/26",
                    "filename": filename,
                }
            ],
        }

    @staticmethod
    def _tables(charge: int) -> dict:
        row = make_row(fy="2025/26", charge=charge)
        row.pop("q", None)
        return tables_from([row], name="national_year")

    def _run(self, tmp_path, monkeypatch, *, value, derived, describes, read,
             floor_tolerance=None, extra=None, also=None):
        import validate as v

        target = {
            "id": "charge-2025-26",
            "kind": "published",
            "financial_year": "2025/26",
            "measure": "charge_total",
            "basis": "closed",
            "fraud_variant": "all",
            "value": value,
            "tolerance_pct": 0.01,
            "source_file": describes,
        }
        if floor_tolerance is not None:
            target["floor_tolerance_pct"] = floor_tolerance
        if extra:
            target.update(extra)
        targets = [target] + list(also or [])
        path = tmp_path / "reconciliation.yml"
        path.write_text(yaml.safe_dump({"targets": targets}), encoding="utf-8")
        monkeypatch.setattr(v, "RECONCILIATION_PATH", path)

        report = Report()
        v.check_reconciliation(self._tables(derived), self._manifest(read), report)
        return report

    def test_same_edition_must_agree_exactly(self, tmp_path, monkeypatch):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=447514,
            describes="mar2026-230726.xlsx", read="mar2026-230726.xlsx",
        )
        assert report.failures == []

    def test_same_edition_disagreeing_fails(self, tmp_path, monkeypatch):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-230726.xlsx",
        )
        assert any("same numbers" in f["detail"] for f in report.failures)

    def test_a_later_edition_reporting_more_is_flagged_not_failed(self, tmp_path, monkeypatch):
        # The 22 October 2026 republication. Outcomes accumulate on the recorded
        # basis, so a rise is expected and must not stop the build.
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
        )
        assert report.failures == []
        assert any("used as a floor" in f["detail"] for f in report.flags)

    def test_a_later_edition_reporting_fewer_fails(self, tmp_path, monkeypatch):
        # Outcomes accumulating cannot explain a fall.
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=400000,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
        )
        assert any("BELOW the published" in f["detail"] for f in report.failures)

    def test_a_trivial_fall_is_within_the_floor_tolerance(self, tmp_path, monkeypatch):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=447000,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
        )
        assert report.failures == []

    def test_resting_only_on_floors_is_reported(self, tmp_path, monkeypatch):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
        )
        assert any("resting on floors" in f["detail"] for f in report.flags)


class TestATargetThatCannotBeRestored:
    """Some stale targets can never become exact again.

    The Home Office republished the open data tables for the year ending March
    2026 on 22 October 2026 without revising the bulletin that described them,
    and the next annual bulletin covers the following year. So the figure the
    published targets hold describes tables the extract no longer reads, and no
    figure will ever describe the ones it does. Telling a reader to go and
    update the target from the current bulletin is then an instruction to find
    a document that was never written, and it would stand in the validation
    output for as long as the file exists.
    """

    _manifest = staticmethod(TestVintageAwareReconciliation._manifest)
    _tables = staticmethod(TestVintageAwareReconciliation._tables)
    _run = TestVintageAwareReconciliation._run

    def _stale_flag(self, report):
        return next(f for f in report.flags if "used as a floor" in f["detail"])

    def test_by_default_a_stale_target_still_says_to_read_the_bulletin(
        self, tmp_path, monkeypatch
    ):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
        )
        assert "Read the current bulletin" in self._stale_flag(report)["detail"]

    def test_an_unrestorable_target_reports_its_reason_instead(
        self, tmp_path, monkeypatch
    ):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
            extra={
                "exact_check_restorable": False,
                "stale_note": "The bulletin was never revised.",
            },
        )
        detail = self._stale_flag(report)["detail"]
        assert "The bulletin was never revised." in detail
        assert "Read the current bulletin" not in detail

    def test_an_unrestorable_target_without_a_note_still_explains_itself(
        self, tmp_path, monkeypatch
    ):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
            extra={"exact_check_restorable": False},
        )
        detail = self._stale_flag(report)["detail"]
        assert "cannot be" in detail and "restored" in detail
        assert "Read the current bulletin" not in detail

    def test_it_is_still_a_floor_and_a_fall_still_fails(self, tmp_path, monkeypatch):
        # Saying the check cannot be made exact must not turn it off. A later
        # edition reporting fewer outcomes is still not something revision
        # explains, whatever the bulletin did.
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=400000,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
            extra={
                "exact_check_restorable": False,
                "stale_note": "The bulletin was never revised.",
            },
        )
        assert any("BELOW the published" in f["detail"] for f in report.failures)

    def test_the_fields_reach_the_report_so_the_site_can_render_them(
        self, tmp_path, monkeypatch
    ):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
            extra={
                "exact_check_restorable": False,
                "stale_note": "The bulletin was never revised.",
            },
        )
        flag = self._stale_flag(report)
        assert flag["exact_check_restorable"] is False
        assert flag["stale_note"] == "The bulletin was never revised."

    def test_all_published_unrestorable_changes_the_summary(self, tmp_path, monkeypatch):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
            extra={
                "exact_check_restorable": False,
                "stale_note": "The bulletin was never revised.",
            },
        )
        summary = next(
            f for f in report.flags if "No published target describes" in f["detail"]
        )
        assert "floors on purpose" in summary["detail"]
        assert not any("resting on floors. Read" in f["detail"] for f in report.flags)

    def test_one_restorable_among_them_keeps_the_old_summary(self, tmp_path, monkeypatch):
        # A revision exists for one of them, so somebody should type it in and
        # the message must keep saying so.
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
            extra={"exact_check_restorable": False, "stale_note": "Never revised."},
            also=[
                {
                    "id": "oocd-2025-26",
                    "kind": "published",
                    "financial_year": "2025/26",
                    "measure": "oocd_total",
                    "basis": "closed",
                    "fraud_variant": "all",
                    "value": 1,
                    "tolerance_pct": 0.01,
                    "source_file": "mar2026-230726.xlsx",
                }
            ],
        )
        assert any("resting on floors" in f["detail"] for f in report.flags)

    def test_an_exact_recomputation_target_is_counted_in_the_summary(
        self, tmp_path, monkeypatch
    ):
        report = self._run(
            tmp_path, monkeypatch, value=447514, derived=486106,
            describes="mar2026-230726.xlsx", read="mar2026-221026.xlsx",
            extra={"exact_check_restorable": False, "stale_note": "Never revised."},
            also=[
                {
                    "id": "charge-2025-26-recomputed",
                    "kind": "recomputation",
                    "financial_year": "2025/26",
                    "measure": "charge_total",
                    "basis": "closed",
                    "fraud_variant": "all",
                    "value": 486106,
                    "tolerance_pct": 0.01,
                    "source_file": "mar2026-221026.xlsx",
                }
            ],
        )
        summary = next(
            f for f in report.flags if "No published target describes" in f["detail"]
        )
        assert "1 recomputation target" in summary["detail"]
        assert "not resting on floors alone" in summary["detail"]


class TestTheRealTargetsFile:
    """etl/reconciliation.yml is the one place the published figures live.

    These check the file in the repository rather than a fixture, because the
    cost of a target that quietly stops meaning anything is the whole
    traceability claim the site rests on.
    """

    @staticmethod
    def _targets():
        import validate as v

        with v.RECONCILIATION_PATH.open(encoding="utf-8") as handle:
            return (yaml.safe_load(handle) or {}).get("targets") or []

    def test_every_target_names_the_edition_it_describes(self):
        for target in self._targets():
            assert target.get("source_file"), target["id"]

    def test_a_target_that_cannot_be_restored_says_why(self):
        for target in self._targets():
            if target.get("exact_check_restorable", True):
                continue
            note = target.get("stale_note") or ""
            assert len(note) > 80, (
                f"{target['id']} is marked unrestorable with no usable reason. "
                "The reason is what a reader gets instead of the advice to "
                "read the bulletin, so it has to say what happened."
            )

    def test_only_published_targets_are_marked_unrestorable(self):
        # A recomputation target is a pivot of a file. If the file is still
        # downloadable the pivot can be redone, so the idea does not apply and
        # the flag would only hide a target nobody has refreshed.
        for target in self._targets():
            if not target.get("exact_check_restorable", True):
                assert target.get("kind", "published") == "published", target["id"]

    def test_there_is_still_a_published_target(self):
        kinds = {t.get("kind", "published") for t in self._targets()}
        assert "published" in kinds


# ---------------------------------------------------------------------------
# The Ministry of Justice reconciliation gate
# ---------------------------------------------------------------------------

import validate  # noqa: E402
from validate import check_moj_reconciliation  # noqa: E402

REAL = {"provenance": "home_office_open_data"}


def moj_tables(rows=None):
    """Derived tables shaped as etl/transform.py writes them."""
    rows = rows or [
        {
            "period": "2026",
            "period_label": "year ending June 2026",
            "offence_set": "theft",
            "sex": "All",
            "measure": "immediate_custody",
            "value": 21804,
        }
    ]
    return {
        "moj_court_outcomes": {"rows": rows},
        "moj_prison_admissions": {"rows": []},
        "moj_prison_population": {"rows": []},
    }


def write_targets(tmp_path, monkeypatch, targets):
    path = tmp_path / "reconciliation_moj.yml"
    path.write_text(yaml.safe_dump({"targets": targets}), encoding="utf-8")
    monkeypatch.setattr(validate, "RECONCILIATION_MOJ_PATH", path)
    return path


def value_target(expected=21804, **overrides):
    target = {
        "id": "theft_immediate_custody_2026",
        "kind": "value",
        "table": "moj_court_outcomes",
        "select": {"offence_set": "theft", "sex": "All", "measure": "immediate_custody"},
        "period": "2026",
        "value": expected,
        "citation": "Ministry of Justice (2026) Criminal justice statistics quarterly.",
    }
    target.update(overrides)
    return target


class TestMojReconciliation:
    """This gate is the only check the readers ever get against a real file.

    gov.uk is unreachable from the build container, so these targets never run
    here. That is exactly why the gate itself has to be tested: a check that
    silently passes everything would read as assurance that the prison figures
    had been verified, when nothing had looked at them.
    """

    def test_a_figure_that_matches_passes(self, tmp_path, monkeypatch):
        write_targets(tmp_path, monkeypatch, [value_target()])
        report = Report()
        check_moj_reconciliation(moj_tables(), REAL, report)
        assert report.failures == []

    def test_a_figure_that_does_not_match_fails(self, tmp_path, monkeypatch):
        write_targets(tmp_path, monkeypatch, [value_target(expected=21000)])
        report = Report()
        check_moj_reconciliation(moj_tables(), REAL, report)
        assert len(report.failures) == 1
        detail = report.failures[0]["detail"]
        assert "21,804" in detail and "21,000" in detail

    def test_the_failure_names_the_publication_it_came_from(self, tmp_path, monkeypatch):
        write_targets(tmp_path, monkeypatch, [value_target(expected=1)])
        report = Report()
        check_moj_reconciliation(moj_tables(), REAL, report)
        assert "Criminal justice statistics quarterly" in report.failures[0]["detail"]

    def test_a_tolerance_is_honoured(self, tmp_path, monkeypatch):
        write_targets(
            tmp_path, monkeypatch, [value_target(expected=21800, tolerance=5)]
        )
        report = Report()
        check_moj_reconciliation(moj_tables(), REAL, report)
        assert report.failures == []

    def test_a_suppressed_figure_is_not_read_as_a_match_for_zero(
        self, tmp_path, monkeypatch
    ):
        write_targets(tmp_path, monkeypatch, [value_target(expected=0)])
        rows = moj_tables()["moj_court_outcomes"]["rows"]
        rows[0]["value"] = None
        report = Report()
        check_moj_reconciliation({"moj_court_outcomes": {"rows": rows}}, REAL, report)
        assert len(report.failures) == 1
        assert "suppressed" in report.failures[0]["detail"]

    def test_a_target_that_matches_no_row_fails(self, tmp_path, monkeypatch):
        write_targets(tmp_path, monkeypatch, [value_target(period="2099")])
        report = Report()
        check_moj_reconciliation(moj_tables(), REAL, report)
        assert "no derived row matched" in report.failures[0]["detail"]

    def test_an_ambiguous_selection_fails_rather_than_picking_one(
        self, tmp_path, monkeypatch
    ):
        rows = moj_tables()["moj_court_outcomes"]["rows"]
        rows.append(dict(rows[0], value=99))
        write_targets(tmp_path, monkeypatch, [value_target()])
        report = Report()
        check_moj_reconciliation({"moj_court_outcomes": {"rows": rows}}, REAL, report)
        assert "2 rows matched" in report.failures[0]["detail"]

    def test_a_split_whose_parts_do_not_come_to_the_whole_fails(
        self, tmp_path, monkeypatch
    ):
        rows = [
            {"period": "2026", "offence_set": "theft", "sex": sex, "value": value}
            for sex, value in (("Female", 10), ("Male", 20), ("All", 40))
        ]
        write_targets(
            tmp_path,
            monkeypatch,
            [
                {
                    "id": "theft_by_sex",
                    "kind": "split",
                    "table": "moj_court_outcomes",
                    "select": {"offence_set": "theft"},
                    "period": "2026",
                    "parts": {"Female": 10, "Male": 20},
                    "whole": 40,
                }
            ],
        )
        report = Report()
        check_moj_reconciliation({"moj_court_outcomes": {"rows": rows}}, REAL, report)
        assert any("come to 30" in item["detail"] for item in report.failures)

    def test_a_split_may_declare_that_its_parts_do_not_sum(self, tmp_path, monkeypatch):
        """Published sex splits omit the rows where sex is not known."""
        rows = [
            {"period": "2026", "offence_set": "theft", "sex": sex, "value": value}
            for sex, value in (("Female", 10), ("Male", 20), ("All", 40))
        ]
        write_targets(
            tmp_path,
            monkeypatch,
            [
                {
                    "id": "theft_by_sex",
                    "kind": "split",
                    "table": "moj_court_outcomes",
                    "select": {"offence_set": "theft"},
                    "period": "2026",
                    "parts": {"Female": 10, "Male": 20},
                    "whole": 40,
                    "parts_sum_to_whole": False,
                }
            ],
        )
        report = Report()
        check_moj_reconciliation({"moj_court_outcomes": {"rows": rows}}, REAL, report)
        assert report.failures == []

    def test_a_movement_with_the_wrong_change_fails(self, tmp_path, monkeypatch):
        rows = [
            {
                "period": period,
                "offence_set": "theft",
                "sex": "All",
                "measure": "immediate_custody",
                "value": value,
            }
            for period, value in (("2022", 100), ("2026", 150))
        ]
        write_targets(
            tmp_path,
            monkeypatch,
            [
                {
                    "id": "theft_custody_movement",
                    "kind": "movement",
                    "table": "moj_court_outcomes",
                    "select": {
                        "offence_set": "theft",
                        "sex": "All",
                        "measure": "immediate_custody",
                    },
                    "from_period": "2022",
                    "to_period": "2026",
                    "from_value": 100,
                    "to_value": 150,
                    "change": 40,
                    "change_pct": 40.0,
                }
            ],
        )
        report = Report()
        check_moj_reconciliation({"moj_court_outcomes": {"rows": rows}}, REAL, report)
        details = " ".join(item["detail"] for item in report.failures)
        assert "the change is +50" in details
        assert "50.0 per cent" in details

    def test_a_kind_this_check_does_not_know_fails(self, tmp_path, monkeypatch):
        write_targets(tmp_path, monkeypatch, [value_target(kind="trend")])
        report = Report()
        check_moj_reconciliation(moj_tables(), REAL, report)
        assert "not one this check knows" in report.failures[0]["detail"]

    def test_an_empty_target_file_fails_rather_than_passing_silently(
        self, tmp_path, monkeypatch
    ):
        write_targets(tmp_path, monkeypatch, [])
        report = Report()
        check_moj_reconciliation(moj_tables(), REAL, report)
        assert "records no targets" in report.failures[0]["detail"]

    def test_fixtures_are_never_compared_with_a_published_figure(
        self, tmp_path, monkeypatch
    ):
        """A fixture that satisfied a target would make the gate meaningless."""
        write_targets(tmp_path, monkeypatch, [value_target(expected=1)])
        report = Report()
        check_moj_reconciliation(moj_tables(), {"provenance": "fixture"}, report)
        assert report.failures == []
        assert "must never be made to satisfy a target" in report.notes[0]["detail"]

    def test_a_build_without_the_tables_says_so_rather_than_passing(
        self, tmp_path, monkeypatch
    ):
        write_targets(tmp_path, monkeypatch, [value_target()])
        report = Report()
        check_moj_reconciliation({}, REAL, report)
        assert report.failures == []
        assert "not in this build" in report.notes[0]["detail"]
