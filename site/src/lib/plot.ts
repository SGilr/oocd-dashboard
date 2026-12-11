/**
 * Render Observable Plot to SVG at build time.
 *
 * Charts are baked into the HTML as SVG. They are visible with JavaScript
 * turned off, they print, and they need no client side data request. The
 * interactive controls on /compare are a progressive enhancement on top of a
 * table that already works without them.
 */
import { JSDOM } from "jsdom";
import * as Plot from "@observablehq/plot";

const dom = new JSDOM("<!DOCTYPE html><body></body>");

export interface RenderOptions {
  /** Accessible title, read out in place of the image. */
  title: string;
  /** Longer description of what the chart shows. */
  description?: string;
}

export function renderPlot(options: Plot.PlotOptions, accessible: RenderOptions): string {
  // Plot reports a problem by calling console.warn and drawing a warning
  // triangle in the corner of the chart. At build time nobody reads the
  // console, and the triangle ships to the reader with no explanation of
  // what it means. A chart Plot is unhappy about is a chart that cannot be
  // trusted, so the warning stops the build instead.
  const warnings: string[] = [];
  const warn = console.warn;
  console.warn = (...args: unknown[]) => {
    warnings.push(args.map(String).join(" "));
  };
  let figure: Element;
  try {
    figure = Plot.plot({
      ...options,
      document: dom.window.document,
      style: { background: "transparent", overflow: "visible", ...(options.style as object) },
    }) as unknown as Element;
  } finally {
    console.warn = warn;
  }
  if (warnings.length > 0) {
    throw new Error(
      `Observable Plot warned while drawing "${accessible.title}":\n  ` +
        warnings.join("\n  ")
    );
  }

  const svg = figure.tagName.toLowerCase() === "svg" ? figure : figure.querySelector("svg");
  if (!svg) return figure.outerHTML;

  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", accessible.title);
  if (accessible.description) {
    const desc = dom.window.document.createElementNS("http://www.w3.org/2000/svg", "desc");
    desc.textContent = accessible.description;
    svg.insertBefore(desc, svg.firstChild);
  }
  // Plot labels each mark group with aria-label. A plain g element has no
  // implicit role, so aria-label on it is prohibited and axe reports it as a
  // serious violation. The root already carries role="img" and the accessible
  // name, and the numbers are in the table beside every chart, so the interior
  // is hidden from assistive technology rather than relabelled.
  for (const group of Array.from(svg.querySelectorAll("g[aria-label]"))) {
    group.removeAttribute("aria-label");
  }
  for (const child of Array.from(svg.children)) {
    if (child.tagName.toLowerCase() !== "desc") child.setAttribute("aria-hidden", "true");
  }
  svg.removeAttribute("aria-hidden");
  return figure.outerHTML;
}

/** Shared axis and grid styling, kept recessive so the marks carry the chart. */
export const PLOT_BASE = {
  marginLeft: 56,
  marginBottom: 40,
  marginTop: 16,
  marginRight: 16,
  style: { fontSize: "12px", fontFamily: "inherit" },
} as const;

/**
 * Render a chart twice: at full width, and again at a narrow width with larger
 * type and fewer ticks for phones. CSS shows one or the other. A single wide
 * SVG scaled down to a phone screen shrinks 12px labels to about 4px, which
 * nobody can read; a second rendering keeps the labels at a legible size
 * without asking the reader to scroll a chart sideways.
 */
export function renderResponsive(options: Plot.PlotOptions, accessible: RenderOptions): string {
  const wide = renderPlot(options, accessible);
  const x = (options.x ?? {}) as Record<string, unknown>;
  const narrowX =
    typeof x.ticks === "number" && x.ticks > 4 ? { ...x, ticks: 4 } : x;
  const narrow = renderPlot(
    {
      ...options,
      width: 480,
      height: Math.round(((options.height as number) ?? 320) * 0.9),
      marginLeft: Math.max((options.marginLeft as number) ?? 56, 60),
      x: narrowX,
      style: { ...(options.style as object), fontSize: "15px" },
    },
    accessible
  );
  return `<div class="plot-wide">${wide}</div><div class="plot-narrow">${narrow}</div>`;
}
