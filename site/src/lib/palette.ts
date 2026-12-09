/**
 * The categorical palette for the six resolution types, and the textures that
 * carry the same identity when colour is not available.
 *
 * The hues were validated for colour vision deficiency separation, chroma and
 * lightness band against both the light and the dark chart surface. Three of
 * the light steps sit below 3:1 contrast against the light surface, so every
 * chart that uses them also carries a legend, direct labels where they fit, and
 * a data table, rather than relying on colour alone.
 *
 * Greyscale is handled by texture, not by lightness. Six hues cannot be spread
 * across six distinguishable greys and still stay inside the lightness band the
 * palette needs, so each resolution type carries a distinct SVG pattern as well
 * as a hue. Printed in greyscale, or read by anyone who cannot separate the
 * hues, the pattern is what tells the series apart.
 */
import { DEFERRED_OUTCOMES_PRESENT } from "./data";

export interface SeriesStyle {
  type: number;
  /**
   * The outcome types summed into this series. One type for most series. The
   * outcome 22 series also carries 23 and 24, child and adult deferred
   * prosecution, which took over part of what outcome 22 recorded from April
   * 2026, so the series runs on across the change.
   */
  members: readonly number[];
  label: string;
  short: string;
  light: string;
  dark: string;
  /** Pattern id, defined once per page by TexturePatterns.astro. */
  texture: string;
}

export const DISPOSAL_SERIES: SeriesStyle[] = [
  {
    type: 8,
    members: [8],
    label: "Community resolution",
    short: "Community resolution",
    light: "#2a78d6",
    dark: "#3987e5",
    texture: "solid",
  },
  {
    type: 22,
    members: [22, 23, 24],
    label: DEFERRED_OUTCOMES_PRESENT
      ? "Outcomes 22 to 24, diversionary activity and deferred prosecution"
      : "Outcome 22, diversionary, educational or intervention activity",
    short: DEFERRED_OUTCOMES_PRESENT ? "Outcomes 22 to 24" : "Outcome 22",
    light: "#eb6834",
    dark: "#d95926",
    texture: "diagonal-right",
  },
  {
    type: 3,
    members: [3],
    label: "Caution, adults",
    short: "Caution, adults",
    light: "#19a673",
    dark: "#199e70",
    texture: "diagonal-left",
  },
  {
    type: 2,
    members: [2],
    label: "Caution, youths",
    short: "Caution, youths",
    light: "#c58500",
    dark: "#c98500",
    texture: "dots",
  },
  {
    type: 6,
    members: [6],
    label: "Penalty notice for disorder",
    short: "Penalty notice",
    light: "#d77298",
    dark: "#d55181",
    texture: "horizontal",
  },
  {
    type: 7,
    members: [7],
    label: "Cannabis or khat warning",
    short: "Cannabis warning",
    light: "#008300",
    dark: "#008300",
    texture: "grid",
  },
];

/**
 * The out of court types drawn as one series.
 *
 * /charges compares charge against out of court with the offence group as the
 * series dimension, so it needs one mark for all eight resolution types rather
 * than six marks for six of them. The hue is its own rather than borrowed from
 * the six, because borrowing one would make a colour mean "community
 * resolution" on four pages and "all out of court" on a fifth. It carries no
 * texture: the marks it draws are dots, which are too small to hold one, and
 * the second channel there is the mark shape.
 */
export const OOCD_STYLE = {
  type: "oocd",
  label: "Out of court resolution, all types",
  short: "Out of court",
  light: "#7b3fa6",
  dark: "#b989e0",
};

/** The charge comparator is drawn in ink, not in a series hue. */
export const CHARGE_STYLE = {
  type: 1,
  label: "Charge or summons",
  short: "Charge or summons",
  light: "#52514e",
  dark: "#c3c2b7",
  texture: "vertical",
};

export const seriesByType = new Map(DISPOSAL_SERIES.map((series) => [series.type, series]));

export function lightColours(): string[] {
  return DISPOSAL_SERIES.map((series) => series.light);
}

export function labels(): string[] {
  return DISPOSAL_SERIES.map((series) => series.short);
}
