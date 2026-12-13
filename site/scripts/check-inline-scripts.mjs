/**
 * Every script the built pages run must be one the site's own policy allows.
 *
 * The site sends a Content Security Policy from site/public/_headers, and that
 * policy is not exercised by any local check: the server in serve-dist.mjs now
 * sends it, but a page can still be opened straight from disk, and CI only
 * builds. So a page script blocked in the browser passes every test. That
 * happened: Astro inlines a hoisted script whose bundle comes in under Vite's
 * 4 KB default, which put the two small scripts on /charges inline and the
 * larger one on /compare in a file. `script-src 'self'` allowed the file and
 * blocked the inline pair, so the force selector did nothing on the live site
 * and worked everywhere else. astro.config.mjs now sets assetsInlineLimit to
 * zero; this check is what says so out loud if that ever stops being true.
 *
 * Run after every build, by the postbuild script in package.json.
 *
 * A <script type="application/json"> data block is not executable and is not
 * covered by script-src, so it is read as data and left alone here. Inline
 * styles are a different directive: style-src carries 'unsafe-inline', which
 * is what makes Astro's inlineStylesheets setting safe.
 */
import { readFileSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import { globSync } from "node:fs";

const HEADERS = "public/_headers";
const DIST = "dist";

/** The Content Security Policy that _headers sends for every page. */
function policy() {
  if (!existsSync(HEADERS)) {
    throw new Error(`${HEADERS} is missing, so there is no policy to check against.`);
  }
  const lines = readFileSync(HEADERS, "utf8").split("\n");
  let inGlobal = false;
  for (const line of lines) {
    if (/^\/\*\s*$/.test(line)) {
      inGlobal = true;
      continue;
    }
    if (/^\S/.test(line)) {
      inGlobal = false;
      continue;
    }
    if (!inGlobal) continue;
    const match = line.match(/^\s+Content-Security-Policy:\s*(.+)$/i);
    if (match) return match[1].trim();
  }
  throw new Error(
    `${HEADERS} has no Content-Security-Policy for /*. Either it was removed, in ` +
      "which case this check has nothing to enforce and should go with it, or the " +
      "block it lives in was renamed."
  );
}

/** The script-src sources, falling back to default-src as the browser does. */
function scriptSources(csp) {
  const directives = new Map(
    csp
      .split(";")
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const [name, ...values] = part.split(/\s+/);
        return [name.toLowerCase(), values];
      })
  );
  return directives.get("script-src") ?? directives.get("default-src") ?? [];
}

const csp = policy();
const sources = scriptSources(csp);
const allowsInline = sources.includes("'unsafe-inline'");
const hashes = new Set(sources.filter((source) => /^'sha(256|384|512)-/.test(source)));
const hosts = sources.filter((source) => !source.startsWith("'"));

const problems = [];
const pages = globSync(`${DIST}/**/*.html`);
if (pages.length === 0) {
  throw new Error(`No pages in ${DIST}. Build the site before running this check.`);
}

let inlineAllowedByHash = 0;
let files = 0;

for (const page of pages.sort()) {
  const html = readFileSync(page, "utf8");
  for (const [, attrs, body] of html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g)) {
    const type = (attrs.match(/type\s*=\s*"([^"]*)"/) ?? [])[1] ?? "";
    if (type && !/^(module|text\/javascript|application\/javascript)$/.test(type)) continue;

    const src = (attrs.match(/src\s*=\s*"([^"]*)"/) ?? [])[1];
    if (src) {
      files += 1;
      const sameOrigin = src.startsWith("/") || src.startsWith("./");
      if (sameOrigin && !sources.includes("'self'")) {
        problems.push(`${page}: loads ${src} but script-src does not allow 'self'.`);
      }
      if (!sameOrigin && !hosts.some((host) => src.startsWith(host))) {
        problems.push(
          `${page}: loads ${src} from a host script-src does not list. ` +
            "Either host the file with the site or add the host to _headers."
        );
      }
      continue;
    }

    if (!body.trim()) continue;
    if (allowsInline) continue;
    const digest = "'sha256-" + createHash("sha256").update(body, "utf8").digest("base64") + "'";
    if (hashes.has(digest)) {
      inlineAllowedByHash += 1;
      continue;
    }
    problems.push(
      `${page}: an inline script of ${body.trim().length} characters will be blocked in ` +
        `the browser, because script-src is ${sources.join(" ") || "absent"}. ` +
        "Astro inlines a hoisted script when its bundle is under " +
        "vite.build.assetsInlineLimit, so check that astro.config.mjs still sets " +
        "that to zero."
    );
  }
}

if (problems.length > 0) {
  console.error(
    `${problems.length} script${problems.length > 1 ? "s" : ""} the site's own policy blocks:\n`
  );
  for (const problem of problems) console.error(`  ${problem}`);
  process.exit(1);
}

const byHash = inlineAllowedByHash > 0 ? `, ${inlineAllowedByHash} inline and hashed` : "";
console.log(
  `Scripts agree with the policy: ${files} loaded from a file${byHash}, none inline and ` +
    `unhashed, across ${pages.length} pages.`
);
