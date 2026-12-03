import io
import json

import numpy as np
import polars as pl
import pytest

from dutch_ppa import export
from dutch_ppa.years import coverage_grid, evaluate

P50 = 4.2  # max coverage 1.40
L = 3.0


def closed_form(
    sm: dict, c: float, profile: str, clause: bool, k: float, b: float, g: float
) -> dict:
    """Every headline figure from the per-year sums alone (what sim.js does)."""
    s = c * L / P50
    blk = c * L
    W, PW = (sm["Wpos"], sm["PWpos"]) if clause else (sm["W"], sm["PW"])
    v_ppa, v_blk = s * W, blk * sm["H"]
    pl_load = L * sm["P"] if profile == "flat" else sm["PLpeak"]
    c_ppa = k * v_ppa + pl_load - s * PW
    c_blk = k * v_blk + pl_load - blk * sm["P"]
    total = (c_ppa - c_blk) / v_blk
    shape = sm["P"] / sm["H"] - PW / W
    uplift = (k * (sm["W"] - sm["Wpos"]) - (sm["PW"] - sm["PWpos"])) / sm["Wpos"]
    pc = (k * (s * sm["Wpos"] - v_blk) - (s * sm["PWpos"] - blk * sm["P"])) / v_blk
    return {
        "total": total,
        "shape": shape,
        "volume": total - shape,
        "all_in": total + b * v_ppa / v_blk - g,
        "uplift": uplift,
        "premium_clause": pc,
        "c_ppa": c_ppa,
        "c_block": c_blk,
    }


@pytest.mark.parametrize("profile", ["flat", "day_peak"])
@pytest.mark.parametrize("clause", [False, True])
@pytest.mark.parametrize("c", [0.5, 1.0, 1.4])
def test_sim_sums_reproduce_evaluate(make_frame, profile, clause, c):
    df = make_frame()
    sm = export.sums(df)
    r = evaluate(df, P50, coverage=c, profile=profile, clause=clause, k=55.0, b=4.0, g=2.0)
    cf = closed_form(sm, c, profile, clause, k=55.0, b=4.0, g=2.0)
    assert cf["total"] == pytest.approx(r.premium.total, abs=1e-9)
    assert cf["shape"] == pytest.approx(r.premium.shape, abs=1e-9)
    assert cf["volume"] == pytest.approx(r.premium.volume, abs=1e-9)
    assert cf["all_in"] == pytest.approx(r.all_in, abs=1e-9)
    assert cf["uplift"] == pytest.approx(r.uplift, abs=1e-9)
    assert cf["premium_clause"] == pytest.approx(r.premium_clause, abs=1e-9)
    assert cf["c_ppa"] == pytest.approx(r.premium.c_ppa, rel=1e-12)
    assert cf["c_block"] == pytest.approx(r.premium.c_block, rel=1e-12)


def test_grid_steps_and_cap(make_frame):
    g = export.grid(make_frame(), P50)
    assert set(g) == {"flat|0", "flat|1", "day_peak|0", "day_peak|1"}
    cs = [row["c"] for row in g["flat|0"]]
    assert cs == pytest.approx(list(np.round(np.arange(0.50, 1.401, 0.05), 2)))
    assert cs[-1] == 1.40 and len(cs) == 19
    row = g["day_peak|1"][10]
    r = evaluate(make_frame(), P50, coverage=row["c"], profile="day_peak", clause=True)
    assert row["ppa_bought"] == pytest.approx(r.ppa_bought)
    assert row["hourly_match"] == pytest.approx(r.hourly_match)


def test_grid_is_full_range_when_p50_large(make_frame):
    g = export.grid(make_frame(), 6.0)
    assert [row["c"] for row in g["flat|0"]] == pytest.approx(list(coverage_grid()))


HEADLINE = {
    "premium_2025",
    "shape_2025",
    "volume_2025",
    "all_in_2025",
    "shape_discount_range_5y",
    "uplift_2025",
    "hourly_match_2025",
    "annual_match_2025",
    "sensitivity_premium_2025",
    "p50_2025",
}


def test_summary_has_headline_keys(make_frame):
    df = make_frame(filled_hours=(3,))
    rows = [export.yearly_row(y, df, P50, fleet_cr=0.9) for y in range(2021, 2026)]
    s = export.summary(rows, df, P50, fleet_enabled=True)
    assert set(s) >= HEADLINE
    assert s["shape_discount_range_5y"] == [rows[0]["shape_discount"]] * 2
    assert s["fleet_enabled"] is True
    json.dumps(s)  # serialisable


def test_yearly_row_columns(make_frame):
    row = export.yearly_row(2025, make_frame(), P50, fleet_cr=None)
    for col in (
        "year",
        "premium",
        "shape",
        "volume",
        "all_in",
        "uplift",
        "hourly_match",
        "max_coverage",
        "p50",
        "neg_intervals",
    ):
        assert col in row
    assert row["year"] == "2025-26" and row["fleet_capture_rate"] is None


def test_episode_keeps_28_and_29_june_local_with_spot_positions():
    csv = "local,price,load_mw,ppa_mw,block_mw,filled\n" + "\n".join(
        f"2026-06-{d}T12:00:00+02:00,10.0,3.0,{ppa},3.0,false"
        for d, ppa in (("27", 1.0), ("28", 5.0), ("29", 0.5), ("30", 2.0))
    )
    out = pl.read_csv(io.StringIO(export.episode_csv(csv)))
    assert out["local"].str.slice(8, 2).to_list() == ["28", "29"]
    assert out["ppa_spot_mw"].to_list() == [-2.0, 2.5]
    assert out["block_spot_mw"].to_list() == [0.0, 0.0]
