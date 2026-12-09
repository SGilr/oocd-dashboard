"""The refresh must not cry wolf.

Every run rewrites the retrieval and generation timestamps whether or not a
figure moved, and on a runner that is guaranteed, because data/raw/ is
gitignored so nothing is ever resumed. Comparing bytes opened a pull request on
every refresh. A reviewer who learns these are usually noise is being trained to
wave through the one that is not.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from refresh_changed import differs, strip_volatile  # noqa: E402


class TestStripVolatile:
    def test_removes_timestamps_at_the_top(self):
        assert strip_volatile({"generated_at": "x", "rows": 1}) == {"rows": 1}

    def test_removes_timestamps_nested(self):
        before = {"meta": {"generated_at": "x", "provenance": "p"}, "rows": [{"a": 1}]}
        assert strip_volatile(before) == {"meta": {"provenance": "p"}, "rows": [{"a": 1}]}

    def test_removes_timestamps_inside_lists(self):
        before = {"files": [{"retrieved_at": "x", "sha256": "abc"}]}
        assert strip_volatile(before) == {"files": [{"sha256": "abc"}]}

    def test_leaves_everything_else_alone(self):
        before = {"rows": [{"fy": "2025/26", "closed_all_t1": 550331}]}
        assert strip_volatile(before) == before


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A git repository with one committed JSON file."""
    import refresh_changed

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "data").mkdir()
    path = tmp_path / "data" / "national_year.json"
    path.write_text(json.dumps({
        "meta": {"generated_at": "2026-12-09T13:00:00+00:00", "provenance": "home_office_open_data"},
        "rows": [{"fy": "2025/26", "closed_all_t1": 550331}],
    }))
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "seed"], cwd=tmp_path, check=True)
    monkeypatch.setattr(refresh_changed, "REPO_ROOT", tmp_path)
    return tmp_path, path


class TestDiffers:
    def test_an_untouched_file_has_not_changed(self, repo):
        _, path = repo
        assert differs("data/national_year.json") is False

    def test_a_new_timestamp_alone_is_not_a_change(self, repo):
        # This is exactly what opened a pull request on every refresh.
        _, path = repo
        payload = json.loads(path.read_text())
        payload["meta"]["generated_at"] = "2026-12-09T15:15:39+00:00"
        path.write_text(json.dumps(payload))
        assert differs("data/national_year.json") is False

    def test_a_moved_figure_is_a_change(self, repo):
        _, path = repo
        payload = json.loads(path.read_text())
        payload["rows"][0]["closed_all_t1"] += 1
        path.write_text(json.dumps(payload))
        assert differs("data/national_year.json") is True

    def test_a_moved_figure_is_a_change_even_with_a_new_timestamp(self, repo):
        _, path = repo
        payload = json.loads(path.read_text())
        payload["meta"]["generated_at"] = "2026-12-09T15:15:39+00:00"
        payload["rows"][0]["closed_all_t1"] += 1
        path.write_text(json.dumps(payload))
        assert differs("data/national_year.json") is True

    def test_reformatting_alone_is_not_a_change(self, repo):
        # Indentation is not a figure.
        _, path = repo
        path.write_text(json.dumps(json.loads(path.read_text()), indent=4))
        assert differs("data/national_year.json") is False

    def test_a_deleted_file_is_a_change(self, repo):
        _, path = repo
        path.unlink()
        assert differs("data/national_year.json") is True

    def test_a_non_json_file_is_compared_byte_for_byte(self, repo):
        root, _ = repo
        csv = root / "data" / "national_year.csv"
        csv.write_text("fy,closed_all_t1\n2025/26,550331\n")
        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "csv"], cwd=root, check=True)
        assert differs("data/national_year.csv") is False
        csv.write_text("fy,closed_all_t1\n2025/26,550332\n")
        assert differs("data/national_year.csv") is True

    def test_unreadable_json_counts_as_changed(self, repo):
        # Better to open a pull request than to pass over a corrupt table.
        _, path = repo
        path.write_text("{not json")
        assert differs("data/national_year.json") is True
