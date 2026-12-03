from datetime import datetime, timedelta, timezone

import numpy as np
import polars as pl
import pytest

from dutch_ppa.years import build_frame

START = datetime(2026, 6, 27, 22, tzinfo=timezone.utc)


@pytest.fixture
def make_frame():
    """Two Amsterdam days of quarter-hour prices with hourly wind."""

    def make(price=None, wind=None, filled_hours=()):
        n = 192
        utc = pl.datetime_range(
            START, START + timedelta(minutes=15 * (n - 1)), "15m", eager=True, time_zone="UTC"
        )
        p = np.linspace(-30, 120, n) if price is None else np.asarray(price, dtype=float)
        if price is None:
            p = np.roll(p, 37)  # decorrelate price from the wind ramp
        prices = pl.DataFrame({"utc": utc, "price": p, "dt_h": np.full(n, 0.25)})
        hours = pl.datetime_range(
            START, START + timedelta(hours=47), "1h", eager=True, time_zone="UTC"
        )
        w = np.abs(np.sin(np.arange(48) / 5)) * 9 if wind is None else np.asarray(wind, dtype=float)
        hourly = pl.DataFrame(
            {
                "utc": hours,
                "wind_mw": w,
                "filled": [i in filled_hours for i in range(48)],
                "source": ["330"] * 48,
            }
        )
        return build_frame(prices, hourly)

    return make
