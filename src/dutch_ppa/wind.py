"""KNMI hourly wind observations and the modelled park output."""

import csv
import io

import numpy as np
import polars as pl

from .config import CUT_IN, CUT_OUT, HUB_MULT, PARK_MW, RATED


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
