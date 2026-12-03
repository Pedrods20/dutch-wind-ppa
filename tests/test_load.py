from datetime import datetime, timedelta, timezone

import numpy as np

from dutch_ppa.load import day_peak, flat


def _utc(*stamps: str) -> np.ndarray:
    return np.array(stamps, dtype="datetime64[s]")


def test_day_peak_local_hours():
    # 2026-06-28 is CEST (UTC+2): 06:00Z is 08:00 local, 05:45Z is 07:45 local.
    assert day_peak(_utc("2026-06-28T06:00:00")).tolist() == [4.0]
    assert day_peak(_utc("2026-06-28T05:45:00")).tolist() == [2.0]
    # 17:45Z = 19:45 local still peak; 18:00Z = 20:00 local is off-peak.
    assert day_peak(_utc("2026-06-28T17:45:00", "2026-06-28T18:00:00")).tolist() == [4.0, 2.0]
    # Winter, CET (UTC+1): 07:00Z is 08:00 local.
    assert day_peak(_utc("2026-01-15T07:00:00", "2026-01-15T06:00:00")).tolist() == [4.0, 2.0]


def test_flat_is_three_mw():
    assert flat(_utc("2026-01-01T00:00:00", "2026-01-01T01:00:00")).tolist() == [3.0, 3.0]


def test_day_peak_energy_equals_flat_over_delivery_year():
    # 2025-10-01 00:00 Amsterdam (CEST) to 2026-10-01 00:00 Amsterdam: both DST days inside.
    start = datetime(2025, 9, 30, 22, tzinfo=timezone.utc)
    end = datetime(2026, 9, 30, 22, tzinfo=timezone.utc)
    n = int((end - start) / timedelta(hours=1))
    utc = np.datetime64("2025-09-30T22:00:00", "s") + np.arange(n) * np.timedelta64(3600, "s")
    assert n == 8760
    assert day_peak(utc).sum() == flat(utc).sum() == 3.0 * n
