"""Reproduce the two-day pilot (docs/dutch-wind-ppa-pilot.py) on the package maths.

Pilot setup, which differs from the base case on purpose: the full 10 MW park,
the block set to the realised mean output over the window, flat 3 MW load,
K = EUR 60/MWh and quarter-hour prices.
"""

import numpy as np
import polars as pl

from .settle import premium
from .wind import parse_knmi, power_mw


def run(prices_json: dict, knmi_text: str) -> dict:
    ts = np.array(prices_json["unix_seconds"], dtype=np.int64)
    price = np.array(prices_json["price"], dtype=float)
    hour = pl.Series(((ts // 3600) * 3600) * 1_000_000).cast(pl.Datetime("us", "UTC"))
    wind = parse_knmi(knmi_text).select("utc", "fh")
    fh = pl.DataFrame({"utc": hour}).join(wind, on="utc", how="left")["fh"]
    if fh.null_count():
        raise ValueError("The KNMI sample is missing wind observations for this window.")
    ppa = power_mw(fh.to_numpy())
    dt = np.full(len(ts), 0.25)
    block = np.full(len(ts), ppa.mean())
    pr = premium(price, dt, np.full(len(ts), 3.0), ppa, block, k=60.0)
    return {
        "volume": pr.v_block,
        "cost_ppa": pr.c_ppa,
        "cost_block": pr.c_block,
        "premium": pr.total,
    }
