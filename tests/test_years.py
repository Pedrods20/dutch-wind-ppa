from datetime import datetime, timedelta, timezone

import numpy as np
import polars as pl
import pytest

from dutch_ppa.years import build_frame, drop_filled_days, evaluate, max_coverage

UTC = timezone.utc
# Two Amsterdam days in summer (CEST): 2026-06-27T22:00Z to 2026-06-29T22:00Z.
START = datetime(2026, 6, 27, 22, tzinfo=UTC)


def synthetic(price=None, wind=5.0, filled_hours=(), quarter=True) -> pl.DataFrame:
    step = 900 if quarter else 3600
    n = 48 * 3600 // step
    utc = pl.datetime_range(
        START, START + timedelta(seconds=step * (n - 1)), f"{step}s", eager=True, time_zone="UTC"
    )
    p = np.linspace(-10, 90, n) if price is None else np.asarray(price, dtype=float)
    prices = pl.DataFrame({"utc": utc, "price": p, "dt_h": np.full(n, step / 3600)})
    hours = pl.datetime_range(START, START + timedelta(hours=47), "1h", eager=True, time_zone="UTC")
    w = np.full(48, wind) if np.isscalar(wind) else np.asarray(wind, dtype=float)
    hourly = pl.DataFrame(
        {
            "utc": hours,
            "wind_mw": w,
            "filled": [i in filled_hours for i in range(48)],
            "source": ["330"] * 48,
        }
    )
    return build_frame(prices, hourly)


def test_frame_columns_and_local_month():
    df = synthetic()
    assert df.columns == ["utc", "local", "price", "dt_h", "wind_mw", "filled", "hour_key", "month"]
    assert df.height == 192
    assert df["local"][0].hour == 0 and df["month"][0] == 6
    assert df["hour_key"].n_unique() == 48


def test_max_coverage_caps_share():
    assert max_coverage(4.0) == pytest.approx(1.30)
    assert max_coverage(6.0) == pytest.approx(1.50)
    r = evaluate(synthetic(), 4.0, coverage=1.30)
    assert r.max_coverage == pytest.approx(1.30)
    assert r.s == pytest.approx(1.30 * 3 / 4.0) and r.s <= 1


def test_evaluate_raises_when_coverage_exceeds_max():
    with pytest.raises(ValueError):
        evaluate(synthetic(), 4.0, coverage=1.35)


def test_sensitivity_drops_whole_local_days_with_filled_hours():
    # Hour index 24 is 2026-06-28T22:00Z = 2026-06-29 00:00 local: the second local day.
    df = synthetic(filled_hours=(24,))
    kept = drop_filled_days(df)
    assert kept.height == 96
    assert kept["local"].dt.date().unique().to_list() == [datetime(2026, 6, 28).date()]


def test_neg_hours_counts_hour_equivalents():
    p = np.full(192, 40.0)
    p[10:14] = -5.0  # four negative quarter-hours
    r = evaluate(synthetic(price=p), 6.0)
    assert r.neg_hours == pytest.approx(1.0)
    assert r.neg_share == pytest.approx(1.0 / 48)


def test_annual_match_is_realised_over_load():
    r = evaluate(synthetic(wind=5.0), 4.0)  # s = 3/4, realised 5 MW -> 3.75 MW vs 3 MW load
    assert r.annual_match == pytest.approx(1.25)
    assert r.hourly_match == pytest.approx(1.0)


def test_clause_variants_and_filled_hours():
    r = evaluate(synthetic(filled_hours=(0, 1)), 6.0)
    assert r.filled_hours == pytest.approx(2.0)
    assert r.uplift > 0
    assert r.premium_clause < r.premium.total  # clause cuts PPA cost at negative prices
    rc = evaluate(synthetic(), 6.0, clause=True)
    assert rc.premium.total == pytest.approx(r.premium_clause)


def test_premium_same_for_both_profiles_but_exposure_differs():
    a = evaluate(synthetic(wind=np.linspace(0, 10, 48)), 6.0, profile="flat")
    b = evaluate(synthetic(wind=np.linspace(0, 10, 48)), 6.0, profile="day_peak")
    assert a.premium.total == pytest.approx(b.premium.total)
    assert a.ppa_bought != pytest.approx(b.ppa_bought)


def test_top_months_ranks_by_spot_and_skips_zero_spot():
    from dutch_ppa.years import top_months

    mon = pl.DataFrame(
        {
            "year": ["2025-26"] * 6,
            "month": [1, 2, 3, 1, 2, 3],
            "structure": ["ppa"] * 3 + ["block"] * 3,
            "contract_eur": [10.0] * 6,
            "spot_eur": [5.0, 50.0, 20.0, 0.0, 0.0, 0.0],
        }
    )
    top = top_months(mon, n=2)
    assert top["month"].to_list() == [2, 3]
    assert top["structure"].to_list() == ["ppa", "ppa"]
    assert top["total_eur"].to_list() == [60.0, 30.0]
