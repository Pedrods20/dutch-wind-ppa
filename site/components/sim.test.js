// Parity: the browser simulator must reproduce the Python build from sim.json.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {simulate} from "./sim.js";

const here = (p) => new URL(p, import.meta.url);
const sim = JSON.parse(readFileSync(here("../data/sim.json"), "utf8"));

function readCsv(path) {
  const [head, ...lines] = readFileSync(here(path), "utf8").trim().split("\n");
  const cols = head.split(",");
  return lines.map((l) =>
    Object.fromEntries(l.split(",").map((v, i) => [cols[i], v === "" || isNaN(+v) ? v : +v]))
  );
}

const yearly = readCsv("../data/yearly.csv");
const BASE = {profile: "flat", coverage: 1, k: 60, quote: 0, clause: false, b: 3, g: 1, forward: 100};
const close = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) <= tol, `${a} vs ${b}`);

test("every year reproduces yearly.csv at base settings", () => {
  assert.equal(yearly.length, 11);
  for (const row of yearly) {
    const r = simulate(sim, {...BASE, year: row.year});
    close(r.premium, row.premium);
    close(r.shape, row.shape);
    close(r.volume, row.volume);
    close(r.allIn, row.all_in);
    close(r.uplift, row.uplift);
    close(r.hourlyMatch, row.hourly_match);
    close(r.annualMatch, row.annual_match);
    close(r.shapeDiscount, row.shape_discount);
  }
});

test("clause on reproduces premium_clause", () => {
  for (const row of yearly) close(simulate(sim, {...BASE, year: row.year, clause: true}).premium, row.premium_clause);
});

test("verdict compares the quote with the all-in break-even", () => {
  const r = simulate(sim, {...BASE, year: "2025-26"});
  assert.equal(simulate(sim, {...BASE, year: "2025-26", quote: r.allIn + 1}).verdict.cheaper, "ppa");
  const below = simulate(sim, {...BASE, year: "2025-26", quote: r.allIn - 1});
  assert.equal(below.verdict.cheaper, "block");
  close(below.verdict.delta, 1);
  // the euro costs agree with the verdict
  close((below.costPpa - below.costBlock) / (3 * below.hours), 1, 1e-9);
});

test("without fee and GO the all-in equals the energy-only premium", () => {
  const r = simulate(sim, {...BASE, year: "2025-26", b: 0, g: 0});
  close(r.allIn, r.premium, 1e-12);
});

test("coverage snaps to 5 % steps and clamps to the year's maximum", () => {
  const y = sim.years["2025-26"];
  assert.equal(simulate(sim, {...BASE, year: "2025-26", coverage: 2}).coverage, y.max_coverage);
  assert.equal(simulate(sim, {...BASE, year: "2025-26", coverage: 0.1}).coverage, 0.5);
  assert.equal(simulate(sim, {...BASE, year: "2025-26", coverage: 0.87}).coverage, 0.85);
});

test("load profile moves exposure but not the premium", () => {
  const flat = simulate(sim, {...BASE, year: "2025-26"});
  const peak = simulate(sim, {...BASE, year: "2025-26", profile: "day_peak"});
  close(flat.premium, peak.premium, 1e-9);
  assert.notEqual(flat.bought.ppa, peak.bought.ppa);
  assert.notEqual(flat.costPpa, peak.costPpa);
});

test("premium is linear in K only through the volume part", () => {
  const a = simulate(sim, {...BASE, year: "2025-26", k: 40});
  const b = simulate(sim, {...BASE, year: "2025-26", k: 80});
  close(a.shape, b.shape, 1e-9);
  assert.notEqual(a.volume, b.volume);
});

test("block premium at forward is shape discount times F", () => {
  const r = simulate(sim, {...BASE, year: "2025-26", forward: 90});
  close(r.blockPremiumAtForward, r.shapeDiscount * 90, 1e-12);
});

test("shape discount describes the park and does not change with the clause", () => {
  for (const row of yearly) {
    const on = simulate(sim, {...BASE, year: row.year, clause: true});
    close(on.shapeDiscount, row.shape_discount);
    close(on.blockPremiumAtForward, row.shape_discount * BASE.forward, 1e-4); // CSV keeps 6 dp
  }
});
