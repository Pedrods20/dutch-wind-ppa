"""Evaluate the contract in one delivery year, and the 2025-26 detail."""

from dataclasses import dataclass
from datetime import date

import numpy as np
import polars as pl

from . import load, prices, wind
from .config import (
    B_FEE,
    COVERAGE_MAX,
    COVERAGE_MIN,
    COVERAGE_STEP,
    G_GO,
    K_REF,
    LOAD_MW,
    TZ,
)
from .settle import (
    Premium,
    all_in,
    apply_clause,
    capture,
    clause_uplift,
    hourly_match,
    premium,
    settle,
)

PROFILES = {"flat": load.flat, "day_peak": load.day_peak}
EPISODE = (date(2026, 6, 28), date(2026, 6, 29))


@dataclass(frozen=True)
class YearResult:
    premium: Premium
    all_in: float
    uplift: float
    premium_clause: float
    capture_rate_model: float
    capture_price: float
    baseload: float
    shape_discount: float
    hourly_match: float
    annual_match: float
    ppa_bought: float
    ppa_sold: float
    blk_bought: float
    blk_sold: float
    neg_hours: float
    neg_share: float
    filled_hours: float
    max_coverage: float
    s: float


def coverage_grid() -> np.ndarray:
    n = round((COVERAGE_MAX - COVERAGE_MIN) / COVERAGE_STEP) + 1
    return np.round(COVERAGE_MIN + COVERAGE_STEP * np.arange(n), 2)


def max_coverage(p50_mw: float) -> float:
    """Largest grid coverage whose wind share s = c * load / P50 stays <= 1."""
    ok = [c for c in coverage_grid() if c * LOAD_MW <= p50_mw + 1e-9]
    if not ok:
        raise ValueError(f"P50 of {p50_mw:.2f} MW cannot cover {COVERAGE_MIN:.0%} of load")
    return float(ok[-1])


def build_frame(price_df: pl.DataFrame, hourly: pl.DataFrame) -> pl.DataFrame:
    """Broadcast hourly wind onto price intervals (hours or quarter-hours)."""
    df = price_df.with_columns(hour=pl.col("utc").dt.truncate("1h")).join(
        hourly.select(pl.col("utc").alias("hour"), "wind_mw", "filled"), on="hour", how="left"
    )
    if df["wind_mw"].null_count():
        raise wind.FillGapError("Price intervals without wind output")
    return df.select(
        "utc",
        pl.col("utc").dt.convert_time_zone(TZ.key).alias("local"),
        "price",
        "dt_h",
        "wind_mw",
        "filled",
        (pl.col("hour").dt.epoch("s") // 3600).alias("hour_key"),
        pl.col("utc").dt.convert_time_zone(TZ.key).dt.month().alias("month"),
    )


def frame(y: int, hourly: pl.DataFrame | None = None) -> pl.DataFrame:
    hourly = wind.hourly_mw() if hourly is None else hourly
    return build_frame(prices.load_year(y), wind.test_year_mw(hourly, y))


def arrays(df: pl.DataFrame, profile: str = "flat"):
    utc = df["utc"].dt.replace_time_zone(None).to_numpy()
    return (
        df["price"].to_numpy(),
        df["dt_h"].to_numpy(),
        PROFILES[profile](utc),
        df["wind_mw"].to_numpy(),
        df["hour_key"].to_numpy(),
    )


def evaluate(
    df: pl.DataFrame,
    p50_mw: float,
    coverage: float = 1.0,
    profile: str = "flat",
    clause: bool = False,
    k: float = K_REF,
    b: float = B_FEE,
    g: float = G_GO,
) -> YearResult:
    cmax = max_coverage(p50_mw)
    if coverage > cmax + 1e-9:
        raise ValueError(f"Coverage {coverage:.2f} exceeds the maximum {cmax:.2f} (s > 1)")
    p, dt, load_mw, w, key = arrays(df, profile)
    s = coverage * LOAD_MW / p50_mw
    ppa = s * w
    ppa_clause = apply_clause(p, ppa)
    used = ppa_clause if clause else ppa
    block = np.full(len(p), coverage * LOAD_MW)
    pr = premium(p, dt, load_mw, used, block, k)
    baseload, cap, rate = capture(p, dt, w)
    st_ppa = settle(p, dt, load_mw, used, k)
    st_blk = settle(p, dt, load_mw, block, k)
    neg = float(dt[p < 0].sum())
    return YearResult(
        premium=pr,
        all_in=all_in(pr, b, g),
        uplift=clause_uplift(p, dt, ppa, k),
        premium_clause=premium(p, dt, load_mw, ppa_clause, block, k).total,
        capture_rate_model=rate,
        capture_price=cap,
        baseload=baseload,
        shape_discount=1 - rate,
        hourly_match=hourly_match(key, dt, load_mw, used),
        annual_match=float((used * dt).sum() / (load_mw * dt).sum()),
        ppa_bought=st_ppa.bought_mwh,
        ppa_sold=st_ppa.sold_mwh,
        blk_bought=st_blk.bought_mwh,
        blk_sold=st_blk.sold_mwh,
        neg_hours=neg,
        neg_share=neg / float(dt.sum()),
        filled_hours=float(dt[df["filled"].to_numpy()].sum()),
        max_coverage=cmax,
        s=s,
    )


def drop_filled_days(df: pl.DataFrame) -> pl.DataFrame:
    """Remove every Amsterdam delivery day that contains a gap-filled wind hour."""
    day = pl.col("local").dt.date()
    bad = df.filter(pl.col("filled")).select(day.unique())["local"]
    return df.filter(~day.is_in(bad.implode()))


def intervals(df: pl.DataFrame, p50_mw: float, k: float = K_REF) -> pl.DataFrame:
    """Base-case deal per interval: contract and spot MWh/EUR for each structure."""
    p, dt, load_mw, w, _ = arrays(df)
    s = LOAD_MW / p50_mw
    cols = {"load_mw": load_mw}
    for name, mw in (
        ("ppa", s * w),
        ("block", np.full(len(p), LOAD_MW)),
        ("ppa_clause", apply_clause(p, s * w)),
    ):
        st = settle(p, dt, load_mw, mw, k)
        cols |= {
            f"{name}_mw": mw,
            f"{name}_contract_mwh": st.contract_mwh,
            f"{name}_contract_eur": st.contract_eur,
            f"{name}_spot_mwh": st.spot_mwh,
            f"{name}_spot_eur": st.spot_eur,
        }
    return df.with_columns(**{c: pl.Series(v) for c, v in cols.items()})


def monthly(iv: pl.DataFrame, year_label: str) -> pl.DataFrame:
    """Monthly cost and exposure per structure, from `intervals` output."""
    parts = []
    for name in ("ppa", "block"):
        spot = pl.col(f"{name}_spot_mwh")
        parts.append(
            iv.group_by("month")
            .agg(
                contract_eur=pl.col(f"{name}_contract_eur").sum(),
                spot_eur=pl.col(f"{name}_spot_eur").sum(),
                bought_mwh=spot.clip(lower_bound=0).sum(),
                sold_mwh=(-spot).clip(lower_bound=0).sum(),
                load_mwh=(pl.col("load_mw") * pl.col("dt_h")).sum(),
                filled_hours=(pl.col("dt_h") * pl.col("filled")).sum(),
                first=pl.col("local").min(),
            )
            .with_columns(structure=pl.lit(name))
        )
    out = pl.concat(parts).sort("first", "structure")
    return out.select(
        pl.lit(year_label).alias("year"),
        "month",
        "structure",
        "contract_eur",
        "spot_eur",
        "bought_mwh",
        "sold_mwh",
        ((pl.col("contract_eur") + pl.col("spot_eur")) / pl.col("load_mwh")).alias("eff_eur_mwh"),
        "filled_hours",
    )


def top_months(mon: pl.DataFrame, n: int = 3) -> pl.DataFrame:
    """Most expensive months per structure by spot settlement cost.

    Months with no spot settlement are left out: under flat load at 100 %
    coverage the block matches load exactly and has no residual to rank.
    """
    return (
        mon.filter(pl.col("spot_eur") != 0)
        .sort("spot_eur", descending=True)
        .group_by("structure", maintain_order=True)
        .head(n)
        .with_columns(total_eur=pl.col("contract_eur") + pl.col("spot_eur"))
    )


def detail_2025(df: pl.DataFrame, p50_mw: float) -> dict:
    iv = intervals(df, p50_mw)
    mon = monthly(iv, "2025-26")
    episode = iv.filter(pl.col("local").dt.date().is_between(*EPISODE))
    return {
        "intervals": iv,
        "monthly": mon,
        "episode": episode,
        "top_months": top_months(mon),
        "sensitivity": evaluate(drop_filled_days(df), p50_mw),
    }
