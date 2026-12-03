from datetime import datetime, timedelta, timezone

import numpy as np
import polars as pl
import pytest

from dutch_ppa import wind
from dutch_ppa.prices import year_bounds
from dutch_ppa.wind import FillGapError, fill, p50

UTC = timezone.utc
T0 = datetime(2013, 12, 31, 12, tzinfo=UTC)


def hours(n: int, start: datetime = T0) -> pl.Series:
    return pl.datetime_range(
        start, start + timedelta(hours=n - 1), "1h", eager=True, time_zone="UTC"
    )


def frame(station: int, fh, start: datetime = T0) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "utc": hours(len(fh), start),
            "station": pl.Series([station] * len(fh), dtype=pl.Int32),
            "fh": pl.Series(fh, dtype=pl.Float64),
        }
    )


def test_ols_fill_only_missing_hours_and_flags():
    x = np.random.default_rng(1).uniform(0, 15, 100)
    y = 0.5 + 1.2 * x
    y_obs = [None if 10 <= i < 20 else v for i, v in enumerate(y)]
    out = fill(frame(330, y_obs), [(frame(215, x), None, None)])
    assert out["fh"].to_numpy() == pytest.approx(y)
    assert out["filled"].to_list() == [10 <= i < 20 for i in range(100)]
    assert set(out.filter(pl.col("filled"))["source"]) == {"215"}
    assert set(out.filter(~pl.col("filled"))["source"]) == {"330"}


def test_short_gap_interpolated_long_gap_left_null():
    fh = [1.0, None, None, None, 5.0, 6.0, None, None, None, None, 11.0]
    out = fill(frame(330, fh), [])
    assert out["fh"].to_list()[:5] == [1.0, 2.0, 3.0, 4.0, 5.0]
    assert out["fh"].to_list()[6:10] == [None] * 4
    assert out["source"].to_list()[1] == "interp" and out["filled"].to_list()[1]
    assert not out["filled"].to_list()[7]


def test_fill_station_respects_validity_window():
    switch = datetime(2014, 1, 1, tzinfo=UTC)  # hour index 12 in this frame
    n = 24
    primary = [None if i in (5, 6, 7, 8, 15, 16, 17, 18) else 1.0 for i in range(n)]
    old = frame(344, [2.0 + 0.01 * i for i in range(n)])
    new = frame(215, [7.0 + 0.01 * i for i in range(n)])
    out = fill(frame(330, primary), [(new, switch, None), (old, None, switch)])
    src = out["source"].to_list()
    assert src[5:9] == ["344"] * 4
    assert src[15:19] == ["215"] * 4


def test_fill_does_not_use_station_outside_its_window():
    switch = datetime(2014, 1, 1, tzinfo=UTC)
    primary = [None if 2 <= i < 8 else 1.0 + 0.1 * i for i in range(24)]
    new = frame(215, [3.0 + 0.1 * i for i in range(24)])
    out = fill(frame(330, primary), [(new, switch, None)])
    assert out["fh"].to_list()[2:8] == [None] * 6  # 6 h gap before 215's window: stays null


def _decade(y: int, value: float, null_hours: int) -> pl.DataFrame:
    s, _ = year_bounds(y - 10)
    _, e = year_bounds(y)
    n = int((e - s).total_seconds() // 3600)
    utc = hours(n, s)
    in_window = utc < year_bounds(y)[0]
    w = np.where(in_window.to_numpy(), value, 1000.0)
    w = w.astype(object)
    w[:null_hours] = None
    return pl.DataFrame({"utc": utc, "wind_mw": pl.Series(list(w), dtype=pl.Float64)})


def test_p50_excludes_nulls_and_counts_them():
    h = _decade(2025, 4.7, null_hours=100)
    r = p50(h, 2025)
    assert r.mean_mw == pytest.approx(4.7)
    assert r.excluded_hours == 100


def test_test_year_raises_on_unfilled():
    s, e = year_bounds(2025)
    utc = hours(int((e - s).total_seconds() // 3600), s)
    w = [1.0] * len(utc)
    ok = pl.DataFrame({"utc": utc, "wind_mw": w})
    assert wind.test_year_mw(ok, 2025).height == 8760
    w[500] = None
    with pytest.raises(FillGapError):
        wind.test_year_mw(
            pl.DataFrame({"utc": utc, "wind_mw": pl.Series(w, dtype=pl.Float64)}), 2025
        )
