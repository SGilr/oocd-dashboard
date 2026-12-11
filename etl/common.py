"""Shared definitions for the out of court resolutions ETL.

Everything that the rest of the pipeline needs to agree on lives here: the
outcome type classification, the canonical force list, header normalisation and
the small helpers used by more than one script.

Nothing in this module reads the network or the filesystem.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
MANIFEST_PATH = DATA_DIR / "manifest.json"
ANNOTATIONS_PATH = REPO_ROOT / "etl" / "annotations.yml"

# Synthetic fixtures live in their own tree, which is gitignored in full, so
# invented numbers can never be committed into data/processed/ by accident.
FIXTURE_DATA_DIR = DATA_DIR / "fixture"


@dataclass(frozen=True)
class DataPaths:
    """The three paths every script needs, rooted at one data directory."""

    root: Path

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def processed(self) -> Path:
        return self.root / "processed"

    @property
    def manifest(self) -> Path:
        return self.root / "manifest.json"

    @property
    def is_fixture(self) -> bool:
        return self.root.resolve() == FIXTURE_DATA_DIR.resolve()


def resolve_data_root(value: str | Path | None) -> DataPaths:
    """Turn a --data-root argument into the paths the scripts use.

    Accepts the word 'fixture' as a shorthand for the fixture tree.
    """
    if value is None:
        return DataPaths(DATA_DIR)
    if str(value) == "fixture":
        return DataPaths(FIXTURE_DATA_DIR)
    return DataPaths(Path(value))

# ---------------------------------------------------------------------------
# Outcome classification
# ---------------------------------------------------------------------------
# Source: Home Office, police recorded crime and outcomes open data tables user
# guide, and the crime outcomes technical annex. Recorded in
# docs/METHODOLOGY.md with the citation.

OUTCOME_LABELS: dict[int, str] = {
    0: "Not yet assigned an outcome",
    1: "Charged or summonsed",
    2: "Caution, youths",
    3: "Caution, adults",
    4: "Taken into consideration",
    5: "Offender died",
    6: "Penalty notices for disorder",
    7: "Cannabis or khat warning",
    8: "Community resolution",
    9: "Not in the public interest, Crown Prosecution Service",
    10: "Not in the public interest, police",
    11: "Prosecution prevented, suspect under age",
    12: "Prosecution prevented, suspect too ill",
    13: "Prosecution prevented, victim or key witness dead or too ill",
    14: "Evidential difficulties, suspect not identified, victim does not support further action",
    15: "Evidential difficulties, suspect identified, victim supports action",
    16: "Evidential difficulties, suspect identified, victim does not support further action",
    17: "Prosecution time limit expired",
    18: "Investigation complete, no suspect identified",
    19: "National Fraud Intelligence Bureau, fraud case",
    20: "Responsibility for further investigation transferred to another body",
    21: "Further investigation to support formal action not in the public interest, police decision",
    22: "Diversionary, educational or intervention activity",
    23: "Child deferred prosecution",
    24: "Adult deferred prosecution",
}

# Outcome types added to the counting rules part way through the series, with
# the first financial year in which they can carry a count. A count in an
# earlier year means a column has been misread, and stops the build.
#
# Outcomes 23 and 24 are set to 2024/25 because that is where the published
# tables first carry counts for them. The Official crime recording rules for
# front line officers and staff 2026/27, April update, p. 25, introduce the two
# codes with effect from April 2026, so the data precedes the rule. That gap is
# real and is recorded as a note on the site rather than suppressed: the Home
# Office republished the outcomes files for the years to March 2024, 2025 and
# 2026 on 22 October 2026, adding both codes across the whole cross product,
# with counts from 2024/25. Setting the constraint to 2026/27 would reject what
# the Home Office actually publishes.
OUTCOME_FIRST_YEAR: dict[int, str] = {
    23: "2024/25",
    24: "2024/25",
}

# Outcome type 0 is not an outcome. It counts offences that have not yet been
# assigned one, and it is present in the published tables as a row like any
# other. It must never enter a total: including it in all assigned outcomes
# would put offences with no decision into the denominator of a measure about
# decisions. Confirmed present in the year ending March 2026 file, 32,384 rows.
NOT_ASSIGNED_TYPE = 0

# Types that must appear in the data, because the classification depends on
# them. A type outside this set can legitimately be absent from a year: the
# year ending March 2026 file carries no type 19, for instance. Outcomes 23 and
# 24 are not essential: the counting rules introduce them in 2026/27, so a year
# can legitimately carry no count under either, whatever OUTCOME_FIRST_YEAR
# allows.
ESSENTIAL_TYPES: tuple[int, ...] = (1, 2, 3, 6, 7, 8, 22)

# The out of court resolution types. Outcome 4, taken into consideration, is
# deliberately absent: it is an admission recorded alongside a prosecution, not
# a resolution made instead of one. Outcomes 23 and 24, child and adult
# deferred prosecution, are included because they take over deferred
# prosecutions that were recorded under outcome 22 until March 2026. Leaving
# them out would make every force that runs a deferred prosecution scheme
# appear to cut its out of court resolutions in April 2026.
OOCD_TYPES: tuple[int, ...] = (2, 3, 6, 7, 8, 22, 23, 24)

# The comparator: the case went to court.
CHARGE_TYPES: tuple[int, ...] = (1,)

# A positive outcome is one where somebody was held to account, by a charge or
# by an out of court resolution.
POSITIVE_TYPES: tuple[int, ...] = tuple(sorted(CHARGE_TYPES + OOCD_TYPES))

# Short labels used on charts, where the full label will not fit.
OOCD_SHORT_LABELS: dict[int, str] = {
    2: "Caution, youths",
    3: "Caution, adults",
    6: "Penalty notice",
    7: "Cannabis warning",
    8: "Community resolution",
    22: "Outcome 22",
    23: "Outcome 23",
    24: "Outcome 24",
}


def classify_outcome(outcome_type: int) -> str:
    """Return one of 'oocd', 'charge' or 'other' for an outcome type."""
    if outcome_type in OOCD_TYPES:
        return "oocd"
    if outcome_type in CHARGE_TYPES:
        return "charge"
    return "other"


# ---------------------------------------------------------------------------
# Count bases
# ---------------------------------------------------------------------------
# The two count columns are not interchangeable. Outcomes attributed to crimes
# recorded in the quarter undercount recent quarters because investigations are
# still open, so the closed basis is the default for describing decision
# behaviour. See docs/METHODOLOGY.md.

BASIS_CLOSED = "closed"
BASIS_RECORDED = "recorded"
COUNT_BASES: tuple[str, str] = (BASIS_CLOSED, BASIS_RECORDED)
DEFAULT_BASIS = BASIS_CLOSED

BASIS_LABELS: dict[str, str] = {
    BASIS_CLOSED: "Outcomes for investigations closed in the quarter",
    BASIS_RECORDED: "Outcomes for offences recorded in the quarter",
}


# ---------------------------------------------------------------------------
# Forces
# ---------------------------------------------------------------------------

TERRITORIAL_FORCES: tuple[str, ...] = (
    "Avon and Somerset",
    "Bedfordshire",
    "Cambridgeshire",
    "Cheshire",
    "City of London",
    "Cleveland",
    "Cumbria",
    "Derbyshire",
    "Devon and Cornwall",
    "Dorset",
    "Durham",
    "Dyfed-Powys",
    "Essex",
    "Gloucestershire",
    "Greater Manchester",
    "Gwent",
    "Hampshire",
    "Hertfordshire",
    "Humberside",
    "Kent",
    "Lancashire",
    "Leicestershire",
    "Lincolnshire",
    "Merseyside",
    "Metropolitan Police",
    "Norfolk",
    "North Wales",
    "North Yorkshire",
    "Northamptonshire",
    "Northumbria",
    "Nottinghamshire",
    "South Wales",
    "South Yorkshire",
    "Staffordshire",
    "Suffolk",
    "Surrey",
    "Sussex",
    "Thames Valley",
    "Warwickshire",
    "West Mercia",
    "West Midlands",
    "West Yorkshire",
    "Wiltshire",
)

BTP = "British Transport Police"

CANONICAL_FORCES: tuple[str, ...] = TERRITORIAL_FORCES + (BTP,)

# Forces excluded from per capita and per recorded crime comparison by default,
# because the denominator does not mean the same thing for them. British
# Transport Police polices the railway network and has no resident population.
NO_POPULATION_FORCES: frozenset[str] = frozenset({BTP})

# Names that appear in the published files but are not the canonical form. The
# key is the normalised published name, the value is the canonical name.
FORCE_ALIASES: dict[str, str] = {
    "metropolitan police service": "Metropolitan Police",
    "metropolitan": "Metropolitan Police",
    "london, city of": "City of London",
    "city of london police": "City of London",
    "hampshire and isle of wight": "Hampshire",
    "devon & cornwall": "Devon and Cornwall",
    "avon & somerset": "Avon and Somerset",
    "dyfed powys": "Dyfed-Powys",
    "dyfed-powys police": "Dyfed-Powys",
    "british transport police (btp)": BTP,
    "btp": BTP,
    "action fraud": "Action Fraud",
    "cifas": "Cifas",
    "financial fraud action uk": "Financial Fraud UK",
    "uk finance": "Financial Fraud UK",
}

# Rows carrying these names are central fraud reporting bodies, not police
# forces. They appear in the force area tables and must be handled explicitly
# rather than counted as a 45th force.
CENTRAL_FRAUD_BODIES: frozenset[str] = frozenset(
    {"Action Fraud", "Cifas", "Financial Fraud UK"}
)


def canonical_force(name: str) -> str | None:
    """Map a published force name to its canonical form.

    Returns None when the name is not recognised, so callers can decide whether
    to fail or to report. Never guesses.
    """
    if name is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(name)).strip()
    if not cleaned:
        return None

    # Try the name as published first, then with a trailing force word removed.
    # The order matters: British Transport Police ends in "Police" but is the
    # canonical name, so stripping first would lose it.
    candidates = [cleaned]
    stripped = re.sub(
        r"\s+(Police(\s+Service)?|Constabulary)$", "", cleaned, flags=re.IGNORECASE
    ).strip()
    if stripped and stripped != cleaned:
        candidates.append(stripped)

    for candidate in candidates:
        lowered = candidate.lower()
        for canonical in CANONICAL_FORCES:
            if lowered == canonical.lower():
                return canonical
        for body in CENTRAL_FRAUD_BODIES:
            if lowered == body.lower():
                return body
        if lowered in FORCE_ALIASES:
            return FORCE_ALIASES[lowered]
    return None


def force_slug(name: str) -> str:
    """Return the URL slug for a force, for example 'avon-and-somerset'."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    return slug


# ---------------------------------------------------------------------------
# Financial years and quarters
# ---------------------------------------------------------------------------

FINANCIAL_YEAR_RE = re.compile(r"(20\d{2})\s*[/–—-]\s*(\d{2}|20\d{2})")


def normalise_financial_year(value: object) -> str | None:
    """Return a financial year as '2014/15', or None if it cannot be read."""
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    match = FINANCIAL_YEAR_RE.search(text)
    if not match:
        return None
    start = int(match.group(1))
    end_raw = match.group(2)
    end = int(end_raw) if len(end_raw) == 4 else 2000 + int(end_raw)
    if end != start + 1:
        return None
    return f"{start}/{end % 100:02d}"


def financial_year_start(financial_year: str) -> int:
    """Return the calendar year a financial year label starts in."""
    return int(financial_year.split("/")[0])


def normalise_quarter(value: object) -> int | None:
    """Return a financial quarter as an integer 1 to 4, or None."""
    if value is None:
        return None
    text = str(value).strip()
    match = re.search(r"([1-4])", text)
    if not match:
        return None
    return int(match.group(1))


def quarter_key(financial_year: str, quarter: int) -> str:
    """Return a sortable quarter key, for example '2014/15 Q1'."""
    return f"{financial_year} Q{quarter}"


# ---------------------------------------------------------------------------
# Header introspection
# ---------------------------------------------------------------------------
# Column headers vary between years, so nothing is positional and nothing is
# assumed. Each field lists the normalised header forms that have been seen or
# are plausible. An unmapped header is an error, never a silent drop.


def normalise_header(value: object) -> str:
    """Reduce a header cell to a comparable key."""
    text = unicodedata.normalize("NFKD", str(value if value is not None else ""))
    text = text.replace(" ", " ")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "financial_year": (
        "financial year",
        "fin year",
        "year",
        "financial year of recording",
    ),
    "financial_quarter": (
        "financial quarter",
        "fin quarter",
        "quarter",
        "financial quarter of recording",
    ),
    "force_name": (
        "force name",
        "force",
        "police force area",
        "pfa",
        "force area",
        "police force",
    ),
    "offence_code": ("offence code", "offence code number", "code"),
    "offence_description": ("offence description", "offence", "offence desc"),
    "offence_group": ("offence group", "group"),
    "offence_subgroup": ("offence subgroup", "subgroup", "offence sub group"),
    "offence_code_expired": (
        "offence code expired",
        "offence code expired flag",
        "expired",
        "offence code expired indicator",
    ),
    "outcome_description": ("outcome description", "outcome desc", "outcome"),
    "outcome_group": ("outcome group", "outcome type group"),
    "outcome_type": ("outcome type", "outcome type code", "outcome code"),
    "count_recorded": (
        "number of outcomes for offences that were recorded in the quarter",
        "outcomes for offences that were recorded in the quarter",
        "outcomes recorded in the quarter",
        "number of outcomes recorded in quarter",
        "outcomes for offences recorded in the quarter",
    ),
    "count_closed": (
        "number of outcomes for investigations that were closed in the quarter",
        "outcomes for investigations that were closed in the quarter",
        "outcomes for investigations closed in the quarter",
        "outcomes closed in the quarter",
        "number of outcomes closed in quarter",
    ),
    # Present in the police force area crime tables rather than the outcomes
    # tables, used for the recorded crime denominator.
    "recorded_crime_count": (
        "number of offences",
        "offences",
        "count",
        "number of recorded offences",
        "rolling year total number of offences",
    ),
}

REQUIRED_OUTCOME_FIELDS: tuple[str, ...] = (
    "financial_year",
    "financial_quarter",
    "force_name",
    "offence_code",
    "outcome_type",
    "count_recorded",
    "count_closed",
)


class HeaderMappingError(RuntimeError):
    """Raised when a header cannot be mapped. Never swallowed."""


@dataclass(frozen=True)
class HeaderMap:
    """The mapping from a workbook's headers to the fields the ETL uses."""

    by_field: dict[str, str]
    unmapped: tuple[str, ...]

    def column(self, field: str) -> str | None:
        return self.by_field.get(field)


def build_header_map(
    headers: list[object],
    required: tuple[str, ...] = REQUIRED_OUTCOME_FIELDS,
    allow_unmapped: bool = False,
) -> HeaderMap:
    """Map a list of raw header cells onto ETL field names.

    Raises HeaderMappingError when a required field is missing, when two
    headers claim the same field, or when a header cannot be mapped at all and
    allow_unmapped is False.
    """
    lookup: dict[str, str] = {}
    for field, synonyms in HEADER_SYNONYMS.items():
        for synonym in synonyms:
            lookup[normalise_header(synonym)] = field

    by_field: dict[str, str] = {}
    unmapped: list[str] = []
    collisions: list[str] = []

    for raw in headers:
        raw_text = str(raw) if raw is not None else ""
        key = normalise_header(raw_text)
        if not key:
            continue
        field = lookup.get(key)
        if field is None:
            unmapped.append(raw_text)
            continue
        if field in by_field:
            collisions.append(f"{field}: '{by_field[field]}' and '{raw_text}'")
            continue
        by_field[field] = raw_text

    if collisions:
        raise HeaderMappingError(
            "Two headers map to the same field, which would silently drop a "
            "column: " + "; ".join(collisions)
        )

    missing = [field for field in required if field not in by_field]
    if missing:
        raise HeaderMappingError(
            "Required fields have no matching header: "
            + ", ".join(missing)
            + ". Headers seen: "
            + ", ".join(str(h) for h in headers)
            + ". Add the published header to HEADER_SYNONYMS in etl/common.py."
        )

    if unmapped and not allow_unmapped:
        raise HeaderMappingError(
            "Headers could not be mapped and would be dropped silently: "
            + ", ".join(repr(h) for h in unmapped)
            + ". Add each to HEADER_SYNONYMS in etl/common.py, or pass "
            "allow_unmapped after confirming they carry nothing the ETL needs."
        )

    return HeaderMap(by_field=by_field, unmapped=tuple(unmapped))


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------


NOT_APPLICABLE_MARKERS = frozenset(
    {"", ":", "-", "--", "..", "...", "*", "na", "n/a", "n.a.", "nil", "none"}
)

# Catches the marker followed by an explanation, such as
# "N/A - Offence code expired".
NOT_APPLICABLE_RE = re.compile(r"^(n/?\.?a\.?|not\s+(applicable|available))\b")

# "N/A - data not provided" is a different thing from "not applicable". The
# count is missing because a force did not supply it, not because the concept
# does not apply. It still has to read as zero for the arithmetic to work, but
# a force year carrying it is understated, and that must be visible rather than
# absorbed. 45,220 rows carry it across the twelve years to March 2026.
NOT_PROVIDED_RE = re.compile(r"not\s+provided", re.IGNORECASE)


def is_not_provided(value: object) -> bool:
    """True when a count cell says the force did not supply the data."""
    return value is not None and bool(NOT_PROVIDED_RE.search(str(value)))


def to_int(value: object) -> int:
    """Read a count cell as an integer. Blank and ':' mean zero, not missing."""
    if value is None:
        return 0
    if isinstance(value, bool):
        raise ValueError(f"Refusing to read a boolean as a count: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value != int(value):
            raise ValueError(f"Count is not a whole number: {value!r}")
        return int(value)
    text = str(value).strip().replace(",", "")

    # The published files mark "does not apply" several ways, and the form
    # varies by year: a bare "NA" in the year ending March 2015, "N/A" against
    # outcome type 0 in 2026, and "N/A - Offence code expired" in the recorded
    # column against retired codes. All mean the count does not apply, which is
    # zero here. Anything else that is not a number is an error and must not be
    # quietly read as zero.
    lowered = text.lower()
    if lowered in NOT_APPLICABLE_MARKERS:
        return 0
    if NOT_APPLICABLE_RE.match(lowered):
        return 0
    try:
        return int(float(text))
    except ValueError as error:
        raise ValueError(
            f"Cannot read {text!r} as a count. If this is a new not applicable "
            "marker, add it to NOT_APPLICABLE_MARKERS in etl/common.py rather "
            "than letting it become a zero."
        ) from error


def text_of(value: object, default: str = "") -> str:
    """Read a cell as text, treating only None and blank as absent.

    Written because `str(cell or "")` silently turns an integer zero into an
    empty string, zero being falsy. Outcome type 0 is a real value in the
    published tables, and that idiom made 32,384 rows of it disappear without
    a word.
    """
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def truthy_flag(value: object) -> bool:
    """Read the offence code expired flag.

    The published files mark an expired code with a lower case 'x' and leave the
    cell empty otherwise. Other plausible markers are accepted so a change of
    convention does not silently read every code as current.
    """
    if value is None:
        return False
    return str(value).strip().lower() in {"x", "yes", "y", "true", "1", "expired"}


def write_json(path: Path, payload: object) -> None:
    """Write JSON with stable key order and a trailing newline, so it diffs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, sort_keys=True, ensure_ascii=False)
        handle.write("\n")


def read_json(path: Path) -> object:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json_compact(path: Path, payload: object) -> None:
    """Write JSON with no whitespace, for files the site loads at build time.

    The diffable artefact for these tables is the matching CSV, which changes
    one line per changed record.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, separators=(",", ":"), ensure_ascii=False)
        handle.write("\n")


# ---------------------------------------------------------------------------
# Offence subgroups
# ---------------------------------------------------------------------------

SUBGROUP_REGISTRY_PATH = Path(__file__).resolve().parent / "offence_subgroups.yml"


class UnknownSubgroupError(ValueError):
    """An offence group and subgroup pair the registry does not list."""


def subgroup_key(value: object) -> str:
    """The lookup form of an offence group or subgroup name.

    Case and runs of whitespace are not meaning. "Shoplifting" and
    "Shoplifting " are one subgroup published twice, and listing both in the
    registry would tell a reader nothing. Anything beyond case and spacing is
    a different name and has to be mapped by hand, which is the point of the
    registry.
    """
    return re.sub(r"\s+", " ", text_of(value)).strip().casefold()


def load_subgroup_registry(path: Path | None = None) -> dict:
    """Read etl/offence_subgroups.yml.

    Returns the version, the review date, and labels keyed by
    (offence group, offence subgroup) in lookup form. Several published
    spellings may carry the same label, which merges them into one row.
    """
    import yaml

    source = path or SUBGROUP_REGISTRY_PATH
    with source.open(encoding="utf-8") as handle:
        document = yaml.safe_load(handle) or {}

    groups = document.get("groups") or {}
    if not isinstance(groups, dict) or not groups:
        raise ValueError(f"{source} lists no offence groups")

    labels: dict[tuple[str, str], str] = {}
    for group, subgroups in groups.items():
        if not isinstance(subgroups, dict) or not subgroups:
            raise ValueError(f"{source}: offence group {group!r} lists no subgroups")
        for published, label in subgroups.items():
            if not label:
                raise ValueError(
                    f"{source}: {group!r} / {published!r} has no label. A pair "
                    "with no label would leave its counts in no row at all."
                )
            key = (subgroup_key(group), subgroup_key(published))
            existing = labels.get(key)
            if existing is not None and existing != label:
                raise ValueError(
                    f"{source}: {group!r} / {published!r} is listed twice, as "
                    f"{existing!r} and {label!r}."
                )
            labels[key] = str(label)

    return {
        "version": document.get("version"),
        "last_reviewed": str(document.get("last_reviewed", "")),
        "labels": labels,
    }
