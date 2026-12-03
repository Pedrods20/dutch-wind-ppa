"""Hypothetical buyer load profiles on UTC interval starts."""

import numpy as np
import polars as pl

from .config import LOAD_MW, OFFPEAK_MW, PEAK_END, PEAK_MW, PEAK_START


def local_hour(utc: np.ndarray) -> np.ndarray:
    s = pl.Series(utc.astype("datetime64[us]")).dt.replace_time_zone("UTC")
    return s.dt.convert_time_zone("Europe/Amsterdam").dt.hour().to_numpy()


def flat(utc: np.ndarray) -> np.ndarray:
    return np.full(len(utc), LOAD_MW)


def day_peak(utc: np.ndarray) -> np.ndarray:
    """4 MW from 08:00 to 20:00 Amsterdam clock time, 2 MW otherwise."""
    h = local_hour(utc)
    return np.where((h >= PEAK_START) & (h < PEAK_END), PEAK_MW, OFFPEAK_MW)
