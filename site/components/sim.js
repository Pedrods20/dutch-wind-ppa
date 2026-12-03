// Contract simulator. Pure functions, no DOM: re-derives every figure from the
// per-year sums and coverage grid that `python -m dutch_ppa build` writes to
// sim.json. Costs are linear in coverage, so they come from the sums; MWh bought
// and sold and hourly matching are not, so they come from the precomputed grid.
//
// Sums are Σ(x·Δt) over the delivery year: H = hours, P = price, PLpeak = price ×
// day-peak load, W = wind output (10 MW park), PW = price × wind, and Wpos / PWpos
// the same over intervals with a non-negative price.

const STEP = 0.05;
const MIN_COVERAGE = 0.5;

export function snapCoverage(coverage, maxCoverage) {
  const snapped = Math.round(coverage / STEP) * STEP;
  return +Math.min(Math.max(snapped, MIN_COVERAGE), maxCoverage).toFixed(2);
}

export function simulate(sim, {year, profile = "flat", coverage = 1, k, quote = 0, clause = false, b, g, forward}) {
  const y = sim.years[year];
  if (!y) throw new Error(`No simulator data for ${year}`);
  const S = y.sums;
  const load = sim.load_mw;
  k ??= sim.k_ref;
  b ??= sim.b_ref;
  g ??= sim.g_ref;
  forward ??= y.baseload;

  const c = snapCoverage(coverage, y.max_coverage);
  const s = (c * load) / y.p50; // share of the park
  const blockMw = c * load;
  const [W, PW] = clause ? [S.Wpos, S.PWpos] : [S.W, S.PW];

  const vPpa = s * W;
  const vBlock = blockMw * S.H;
  const pLoad = profile === "flat" ? load * S.P : S.PLpeak; // Σ p · load · Δt

  // Energy-only cost at the reference strike K, residual settled at day-ahead.
  const cPpaK = k * vPpa + pLoad - s * PW;
  const cBlockK = k * vBlock + pLoad - blockMw * S.P;

  const premium = (cPpaK - cBlockK) / vBlock;
  const baseload = S.P / S.H;
  const shape = baseload - PW / W; // baseload minus capture price
  const volume = premium - shape;
  const allIn = premium + (b * vPpa) / vBlock - g;
  const uplift = (k * (S.W - S.Wpos) - (S.PW - S.PWpos)) / S.Wpos;
  // The park's discount to baseload: 1 − capture rate on all its output. It is
  // a property of the wind profile, so the clause (a contract term) leaves it alone.
  const shapeDiscount = 1 - S.PW / S.W / baseload;

  // What the buyer pays for each deal: the PPA with its balancing fee, the block
  // at K + quote with GOs bought separately.
  const costPpa = cPpaK + b * vPpa;
  const costBlock = cBlockK + quote * vBlock + g * vBlock;
  const delta = allIn - quote; // > 0: the block is cheaper by this much per MWh

  const row = y.grid[`${profile}|${clause ? 1 : 0}`].find((r) => Math.abs(r.c - c) < 1e-9);

  return {
    year,
    coverage: c,
    share: s,
    hours: S.H,
    vPpa,
    vBlock,
    costPpa,
    costBlock,
    premium,
    shape,
    volume,
    allIn,
    uplift,
    baseload,
    shapeDiscount,
    blockPremiumAtForward: shapeDiscount * forward,
    verdict: {delta, cheaper: delta > 0 ? "block" : "ppa"},
    bought: {ppa: row.ppa_bought, block: row.blk_bought},
    sold: {ppa: row.ppa_sold, block: row.blk_sold},
    hourlyMatch: row.hourly_match,
    annualMatch: vPpa / (load * S.H)
  };
}
