export default {
  // The framework defaults to "src", which holds the Python package.
  root: "site",
  title: "Dutch Wind PPA Pricing Lab",

  pages: [],

  theme: ["air", "near-midnight"],
  toc: true,
  sidebar: false,
  pager: false,
  typographicQuotes: true,

  // Favicon: a wind profile under a flat block, inline.
  head: `<link rel="icon" href="data:image/svg+xml,${encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">' +
      '<rect width="32" height="32" rx="6" fill="#0b1b2b"/>' +
      '<path d="M4 16 H28" stroke="#9aa5b1" stroke-width="2" stroke-dasharray="3 2"/>' +
      '<path d="M3 22 C8 6 12 6 15 16 S22 28 29 9" fill="none" ' +
      'stroke="#56B4E9" stroke-width="2.5" stroke-linecap="round"/>' +
      "</svg>",
  )}">
<style>
/* Wide tables scroll inside themselves and long inline code wraps,
   so the page never scrolls sideways on a phone. */
main.observablehq > table, main.observablehq .table-wrap { display: block; max-width: 100%; overflow-x: auto; }
main.observablehq p code, main.observablehq li code { overflow-wrap: anywhere; }
</style>`,

  header: "",
  footer: () =>
    `Prices: Bundesnetzagentur | SMARD.de via Energy-Charts. Wind: KNMI. Both CC BY 4.0. ` +
    `<a href="https://github.com/Pedrods20/dutch-wind-ppa">Source and method on GitHub</a> Â· ` +
    `Companion project: <a href="https://github.com/Pedrods20/german-power-research">German Power Market Research</a> · ` +
    `<a href="https://pedrods20.github.io/">All projects</a>.`,

  // Project pages are served under /<repository>/.
  base: process.env.DWP_BASE_PATH ?? "/",

  search: false,
};
