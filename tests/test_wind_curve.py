from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from dutch_ppa.wind import parse_knmi, power_mw

FIX = Path(__file__).parent / "fixtures"


def test_power_curve():
    # hub = 1.4 x station: 0, 2.996 (below cut-in), 7.0, 12.012 (rated), 24.99, 25.2 (cut-out)
    out = power_mw(np.array([0.0, 2.14, 5.0, 8.58, 17.85, 18.0]))
    assert out[0] == 0.0 and out[1] == 0.0
    assert out[2] == pytest.approx(10 * (7.0**3 - 27) / (12**3 - 27))
    assert out[3] == 10.0 and out[4] == 10.0
    assert out[5] == 0.0


def test_power_curve_scales_with_park_size():
    assert power_mw(np.array([10.0]), park_mw=4.0).tolist() == [4.0]


def test_parse_hour_ending():
    df = parse_knmi((FIX / "knmi_330_20260628.txt").read_text(encoding="latin-1"))
    first = df.row(0, named=True)
    assert first["utc"] == datetime(2026, 6, 27, 0, tzinfo=timezone.utc)  # HH=1
    assert first["station"] == 330
    assert first["fh"] == pytest.approx(3.0)  # FH=30 in 0.1 m/s
    assert df.height == 96
    assert df["utc"].to_list()[-1] == datetime(2026, 6, 30, 23, tzinfo=timezone.utc)  # HH=24


def test_parse_blank_fh_is_null():
    text = "# STN,YYYYMMDD,   HH,   DD,   FH,   FF\n\n  330,20260513,    5,  230,     ,   40\n"
    df = parse_knmi(text)
    assert df["fh"].to_list() == [None]
