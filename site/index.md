---
title: Dutch wind PPA vs flat block
toc: true
---

```js
import {simulate} from "./components/sim.js";

const summary = await FileAttachment("data/summary.json").json();
const sim = await FileAttachment("data/sim.json").json();
// Parse numbers by hand: d3's autoType would read "2021-22" as a date.
const KEEP = new Set(["year", "local", "structure", "filled"]);
const numeric = (rows) => rows.map((d) => Object.fromEntries(Object.entries(d).map(([k, v]) => [k, KEEP.has(k) || v === "" ? (v === "" ? null : v) : +v])));
const yearly = numeric(await FileAttachment("data/yearly.csv").csv());
const monthly = numeric(await FileAttachment("data/monthly_2025-26.csv").csv());
const episode = numeric(await FileAttachment("data/episode.csv").csv()).map((d) => ({
  ...d,
  // Amsterdam wall-clock time, so the axis reads the same for every viewer.
  t: new Date(d.local.slice(0, 19))
}));

const eur = (v, dp = 2) => `€${v.toLocaleString("en", {minimumFractionDigits: dp, maximumFractionDigits: dp})}`;
const pct = (v, dp = 0) => `${(100 * v).toFixed(dp)}%`;
const mwh = (v) => v.toLocaleString("en", {maximumFractionDigits: 0});
const DETAIL = summary.detail_year;
const RECENT = summary.recent_years;
const [sdLo, sdHi] = summary.shape_discount_range_5y;
const MONTHS = [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9];
const monthName = (m) => new Date(2000, m - 1, 1).toLocaleString("en", {month: "short"});
const STRUCT = {ppa: "Wind PPA", block: "Flat block"};
```

```js
// Categorical slots, stepped per theme (validated against both surfaces).
const C1 = dark ? "#3987e5" : "#2a78d6"; // blue
const C2 = dark ? "#d95926" : "#eb6834"; // orange
const C3 = dark ? "#199e70" : "#1baf7a"; // aqua
const GRID = dark ? "#383835" : "#e4e3df";
```

# How much more is a flat block worth than Dutch wind?

<p class="lede">A flat block could cost up to <b>${eur(summary.premium_2025)}/MWh</b> more than a Dutch wind power purchase agreement (PPA) before losing its energy cost advantage in the modelled ${DETAIL} delivery year. The comparison assumes a steady ${summary.load_mw}&nbsp;MW buyer, a €${summary.k_ref}/MWh wind contract price and settlement of shortfalls and surpluses at day-ahead prices.</p>

<p class="answer">The timing of wind output accounts for <b>${eur(summary.shape_2025)}/MWh</b> of that premium. Wind supplied <b>${pct(summary.annual_match_2025)}</b> of annual demand, while <b>${pct(summary.hourly_match_2025)}</b> of demand was met in the same hour. <a href="#simulator">Test different contract terms in the simulator</a>.</p>

<div class="grid grid-cols-3 tiles">
  <div class="card">
    <h2>Break-even block premium, ${DETAIL}</h2>
    <span class="big">${eur(summary.premium_2025)}</span><span class="unit">/MWh</span>
    <p class="muted">shape ${eur(summary.shape_2025)} + volume ${eur(summary.volume_2025)}, at a €${summary.k_ref} reference strike</p>
  </div>
  <div class="card">
    <h2>Shape discount, last five years</h2>
    <span class="big">${pct(sdLo, 1)}–${pct(sdHi, 1)}</span>
    <p class="muted">of baseload, ${RECENT[0]} to ${RECENT.at(-1)}; it does not depend on the strike</p>
  </div>
  <div class="card">
    <h2>Hourly match, ${DETAIL}</h2>
    <span class="big">${pct(summary.hourly_match_2025)}</span>
    <p class="muted">of load met by wind in the same hour, against ${pct(summary.annual_match_2025)} over the year</p>
  </div>
</div>

```js
const termsNow = simulate(sim, {...inputs, year: DETAIL});
const termsRecent = RECENT.map((y) => simulate(sim, {...inputs, year: y}));
const span = (key) => [d3.min(termsRecent, (r) => r[key]), d3.max(termsRecent, (r) => r[key])];
const rng = ([lo, hi], f) => `${f(lo)}–${f(hi)}`;
```

<div class="card terms">
  <h2>Indicative terms (hypothetical buyer, ${pct(inputs.coverage)} of annual load) · follows the simulator inputs below</h2>
  <ul>
    <li>On an energy-only basis, the flat block breaks even at <b>${eur(termsNow.premium)}/MWh</b> above a €${inputs.k} wind strike${inputs.clause ? " with the clause" : ""} (${RECENT[0]} to ${RECENT.at(-1)}: ${rng(span("premium"), eur)}). Including a €${inputs.b}/MWh balancing fee on the PPA and €${inputs.g}/MWh for guarantees of origin on the block, the break-even premium is <b>${eur(termsNow.allIn)}/MWh</b> (${rng(span("allIn"), eur)}).</li>
    <li>A negative-price clause raises the break-even wind contract price by up to <b>${eur(termsNow.uplift)}/MWh</b> (${rng(span("uplift"), eur)}).</li>
    <li>As a shape discount: a block premium of about <b>${pct(termsNow.shapeDiscount, 1)}</b> of the forward baseload (${rng(span("shapeDiscount"), (v) => pct(v, 1))}), or <b>${eur(termsNow.blockPremiumAtForward)}/MWh</b> at F = ${eur(inputs.forward, 0)}.</li>
  </ul>
  <p class="muted small">Modelled from observed prices and wind. The fee, GO cost and forward baseload are illustrative assumptions, not market quotes.</p>
</div>

## The deal being compared

The buyer has a flat 3&nbsp;MW load (26,280&nbsp;MWh a year), similar to a data centre's baseload. It compares two hedges, each settled against the Dutch day-ahead price:

- **Wind PPA.** A share of a hypothetical 10&nbsp;MW park near Hoek van Holland, paid at strike K for every MWh it produces. The share is sized ex ante so that the park's **average output over the ten preceding delivery years** covers 100% of annual load. For ${DETAIL} the ten-year average is ${summary.p50_2025.toFixed(2)}&nbsp;MW, so the buyer takes ${pct(summary.s_2025, 1)} of the park.
- **Flat block.** 3&nbsp;MW in every hour at strike K plus a premium.

Whatever the contract does not cover, the buyer buys at the day-ahead price; any surplus it sells at that same price, negative prices included. The **break-even premium** is the premium that makes both deals cost the same over the delivery year. It splits into a **shape** part, the baseload price minus the wind's capture price (independent of K), and a **volume** part, from the wind year delivering more or less than the sizing assumption.

## Two days in June 2026

```js
const epDays = "28–29 June 2026, quarter-hours, Amsterdam time";
display(Plot.plot({
  title: "Day-ahead price",
  subtitle: `NL, €/MWh, ${epDays}`,
  width, height: 170, marginLeft: 50,
  x: {type: "time", label: null},
  y: {label: "€/MWh", grid: true},
  marks: [
    Plot.ruleY([0], {stroke: "currentColor", strokeOpacity: 0.5}),
    Plot.lineY(episode, {x: "t", y: "price", stroke: C1, strokeWidth: 2, curve: "step-after", tip: {format: {x: (d) => d.toLocaleString("en", {weekday: "short", hour: "2-digit", minute: "2-digit"})}}})
  ]
}));
display(Plot.plot({
  title: "Contracted delivery",
  subtitle: "MW. The block equals the 3 MW load, so it leaves nothing to settle.",
  width, height: 190, marginLeft: 50,
  x: {type: "time", label: null},
  y: {label: "MW", grid: true},
  color: {legend: true, domain: ["Wind PPA (modelled)", "Flat block = load"], range: [C1, C2]},
  marks: [
    Plot.lineY(episode, {x: "t", y: "block_mw", stroke: () => "Flat block = load", strokeWidth: 2}),
    Plot.lineY(episode, {x: "t", y: "ppa_mw", stroke: () => "Wind PPA (modelled)", strokeWidth: 2, curve: "step-after", tip: true})
  ]
}));
display(Plot.plot({
  title: "The PPA buyer's spot position",
  subtitle: "MW bought at day-ahead (above zero) or sold (below zero)",
  width, height: 170, marginLeft: 50,
  x: {type: "time", label: null},
  y: {label: "MW", grid: true},
  marks: [
    Plot.areaY(episode, {x: "t", y: "ppa_spot_mw", fill: C1, fillOpacity: 0.15, curve: "step-after"}),
    Plot.lineY(episode, {x: "t", y: "ppa_spot_mw", stroke: C1, strokeWidth: 2, curve: "step-after", tip: true}),
    Plot.ruleY([0], {stroke: "currentColor", strokeOpacity: 0.5})
  ]
}));
```

```js
const flowAt = (sign) => {
  const rows = episode.filter((d) => sign * d.ppa_spot_mw > 0);
  const mw = d3.sum(rows, (d) => sign * d.ppa_spot_mw);
  return {mwh: mw * 0.25, price: d3.sum(rows, (d) => sign * d.ppa_spot_mw * d.price) / mw};
};
const epBought = flowAt(1);
const epSold = flowAt(-1);
const epPeak = d3.greatest(episode, (d) => d.price);
const epWhen = (d) => d.t.toLocaleString("en", {weekday: "long", hour: "2-digit", minute: "2-digit", hour12: false});
```

Over these two days the PPA buyer bought ${epBought.mwh.toFixed(0)}&nbsp;MWh at an average ${eur(epBought.price, 0)}/MWh when the wind fell short, and sold ${epSold.mwh.toFixed(0)}&nbsp;MWh of surplus at ${eur(epSold.price, 0)}/MWh when it blew. The worst moment came as the wind died away on ${epWhen(epPeak)}, when the price reached ${eur(epPeak.price, 0)}/MWh. Wind tends to be short when power is dear and long when it is cheap; that pattern, repeated over a year, is the shape premium. The block buyer met the same load with no spot position at all. These two days use the base-case deal; the original two-day pilot used the whole 10&nbsp;MW park and is footnoted under Assumptions.

## Monthly cost in 2025-26

```js
const monthRows = monthly.flatMap((d) => [
  {month: d.month, structure: STRUCT[d.structure], part: "Contract at K", eur: d.contract_eur, filled: d.filled_hours},
  {month: d.month, structure: STRUCT[d.structure], part: "Spot settlement", eur: d.spot_eur, filled: d.filled_hours}
]);
const filledMonths = [...new Set(monthly.filter((d) => d.filled_hours > 0).map((d) => d.month))];
const monthTotal = (m, st) => monthly.filter((d) => d.month === m && d.structure === st).reduce((a, d) => a + d.contract_eur + d.spot_eur, 0);
const ppaDearer = MONTHS.filter((m) => monthTotal(m, "ppa") > monthTotal(m, "block")).length;
display(Plot.plot({
  title: ppaDearer === 12 ? "At the same contract price, the wind PPA costs more each month" : `At the same contract price, the wind PPA costs more in ${ppaDearer} of 12 months`,
  subtitle: `Buyer cost by structure, € thousand, at K = €${summary.k_ref}. Months marked * contain gap-filled wind hours.`,
  width, height: 300, marginLeft: 50, marginBottom: 40,
  fx: {domain: MONTHS, tickFormat: (m) => monthName(m) + (filledMonths.includes(m) ? "*" : ""), label: null, padding: 0.15},
  x: {domain: ["Wind PPA", "Flat block"], axis: null, paddingInner: 0.1},
  y: {label: "€ thousand", grid: true, transform: (v) => v / 1000},
  color: {legend: true, domain: ["Contract at K", "Spot settlement"], range: [C1, C2]},
  marks: [
    Plot.barY(monthRows, Plot.stackY({fx: "month", x: "structure", y: "eur", fill: "part", insetLeft: 1, insetRight: 1, tip: {format: {fx: monthName, y: (v) => `€${(v).toFixed(0)}k`}}, title: (d) => `${d.structure}, ${monthName(d.month)}\n${d.part}: €${(d.eur / 1000).toFixed(1)}k`})),
    Plot.ruleY([0], {stroke: "currentColor", strokeOpacity: 0.5})
  ]
}));
```

<p class="muted small">In each month the left bar is the wind PPA and the right bar is the flat block. Wind data for 13–28 May and 21–26 August 2026 (${summary.filled_hours_2025} hours) is gap-filled from KNMI station 215 Voorschoten. Without the ${summary.sensitivity_days_dropped} affected days the break-even premium is ${eur(summary.sensitivity_premium_2025)}/MWh instead of ${eur(summary.premium_2025)}.</p>

## Eleven delivery years

```js
const sdRows = yearly.map((d) => ({year: d.year, value: 100 * d.shape_discount}));
const yearDomain = yearly.map((d) => d.year);
display(Plot.plot({
  title: `Wind's shape discount has held at ${pct(sdLo)}–${pct(sdHi)} of baseload for five years`,
  subtitle: "Shape premium as % of the time-weighted baseload, modelled park, Oct–Sep delivery years",
  width, height: 240, marginLeft: 50,
  x: {domain: yearDomain, label: null, tickRotate: width < 640 ? -45 : 0},
  y: {label: "% of baseload", grid: true, domain: [0, 18]},
  marks: [
    Plot.ruleX(["2019-20"], {stroke: GRID, strokeWidth: 12}),
    Plot.text(["2019-20"], {x: (d) => d, y: 17, text: () => (width < 640 ? "negative prices begin" : "first year with material negative prices"), fontSize: 11, textAnchor: "end", dx: -10, fill: "currentColor"}),
    Plot.lineY(sdRows, {x: "year", y: "value", stroke: C1, strokeWidth: 2}),
    Plot.dot(sdRows, {x: "year", y: "value", fill: C1, r: 4, stroke: "var(--theme-background)", strokeWidth: 2, tip: {format: {y: (v) => `${v.toFixed(1)}%`}}}),
    Plot.text(sdRows.slice(-1), {x: "year", y: "value", text: (d) => `${d.value.toFixed(1)}%`, dy: -14, fill: "currentColor"})
  ]
}));
display(Plot.plot({
  title: "Hours with a negative day-ahead price",
  subtitle: "Hour equivalents (2025-26 quarter-hours divided by four)",
  width, height: 150, marginLeft: 50,
  x: {domain: yearDomain, label: null, tickRotate: width < 640 ? -45 : 0},
  y: {label: "hours", grid: true},
  marks: [
    Plot.barY(yearly, {x: "year", y: "neg_hours", fill: C2, insetLeft: 4, insetRight: 4, tip: true}),
    Plot.ruleY([0])
  ]
}));
```

Negative prices were absent until 2018-19, reached ${Math.round(d3.max(yearly, (d) => d.neg_hours))} hour-equivalents at their peak in ${d3.greatest(yearly, (d) => d.neg_hours).year}, and stood at ${Math.round(summary.neg_hours_2025)} in ${DETAIL}. The shape discount rose with them and has stayed between ${pct(sdLo)} and ${pct(sdHi)} over the last five years, without a clear trend. Price levels moved far more: the baseload ran from ${eur(d3.min(yearly, (d) => d.baseload), 0)} to ${eur(d3.max(yearly, (d) => d.baseload), 0)}/MWh. The historical discount gives buyers a starting point for testing a new deal. The resulting premium still depends on the forward baseload price and the project’s generation profile.

<div class="table-wrap">
<table>
<thead><tr><th>Year</th><th>Baseload €/MWh</th><th>Capture rate</th><th>Shape €/MWh</th><th>Volume €/MWh</th><th>Premium €/MWh</th><th>Negative hours</th><th>Filled wind hours</th></tr></thead>
<tbody>${yearly.map((d) => html`<tr><td>${d.year}</td><td>${d.baseload.toFixed(1)}</td><td>${pct(d.capture_rate, 1)}</td><td>${d.shape.toFixed(2)}</td><td>${d.volume.toFixed(2)}</td><td><b>${d.premium.toFixed(2)}</b></td><td>${Math.round(d.neg_hours)}</td><td>${Math.round(d.filled_hours)}</td></tr>`)}</tbody>
</table>
</div>

The volume part changes sign from year to year. A year with output above the sizing assumption leaves the PPA buyer with more energy at K than it needs, and its value depends on whether K sits above or below that year's prices. In 2021-22, at a €241 baseload, under-delivery relative to the sizing assumption forced the buyer to buy the gap at very high prices: ${eur(yearly.find((d) => d.year === "2021-22").volume)}/MWh of the premium came from volume.

## Residual risk

```js
const ppaMonthly = monthly.filter((d) => d.structure === "ppa");
const flow = ppaMonthly.flatMap((d) => [
  {month: d.month, kind: "Bought at spot", mwh: d.bought_mwh},
  {month: d.month, kind: "Sold at spot", mwh: -d.sold_mwh}
]);
display(Plot.plot({
  title: `The wind PPA leaves the buyer trading every month`,
  subtitle: `${DETAIL}, MWh bought (up) and sold (down) at day-ahead to balance the PPA against a flat 3 MW load`,
  width, height: 260, marginLeft: 55,
  x: {domain: MONTHS, tickFormat: monthName, label: null, padding: 0.3},
  y: {label: "MWh", grid: true},
  color: {legend: true, domain: ["Bought at spot", "Sold at spot"], range: [C1, C2]},
  marks: [
    Plot.barY(flow, {x: "month", y: "mwh", fill: "kind", tip: {format: {x: monthName, y: (v) => mwh(Math.abs(v))}}}),
    Plot.ruleY([0], {stroke: "currentColor", strokeOpacity: 0.5})
  ]
}));
```

```js
const topPpa = summary.top_months.filter((d) => d.structure === "ppa");
```

The most expensive months for the PPA buyer's spot settlement were ${topPpa.map((d) => `${monthName(d.month)} (${eur(d.spot_eur / 1000, 0)}k on spot, ${eur(d.total_eur / 1000, 0)}k in total)`).join(", ")}. The flat block has no residual under a flat load, so it has no expensive months to rank.

```js
const matchRows = yearly.flatMap((d) => [
  {year: d.year, kind: "Annual match", value: 100 * d.annual_match},
  {year: d.year, kind: "Hourly match", value: 100 * d.hourly_match}
]);
display(Plot.plot({
  title: `Sized to 100% of load, the PPA meets ${pct(d3.min(yearly, (d) => d.hourly_match))}–${pct(d3.max(yearly, (d) => d.hourly_match))} of it hour by hour`,
  subtitle: "Wind PPA energy as % of load: over the whole year (realised, against an expected 100%) and capped hour by hour",
  width, height: 240, marginLeft: 50,
  x: {domain: yearDomain, label: null, tickRotate: width < 640 ? -45 : 0},
  y: {label: "% of load", grid: true, domain: [0, 110]},
  color: {legend: true, domain: ["Annual match", "Hourly match"], range: [C2, C1]},
  marks: [
    Plot.ruleY([100], {stroke: "currentColor", strokeOpacity: 0.3}),
    Plot.lineY(matchRows, {x: "year", y: "value", stroke: "kind", strokeWidth: 2}),
    Plot.dot(matchRows, {x: "year", y: "value", fill: "kind", r: 4, stroke: "var(--theme-background)", strokeWidth: 2, tip: {format: {y: (v) => `${v.toFixed(1)}%`}}})
  ]
}));
```

For a data-centre buyer reporting hourly matching rather than annual volumes, this gap is the point: a contract that covers ${pct(summary.annual_match_2025)} of the year's energy covers ${pct(summary.hourly_match_2025)} hour by hour. The flat block is a financial hedge with no generation behind it, so it gets no hourly-match figure.

## The negative-price clause

Under the clause the PPA delivers and invoices nothing in any interval with a price below zero, and the buyer covers the full load at spot. The park share stays the same.

```js
display(Plot.plot({
  title: "What the clause is worth in strike",
  subtitle: `Maximum strike uplift the buyer can accept for a negative-price clause, €/MWh, at K = €${summary.k_ref}`,
  width, height: 220, marginLeft: 50,
  x: {domain: yearDomain, label: null, tickRotate: width < 640 ? -45 : 0},
  y: {label: "€/MWh", grid: true},
  marks: [
    Plot.barY(yearly, {x: "year", y: "uplift", fill: C1, insetLeft: 4, insetRight: 4, tip: {format: {y: (v) => eur(v)}}}),
    Plot.text(yearly.slice(-1), {x: "year", y: "uplift", text: (d) => eur(d.uplift), dy: -8, fill: "currentColor"}),
    Plot.ruleY([0])
  ]
}));
```

In ${DETAIL} the clause is worth up to **${eur(summary.uplift_2025)}/MWh** of strike. At the same €${summary.k_ref} strike, it lowers the break-even block premium from ${eur(summary.premium_2025)} to **${eur(summary.premium_clause_2025)}/MWh**. The two numbers differ because they divide the same euro saving S by different volumes. The premium change is S over the block's volume. The uplift is S over the volume the PPA still delivers under the clause, which is smaller.

```js
const fleetRows = yearly.filter((d) => d.fleet_capture_rate != null);
if (summary.fleet_enabled && fleetRows.length) display(html`<h2 id="fleet-validation">Check against the real Dutch wind fleet</h2>
<p>The park is modelled from one coastal station and a simple power curve. To check that its shape is realistic, the same capture rate is computed for the actual Dutch onshore and offshore wind fleet against the same prices.</p>
<div class="table-wrap"><table><thead><tr><th>Year</th><th>Modelled park</th><th>Dutch wind fleet</th><th>Gap, pp</th></tr></thead>
<tbody>${fleetRows.map((d) => html`<tr><td>${d.year}</td><td>${pct(d.capture_rate, 1)}</td><td>${pct(d.fleet_capture_rate, 1)}</td><td>${d.fleet_gap_pp > 0 ? "+" : ""}${d.fleet_gap_pp.toFixed(1)}</td></tr>`)}</tbody></table></div>
<p>The modelled park stays within ${d3.max(fleetRows, (d) => Math.abs(d.fleet_gap_pp)).toFixed(1)} percentage points of the fleet in every year. Since 2022-23 it captures less than the fleet, so the shape premium here is, if anything, on the high side for a diversified portfolio.</p>
<p class="muted small">${summary.fleet_source}</p>`);
```

## Simulator

Change the deal and see the break-even move. Costs are recomputed in the browser from statistics exported by the Python build; a test checks that the two agree.

```js
const years = Object.keys(sim.years);
const yearIn = Inputs.select(years, {label: "Delivery year", value: DETAIL});
const year = view(yearIn);
```

```js
const inputs = view(Inputs.form({
  profile: Inputs.radio(new Map([["Flat 3 MW", "flat"], ["Day peak (4 MW 08–20h, 2 MW otherwise)", "day_peak"]]), {label: "Load profile", value: "flat"}),
  coverage: Inputs.range([0.5, 1.5], {label: "Coverage of load (1 = 100%)", step: 0.05, value: 1}),
  k: Inputs.range([0, 200], {label: "Reference strike K, €/MWh", step: 1, value: sim.k_ref}),
  quote: Inputs.range([0, 60], {label: "Quoted block premium, €/MWh", step: 0.5, value: 15}),
  clause: Inputs.toggle({label: "Negative-price clause", value: false}),
  b: Inputs.range([0, 10], {label: "Balancing fee on PPA, €/MWh", step: 0.5, value: sim.b_ref}),
  g: Inputs.range([0, 10], {label: "GO cost on block, €/MWh", step: 0.5, value: sim.g_ref}),
  forward: Inputs.range([20, 250], {label: "Forward baseload F, €/MWh", step: 1, value: Math.round(sim.years[DETAIL].baseload)})
}));
```

```js
const r = simulate(sim, {...inputs, year});
```

<div class="card verdict">
  <p>At a quoted premium of <b>${eur(inputs.quote)}/MWh</b>, the <b>${r.verdict.cheaper === "block" ? "flat block" : "wind PPA"}</b> is cheaper by <b>${eur(Math.abs(r.verdict.delta))}/MWh</b>. Including balancing and certificate fees, the break-even premium is ${eur(r.allIn)}/MWh.</p>
</div>

<div class="table-wrap">
<table>
<thead><tr><th></th><th>Wind PPA</th><th>Flat block</th></tr></thead>
<tbody>
<tr><td>Contracted volume, MWh</td><td>${mwh(r.vPpa)}</td><td>${mwh(r.vBlock)}</td></tr>
<tr><td>Buyer cost, € thousand (PPA with fee; block at K + quote, with GOs)</td><td>${mwh(r.costPpa / 1000)}</td><td>${mwh(r.costBlock / 1000)}</td></tr>
<tr><td>MWh bought at spot</td><td>${mwh(r.bought.ppa)}</td><td>${mwh(r.bought.block)}</td></tr>
<tr><td>MWh sold at spot</td><td>${mwh(r.sold.ppa)}</td><td>${mwh(r.sold.block)}</td></tr>
<tr><td>Hourly match</td><td>${pct(r.hourlyMatch, 1)}</td><td>n/a (financial)</td></tr>
</tbody>
</table>
</div>

<div class="table-wrap">
<table>
<thead><tr><th>Break-even, €/MWh of block</th><th>${year}</th></tr></thead>
<tbody>
<tr><td>Shape premium</td><td>${eur(r.shape)}</td></tr>
<tr><td>Volume premium</td><td>${eur(r.volume)}</td></tr>
<tr><td><b>Energy-only premium</b></td><td><b>${eur(r.premium)}</b></td></tr>
<tr><td>Premium including balancing and certificate fees</td><td>${eur(r.allIn)}</td></tr>
<tr><td>Clause strike uplift</td><td>${eur(r.uplift)}</td></tr>
<tr><td>Shape discount × F</td><td>${pct(r.shapeDiscount, 1)} × ${eur(inputs.forward, 0)} = ${eur(r.blockPremiumAtForward)}</td></tr>
</tbody>
</table>
</div>

<p class="muted small">Why the load profile does not move the premium: both structures settle the same load at the same day-ahead price, so the load cancels out of the cost difference. Switching to the day-peak profile changes the MWh traded at spot, the total cost and the hourly match, but not the break-even. Coverage is capped in each year so that the buyer never takes more than the whole park; the largest allowed step for ${year} is ${pct(sim.years[year].max_coverage)}${r.coverage < inputs.coverage ? `, so ${pct(inputs.coverage)} is priced as ${pct(r.coverage)}` : ""}.</p>

## Assumptions

Observed data: NL day-ahead prices, KNMI hourly wind at Hoek van Holland, and the Dutch wind fleet's output (for the check only). Everything else is **modelled** or **hypothetical**:

- **Park (modelled).** 10&nbsp;MW, hub-height wind = 1.4 × the station's hourly mean wind speed (`FH`), output rising with the cube of wind speed from 3 to 12&nbsp;m/s and zero from 25&nbsp;m/s. This is a transparent approximation, not a turbine model. Hourly output is repeated over quarter-hours from October 2025.
- **Gap filling (modelled).** Missing station-330 hours are filled from station 215 Voorschoten (from 2014) or 344 Rotterdam (before) by a linear fit over the hours both report. ${yearly.filter((d) => d.filled_hours > 0).map((d) => `${Math.round(d.filled_hours)} hours in ${d.year}`).join(" and ")} are filled. The yearly table and the monthly chart mark them, and the ${DETAIL} premium is also reported without the affected days.
- **Load (hypothetical).** Flat 3&nbsp;MW; the day-peak alternative (4&nbsp;MW from 08:00 to 20:00, 2&nbsp;MW otherwise) has the same energy over the year. Its daily energy matches too, except on the two clock-change days (±1&nbsp;MWh).
- **Contract (hypothetical).** Reference strike K = €${summary.k_ref}/MWh, the same nominal value in every year. The shape premium does not depend on K; the volume premium does. The PPA share is fixed ex ante using the preceding ten-year production average.
- **Settlement.** Shortfalls are bought and surpluses sold at the day-ahead price, negative prices included. Intraday and imbalance costs are not simulated: that would need historical wind forecasts. The balancing fee b (€${summary.b_ref}/MWh) stands in for them, and the GO cost g (€${summary.g_ref}/MWh) makes the block's renewable claim equal to the PPA's. Both are illustrative, not quotes.
- **Out of scope.** Grid tariffs, supply fees, credit risk, forward curves, price forecasts and price scenarios. Eleven delivery years are shown one by one, with ranges, rather than as a probability distribution.
- **Pilot footnote.** The original two-day pilot priced 28–29 June 2026 with the whole 10&nbsp;MW park and a block equal to the realised mean output over those two days. It gives ${eur(summary.pilot.premium)}/MWh, and the test suite still reproduces it. The base case differs because it sizes the share to load using the preceding ten-year production average and prices a whole year.

## Sources and licences

- Day-ahead prices: Bundesnetzagentur | SMARD.de, via Fraunhofer ISE [Energy-Charts](https://energy-charts.info), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Wind observations: [KNMI](https://www.knmi.nl) hourly data, stations 330, 215 and 344, CC BY 4.0.
- Dutch wind fleet generation: Energy-Charts.info, based on ENTSO-E Transparency Platform data, CC BY 4.0. Only yearly capture rates are shown.
- Data retrieved ${summary.retrieved}. Code (MIT), data notes and the one-command build: [github.com/Pedrods20/dutch-wind-ppa](https://github.com/Pedrods20/dutch-wind-ppa). Companion project: [German Power Market Research](https://github.com/Pedrods20/german-power-research).

<style>
.lede { font-size: 1.05rem; max-width: 70ch; margin-bottom: 0.4rem; }
.answer { font-size: 1.15rem; max-width: 70ch; margin-top: 0.4rem; }
.tiles { margin: 0.8rem 0; }
.tiles .card { margin: 0; }
.tiles h2 { font-size: 0.85rem; }
.tiles .big { font-size: 2.2rem; font-weight: 600; }
.tiles .unit { color: var(--theme-foreground-muted); margin-left: 0.2rem; }
.tiles p, .terms .small { margin: 0.2rem 0 0; font-size: 0.85rem; }
.muted { color: var(--theme-foreground-muted); }
.small { font-size: 0.85rem; }
.terms { max-width: none; }
.terms h2 { font-size: 0.85rem; }
.terms ul { margin: 0.4rem 0; padding-left: 1.2rem; }
.terms li { margin: 0.25rem 0; max-width: none; }
.verdict p { margin: 0; font-size: 1.05rem; max-width: none; }
h1 { margin-top: 0.5rem; }
</style>
