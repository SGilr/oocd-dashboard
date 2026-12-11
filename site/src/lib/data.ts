/**
 * Build time access to the derived tables.
 *
 * Everything is read from site/public/data, which scripts/stage-data.mjs fills
 * before the build. Nothing here runs in the browser and nothing fetches.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

const DATA_DIR = join(process.cwd(), "public", "data");

function load<T>(name: string): T {
  return JSON.parse(readFileSync(join(DATA_DIR, name), "utf8")) as T;
}

export type Basis = "closed" | "recorded";
export type FraudVariant = "all" | "ex_fraud";

/**
 * The out of court resolution types. Outcomes 23 and 24, child and adult
 * deferred prosecution, exist from April 2026 and take over deferred
 * prosecutions previously recorded under outcome 22. Charts draw 22, 23 and 24
 * together as one series (see palette.ts) so the series runs on across the
 * change; tables and downloads keep them separate.
 */
export const OOCD_TYPES = [8, 22, 23, 24, 3, 2, 6, 7] as const;
export type OocdType = (typeof OOCD_TYPES)[number];

/**
 * Small counts written out, so prose can agree with a list in code.
 *
 * The site read "six resolution types" on five pages for months after outcomes
 * 23 and 24 joined the totals, because the count was typed into the sentence
 * rather than taken from the list. Anything that tells a reader how many types
 * a figure counts now derives the word, and a type added to OOCD_TYPES moves
 * the prose with it.
 */
const COUNT_WORDS = [
  "no",
  "one",
  "two",
  "three",
  "four",
  "five",
  "six",
  "seven",
  "eight",
  "nine",
  "ten",
];

export const inWords = (count: number): string =>
  COUNT_WORDS[count] ?? count.toLocaleString("en-GB");

/** "22, 23 and 24", for a sentence that has to name the types themselves. */
export const listInWords = (values: readonly number[]): string => {
  if (values.length === 0) return "none";
  if (values.length === 1) return String(values[0]);
  return `${values.slice(0, -1).join(", ")} and ${values[values.length - 1]}`;
};

/** How many out of court types a total on this site counts, in words. */
export const OOCD_TYPE_COUNT_WORD = inWords(OOCD_TYPES.length);

export const OUTCOME_SHORT_LABELS: Record<number, string> = {
  0: "Not yet assigned an outcome",
  1: "Charge or summons",
  2: "Caution, youths",
  3: "Caution, adults",
  6: "Penalty notice for disorder",
  7: "Cannabis or khat warning",
  8: "Community resolution",
  22: "Outcome 22, diversionary activity",
  23: "Outcome 23, child deferred prosecution",
  24: "Outcome 24, adult deferred prosecution",
};

export const BASIS_LABELS: Record<Basis, string> = {
  closed: "Outcomes for investigations closed in the quarter",
  recorded: "Outcomes for offences recorded in the quarter",
};

export const BASIS_SHORT: Record<Basis, string> = {
  closed: "Investigations closed",
  recorded: "Offences recorded",
};

export interface CountRow {
  force?: string;
  slug?: string;
  fy: string;
  q?: number;
  [column: string]: string | number | undefined;
}

interface Table<T> {
  meta: Record<string, unknown>;
  rows: T[];
}

export interface OffenceRow {
  force: string;
  slug: string;
  fy: string;
  offence_group: string;
  closed_oocd: number;
  closed_charge: number;
  recorded_oocd: number;
  recorded_charge: number;
}

/**
 * One offence subgroup inside one offence group, for one force and year.
 *
 * The group table carries no fraud variant and this one does, because the
 * subgroup table was added later and follows force_year's naming. A row where
 * every count is zero is not written at all, so the table is sparse: read a
 * missing row as zero, which is what it is.
 */
export interface OffenceSubgroupRow {
  force: string;
  slug: string;
  fy: string;
  offence_group: string;
  offence_subgroup: string;
  closed_all_oocd: number;
  closed_all_charge: number;
  closed_ex_fraud_oocd: number;
  closed_ex_fraud_charge: number;
  recorded_all_oocd: number;
  recorded_all_charge: number;
  recorded_ex_fraud_oocd: number;
  recorded_ex_fraud_charge: number;
}

export interface DenominatorRow {
  force: string;
  slug: string;
  fy: string;
  recorded_crime: number;
}

export interface BuildInfo {
  provenance: string;
  isFixture: boolean;
  dataRoot: string;
  manifestGeneratedAt: string | null;
  landingPage: string | null;
  attribution: string | null;
  builtAt: string;
  downloads: { name: string; bytes: number; sha256: string }[];
}

export const buildInfo = load<BuildInfo>("build-info.json");
export const manifest = load<Record<string, any>>("manifest.json");

export const forceYear = load<Table<CountRow>>("force_year.json");
export const forceQuarter = load<Table<CountRow>>("force_quarter.json");
export const nationalYear = load<Table<CountRow>>("national_year.json");

/**
 * True once the published data carries any count under outcome 23 or 24. Until
 * then the combined series is labelled as outcome 22 alone, which is what it
 * contains; afterwards the label names all three types.
 */
export const DEFERRED_OUTCOMES_PRESENT: boolean = nationalYear.rows.some((row) =>
  Object.entries(row).some(
    ([key, cell]) => /_t2[34]$/.test(key) && typeof cell === "number" && cell !== 0
  )
);
export const nationalQuarter = load<Table<CountRow>>("national_quarter.json");
export const forceOffenceYear = load<Table<OffenceRow>>("force_offence_year.json");
export const forceOffenceSubgroupYear = load<Table<OffenceSubgroupRow>>(
  "force_offence_subgroup_year.json"
);
export const denominators = load<Table<DenominatorRow>>("denominators.json");
export const coverage = load<Record<string, any>>("coverage.json");

export const financialYears: string[] = (forceYear.meta.financial_years as string[]) ?? [];
export const latestYear: string = financialYears[financialYears.length - 1];
export const defaultBasis: Basis = ((forceYear.meta.default_basis as Basis) ?? "closed");

export const forces: { name: string; slug: string }[] = Array.from(
  new Map(forceYear.rows.map((row) => [row.slug as string, { name: row.force as string, slug: row.slug as string }])).values()
).sort((a, b) => a.name.localeCompare(b.name, "en-GB"));

/**
 * Forces with no published recorded crime figure for the latest year, so no
 * rate can be computed for them. Read from the data rather than named: British
 * Transport Police was listed here by hand until the force area tables
 * republished on 22 October 2026 restored its recorded crime for every year.
 */
export const NO_DENOMINATOR_FORCES = new Set(
  forces
    .filter(
      (force) =>
        !denominators.rows.some(
          (row) => row.force === force.name && row.fy === latestYear && row.recorded_crime > 0
        )
    )
    .map((force) => force.name)
);

export function column(basis: Basis, variant: FraudVariant, name: string): string {
  return `${basis}_${variant}_${name}`;
}

export function value(row: CountRow, basis: Basis, variant: FraudVariant, name: string): number {
  return (row[column(basis, variant, name)] as number) ?? 0;
}

/** Sum several outcome types, for a series that draws more than one. */
export function seriesValue(
  row: CountRow,
  basis: Basis,
  variant: FraudVariant,
  members: readonly number[]
): number {
  let total = 0;
  for (const type of members) total += value(row, basis, variant, `t${type}`);
  return total;
}

/** Sum the selected resolution types, so the resolution subset control works. */
export function oocdSum(
  row: CountRow,
  basis: Basis,
  variant: FraudVariant,
  types: readonly number[] = OOCD_TYPES
): number {
  let total = 0;
  for (const type of types) total += value(row, basis, variant, `t${type}`);
  return total;
}

export function quarterIndex(fy: string, q: number): number {
  return Number(fy.slice(0, 4)) * 4 + (q - 1);
}

/** A date used only to place a quarter on a time axis, at its mid point. */
export function quarterDate(fy: string, q: number): Date {
  const startYear = Number(fy.slice(0, 4));
  const month = 3 + (q - 1) * 3 + 1;
  return new Date(Date.UTC(startYear + (month > 11 ? 1 : 0), month % 12, 15));
}

export function recordedCrime(slug: string, fy: string): number | null {
  const row = denominators.rows.find((entry) => entry.slug === slug && entry.fy === fy);
  return row ? row.recorded_crime : null;
}
