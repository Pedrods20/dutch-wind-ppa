"""Capture rate of the actual Dutch wind fleet, to validate the modelled park.

Source: Energy-Charts `public_power` (Fraunhofer ISE), built on ENTSO-E
Transparency Platform data. The Energy-Charts API is CC BY 4.0 unless stated
otherwise, with attribution to Energy-Charts.info. Only yearly aggregate
capture rates are published, never the generation series.
"""

import time
from collections.abc import Callable
from pathlib import Path

import httpx
import numpy as np
import polars as pl

from .config import label
from .fetch import get_json
from .settle import capture

ENABLED = True
MIN_COVERAGE = 0.95
SERIES = ("Wind onshore", "Wind offshore")
URL = "https://api.energy-charts.info/public_power?country=nl&start={y}-10-01&end={y1}-09-30"
SOURCE_NOTE = (
    "Actual Dutch wind generation (onshore + offshore): Energy-Charts.info "
    "(Fraunhofer ISE), based on ENTSO-E Transparency Platform data, CC BY 4.0."
)


def _validate(raw: dict) -> None:
    if not isinstance(raw.get("unix_seconds"), list) or not isinstance(
        raw.get("production_types"), list
    ):
        raise ValueError("public_power response lacks unix_seconds or production_types")


def _wind(raw: dict) -> pl.DataFrame | None:
    series = {p["name"]: p["data"] for p in raw["production_types"]}
    if not all(s in series and series[s] for s in SERIES):
        return None
    ts = np.array(raw["unix_seconds"], dtype=np.int64)
    df = pl.DataFrame({s: pl.Series(series[s], dtype=pl.Float64) for s in SERIES} | {"ts": ts})
    return df.select("ts", gen=pl.col(SERIES[0]) + pl.col(SERIES[1]))  # null if either is


def capture_rate(
    y: int,
    price_df: pl.DataFrame,
    client: httpx.Client | None = None,
    *,
    raw: Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> float | None:
    """Fleet capture rate over the price intervals, or None if unavailable or under 95 % covered.

    "Unavailable" means the API has no data for the year (an HTTP 4xx answer or
    no wind series). Network failures and malformed responses are raised, so a
    year never drops out of the validation table silently.
    """
    try:
        data = get_json(
            URL.format(y=y, y1=y + 1),
            f"public_power_NL_{label(y)}.json",
            _validate,
            client,
            raw=raw,
            sleep=sleep,
        )
    except httpx.HTTPStatusError as err:
        if 400 <= err.response.status_code < 500:
            return None
        raise
    gen = _wind(data)
    if gen is None or gen.height < 2:
        return None

    step_g = int(np.median(np.diff(gen["ts"].to_numpy())))
    prices = price_df.with_columns(ts=pl.col("utc").dt.epoch("s"))
    step_p = round(prices["dt_h"].min() * 3600)
    if step_g <= step_p:  # finer generation: average onto each price interval
        gen = gen.group_by(ts=pl.col("ts") // step_p * step_p).agg(pl.col("gen").mean())
        joined = prices.join(gen, on="ts", how="left")
    else:  # coarser generation: repeat it over the price intervals inside it
        joined = prices.with_columns(key=pl.col("ts") // step_g * step_g).join(
            gen.rename({"ts": "key"}), on="key", how="left"
        )

    dt = joined["dt_h"].to_numpy()
    ok = joined["gen"].is_not_null().to_numpy()
    if dt[ok].sum() / dt.sum() < MIN_COVERAGE:
        return None
    return capture(joined["price"].to_numpy()[ok], dt[ok], joined["gen"].to_numpy()[ok])[2]
