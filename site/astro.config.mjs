// @ts-check
import { defineConfig } from "astro/config";
import sitemap from "@astrojs/sitemap";

// Static output. Every figure on the site is baked at build time from the
// derived tables in data/processed, so the deployed site makes no data request
// of its own and there is no runtime to secure.
export default defineConfig({
  site: process.env.SITE_URL || "https://oocd.howpreventionworks.com",
  output: "static",
  trailingSlash: "ignore",
  build: { format: "directory", inlineStylesheets: "auto" },

  // Every page script must be emitted as a file, never inlined into the HTML.
  //
  // The site sends `script-src 'self'` with no `unsafe-inline` and no hashes,
  // so an inline script is blocked in the browser while working perfectly in
  // every local check, because the local server sends no policy. That is how
  // the force selector on /charges shipped dead: Astro inlines a script whose
  // bundle comes in under Vite's 4 KB default, so the small scripts on
  // /charges were inlined and blocked while the larger one on /compare was
  // written to a file and ran. Zero means no asset is ever inlined, and
  // scripts/check-inline-scripts.mjs fails the build if one is.
  vite: { build: { assetsInlineLimit: 0 } },
  devToolbar: { enabled: false },
  integrations: [sitemap()],
});
