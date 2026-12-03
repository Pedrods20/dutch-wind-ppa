from datetime import datetime, timedelta, timezone

import httpx
import numpy as np
import polars as pl
import pytest

from dutch_ppa.fleet import capture_rate

UTC = timezone.utc
T0 = datetime(2020, 1, 1, tzinfo=UTC)


def prices_hourly(p) -> pl.DataFrame:
    n = len(p)
    utc = pl.datetime_range(T0, T0 + timedelta(hours=n - 1), "1h", eager=True, time_zone="UTC")
    return pl.DataFrame({"utc": utc, "price": np.asarray(p, dtype=float), "dt_h": np.ones(n)})


def client_for(onshore, offshore, step=900, status=200):
    ts = [int(T0.timestamp()) + step * i for i in range(len(onshore))]
    body = {
        "unix_seconds": ts,
        "production_types": [
            {"name": "Solar", "data": [0.0] * len(ts)},
            {"name": "Wind onshore", "data": onshore},
            {"name": "Wind offshore", "data": offshore},
        ],
        "deprecated": False,
    }
    return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(status, json=body)))


def test_capture_rate_from_mixed_resolution(tmp_path):
    # Hour 0: quarter-hours average 100 MW onshore + 100 offshore; hour 1: 300 + 300.
    on = [50.0, 150.0, 100.0, 100.0, 300.0, 300.0, 200.0, 400.0]
    off = [100.0] * 4 + [300.0] * 4
    r = capture_rate(2019, prices_hourly([10.0, 30.0]), client_for(on, off), raw=tmp_path)
    # baseload 20; capture = (10*200 + 30*600) / 800 = 25
    assert r == pytest.approx(25 / 20)


def test_hourly_generation_onto_quarter_hour_prices(tmp_path):
    utc = pl.datetime_range(T0, T0 + timedelta(minutes=105), "15m", eager=True, time_zone="UTC")
    pq = pl.DataFrame({"utc": utc, "price": [10.0] * 4 + [30.0] * 4, "dt_h": np.full(8, 0.25)})
    r = capture_rate(2019, pq, client_for([100.0, 300.0], [100.0, 300.0], step=3600), raw=tmp_path)
    assert r == pytest.approx(25 / 20)


def test_returns_none_below_coverage(tmp_path):
    on = [100.0] * 40
    on[:3] = [None] * 3  # 3 of 40 quarter-hours missing -> hour 0 has data, but
    off = [100.0] * 40
    off[4:8] = [None] * 4  # hour 1 has no offshore at all -> 1 of 10 hours uncovered
    r = capture_rate(2019, prices_hourly(np.arange(10.0) + 1), client_for(on, off), raw=tmp_path)
    assert r is None


def test_returns_none_when_unavailable(tmp_path):
    r = capture_rate(
        2019, prices_hourly([1.0, 2.0]), client_for([1.0], [1.0], status=404), raw=tmp_path
    )
    assert r is None


def test_network_failure_is_raised_not_swallowed(tmp_path):
    def handler(request):
        raise httpx.ConnectError("down", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.ConnectError):
        capture_rate(2019, prices_hourly([1.0, 2.0]), client, raw=tmp_path, sleep=lambda s: None)


def test_malformed_response_is_raised(tmp_path):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"oops": 1}))
    )
    with pytest.raises(ValueError):
        capture_rate(2019, prices_hourly([1.0, 2.0]), client, raw=tmp_path, sleep=lambda s: None)
