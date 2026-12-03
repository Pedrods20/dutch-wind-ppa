"""KNMI hourly wind observations and the modelled park output."""

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
import polars as pl

from .config import (
    CALIBRATION_YEARS,
    CUT_IN,
    CUT_OUT,
    FILL_OLD,
    FILL_RECENT,
    FILL_SWITCH_YEAR,
    HUB_MULT,
    MAX_INTERP_HOURS,
    PARK_MW,
    RATED,
    STATION,
    YEARS,
)
from .fetch import get_bytes
from .prices import year_bounds

UTC = timezone.utc
KNMI_URL = (
    "https://cdn.knmi.nl/knmi/map/page/klimatologie/gegevens/uurgegevens/uurgeg_{st}_{period}.zip"
)
PERIODS = ("2001-2010", "2011-2020", "2021-2030")


class FillGapError(ValueError):
    pass


@dataclass(frozen=True)
class P50:
    mean_mw: float
    excluded_hours: int


def parse_knmi(text: str) -> pl.DataFrame:
    """Parse a KNMI `uurgeg` file into [utc, station, fh] with fh in m/s.

    KNMI's HH runs 1-24 and marks the hour ending at HH UTC, so the interval
    starts at date + (HH - 1) hours. FH is in 0.1 m/s; blanks become null.
    """
    lines = text.splitlines()
    head = next(i for i, line in enumerate(lines) if line.startswith("# STN,YYYYMMDD"))
    fields = [f.strip() for f in lines[head].removeprefix("# ").split(",")]
    i_stn, i_date, i_hh, i_fh = (fields.index(f) for f in ("STN", "YYYYMMDD", "HH", "FH"))
    stn, date, hh, fh = [], [], [], []
    for row in csv.reader(io.StringIO("\n".join(lines[head + 1 :]))):
        if len(row) <= i_fh or not row[i_date].strip():
            continue
        stn.append(int(row[i_stn]))
        date.append(row[i_date].strip())
        hh.append(int(row[i_hh]))
        v = row[i_fh].strip()
        fh.append(int(v) / 10 if v else None)
    raw = pl.DataFrame(
        {
            "date": date,
            "hh": hh,
            "station": pl.Series(stn, dtype=pl.Int32),
            "fh": pl.Series(fh, dtype=pl.Float64),
        }
    )
    utc = pl.col("date").str.strptime(pl.Datetime("us", "UTC"), "%Y%m%d") + pl.duration(
        hours=pl.col("hh") - 1
    )
    return raw.select(utc.alias("utc"), "station", "fh")


def power_mw(fh_m_s: np.ndarray, park_mw: float = PARK_MW) -> np.ndarray:
    """Park output from station wind speed: hub = 1.4 x FH, cubic to rated, cut-out at 25."""
    v = HUB_MULT * np.asarray(fh_m_s, dtype=float)
    share = np.clip((v**3 - CUT_IN**3) / (RATED**3 - CUT_IN**3), 0.0, 1.0)
    return np.where(v >= CUT_OUT, 0.0, park_mw * share)


def _check_zip(blob: bytes) -> None:
    """A KNMI archive must be a readable zip holding exactly one file."""
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            if len(z.namelist()) != 1 or z.testzip() is not None:
                raise ValueError("unexpected KNMI archive contents")
    except zipfile.BadZipFile as err:
        raise ValueError("not a zip archive") from err


def load_station(station: int) -> pl.DataFrame:
    """All hourly observations for a station across KNMI's decade archives."""
    parts = []
    for period in PERIODS:
        blob = get_bytes(
            KNMI_URL.format(st=station, period=period),
            f"knmi_{station}_{period}.zip",
            validate=_check_zip,
        )
        if blob is None:  # e.g. 215 has no 2001-2010 archive
            continue
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            (name,) = z.namelist()
            parts.append(parse_knmi(z.read(name).decode("latin-1")))
    df = pl.concat(parts).filter(pl.col("station") == station)
    return df.unique("utc", keep="first").sort("utc")


def _fit(primary: pl.DataFrame, other: pl.DataFrame) -> tuple[float, float]:
    both = primary.join(other, on="utc", suffix="_f").drop_nulls(["fh", "fh_f"])
    slope, intercept = np.polyfit(both["fh_f"].to_numpy(), both["fh"].to_numpy(), deg=1)
    return float(intercept), float(slope)


def fill(
    primary: pl.DataFrame,
    fills: list[tuple[pl.DataFrame, datetime | None, datetime | None]],
) -> pl.DataFrame:
    """Fill missing primary hours from neighbour stations, then short gaps by interpolation.

    `primary` must be a contiguous hourly grid [utc, station, fh] with nulls where
    the station did not report. Each fill station gets an OLS fit
    fh_primary = a + b * fh_fill over every hour both report, and is applied
    only to missing hours inside its [valid_from, valid_to) window. Remaining
    gaps of MAX_INTERP_HOURS or less are interpolated linearly; longer ones stay null.
    """
    station = (
        str(primary["station"].drop_nulls()[0]) if primary["station"].drop_nulls().len() else ""
    )
    out = primary.select("utc", "fh").with_columns(
        filled=pl.lit(False), source=pl.when(pl.col("fh").is_not_null()).then(pl.lit(station))
    )
    for other, valid_from, valid_to in fills:
        a, b = _fit(out.filter(~pl.col("filled")), other.select("utc", "fh"))
        name = str(other["station"][0])
        out = out.join(other.select("utc", pl.col("fh").alias("fh_f")), on="utc", how="left")
        ok = pl.col("fh").is_null() & pl.col("fh_f").is_not_null()
        if valid_from is not None:
            ok &= pl.col("utc") >= valid_from
        if valid_to is not None:
            ok &= pl.col("utc") < valid_to
        out = out.with_columns(
            fh=pl.when(ok).then((a + b * pl.col("fh_f")).clip(lower_bound=0.0)).otherwise("fh"),
            filled=pl.col("filled") | ok,
            source=pl.when(ok).then(pl.lit(name)).otherwise("source"),
        ).drop("fh_f")

    # Length of each null run, to interpolate only the short ones.
    run = pl.col("fh").is_not_null().cum_sum()
    out = out.with_columns(
        gap=pl.col("fh").is_null().sum().over(run), interp=pl.col("fh").interpolate()
    )
    short = (
        pl.col("fh").is_null()
        & pl.col("interp").is_not_null()
        & (pl.col("gap") <= MAX_INTERP_HOURS)
    )
    return out.with_columns(
        fh=pl.when(short).then("interp").otherwise("fh"),
        filled=pl.col("filled") | short,
        source=pl.when(short).then(pl.lit("interp")).otherwise("source"),
    ).select("utc", "fh", "filled", "source")


def hourly_mw() -> pl.DataFrame:
    """Gap-filled station-330 wind and modelled 10 MW output, every hour from
    the first calibration year to the end of the last test year."""
    start = year_bounds(YEARS[0] - CALIBRATION_YEARS)[0]
    end = year_bounds(YEARS[-1])[1]
    grid = pl.DataFrame(
        {
            "utc": pl.datetime_range(
                start, end - timedelta(hours=1), "1h", eager=True, time_zone="UTC"
            )
        }
    )
    primary = grid.join(load_station(STATION), on="utc", how="left").with_columns(
        station=pl.lit(STATION, dtype=pl.Int32)
    )
    switch = datetime(FILL_SWITCH_YEAR, 1, 1, tzinfo=UTC)
    out = fill(
        primary,
        [(load_station(FILL_RECENT), switch, None), (load_station(FILL_OLD), None, switch)],
    )
    fh = out["fh"].to_numpy().astype(float)  # nulls become NaN
    mw = power_mw(np.nan_to_num(fh))
    return out.with_columns(wind_mw=pl.Series(np.where(np.isnan(fh), np.nan, mw))).with_columns(
        wind_mw=pl.col("wind_mw").fill_nan(None)
    )


def p50(hourly: pl.DataFrame, y: int) -> P50:
    """Mean modelled output over the ten delivery years before Y, nulls excluded."""
    start = year_bounds(y - CALIBRATION_YEARS)[0]
    end = year_bounds(y)[0]
    w = hourly.filter((pl.col("utc") >= start) & (pl.col("utc") < end))["wind_mw"]
    return P50(mean_mw=float(w.mean()), excluded_hours=int(w.null_count()))


def test_year_mw(hourly: pl.DataFrame, y: int) -> pl.DataFrame:
    """Hourly output for test year Y; every hour must be observed or filled."""
    start, end = year_bounds(y)
    df = hourly.filter((pl.col("utc") >= start) & (pl.col("utc") < end))
    gaps = df["wind_mw"].null_count()
    if gaps:
        raise FillGapError(f"{gaps} unfilled wind hours in delivery year {y}")
    return df


test_year_mw.__test__ = False  # not a pytest test, despite the name
