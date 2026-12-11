#!/usr/bin/env python3
"""Decide whether a refresh actually found anything.

Every refresh rewrites the retrieval timestamps in the manifest and the
generation timestamps in the derived tables, whether or not a single figure
moved. On a runner that is guaranteed: `data/raw/` is gitignored, so the
checkout is always empty, the resume by checksum in fetch.py never engages, and
every file is downloaded afresh.

Comparing file bytes therefore reports a change on every run. That is worse
than useless. The quarterly refresh exists so a person reads a pull request
before the figures move, and a reviewer who learns that these are usually noise
is being trained to wave through the one that is not.

So the comparison ignores the timestamps and looks at the substance: the
counts, the checksums of the source files, and the notes. Exits nothing, prints
`changed=true` or `changed=false` on stdout for the workflow to read, and an
account of what moved on stderr.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Written fresh on every run and carrying no information about the figures.
# A difference in one of these alone is not a change.
VOLATILE_KEYS = frozenset(
    {"generated_at", "retrieved_at", "manifest_generated_at", "builtAt"}
)

# Everything a refresh may legitimately alter, and that is worth opening a pull
# request for.
#
# data/validation-report.json is deliberately not here, although the refresh
# regenerates it and the workflow commits it. The report is a description of the
# data, so on its own it is never a reason to ask for a review: it would open a
# pull request on a run where nothing was published, which is exactly the noise
# this script exists to stop. It rides along in the workflow's add-paths
# instead, so it is reviewed with the figures it describes. Its only field that
# differs between two runs of the same data is generated_at, which
# strip_volatile removes, so adding it here would not immediately break
# anything; it would simply make the report able to speak for the data, and it
# cannot.
WATCHED = (
    "data/manifest.json",
    "data/processed",
    "etl/annotations.yml",
)

# Regenerated and committed by the refresh, but never grounds for a pull
# request. Named so the rule is testable rather than a matter of remembering.
PASSENGERS = ("data/validation-report.json",)


def strip_volatile(value):
    """Remove the timestamp keys, at any depth."""
    if isinstance(value, dict):
        return {
            key: strip_volatile(item)
            for key, item in value.items()
            if key not in VOLATILE_KEYS
        }
    if isinstance(value, list):
        return [strip_volatile(item) for item in value]
    return value


def committed(path: str) -> bytes | None:
    """The file as HEAD has it, or None when HEAD does not have it."""
    result = subprocess.run(
        ["git", "show", f"HEAD:{path}"],
        cwd=REPO_ROOT,
        capture_output=True,
    )
    return result.stdout if result.returncode == 0 else None


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "--", *WATCHED],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def differs(path: str) -> bool:
    """True when the working copy differs from HEAD in substance."""
    working_path = REPO_ROOT / path
    before = committed(path)
    after = working_path.read_bytes() if working_path.exists() else None

    if before == after:
        return False
    if before is None or after is None:
        return True

    if path.endswith(".json"):
        try:
            return strip_volatile(json.loads(before)) != strip_volatile(json.loads(after))
        except json.JSONDecodeError:
            return True
    return True


def main() -> int:
    moved = [path for path in tracked_files() if differs(path)]
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "--", *WATCHED],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    moved.extend(untracked)

    changed = bool(moved)
    print(f"changed={'true' if changed else 'false'}")

    if changed:
        print(f"{len(moved)} file(s) changed in substance:", file=sys.stderr)
        for path in sorted(moved):
            print(f"  {path}", file=sys.stderr)
    else:
        print(
            "Nothing changed. The retrieval and generation timestamps are newer, "
            "as they are on every run, but no count, checksum or note moved.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
