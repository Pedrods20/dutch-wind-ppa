import numpy as np
import pytest

from dutch_ppa.settle import (
    all_in,
    apply_clause,
    capture,
    clause_uplift,
    hourly_match,
    premium,
    settle,
)

P = np.array([50.0, -20.0, 0.0, 100.0])
DT = np.full(4, 0.25)
L = np.full(4, 3.0)

rng = np.random.default_rng(7)
N = 96
PR = rng.normal(60, 40, N)
PR[:10] = -rng.uniform(1, 50, 10)
DTR = np.full(N, 0.25)
WR = rng.uniform(0, 6, N)
LR = np.full(N, 3.0)
BLK = np.full(N, 3.0)


def test_mw_to_mwh_and_cost():
    s = settle(P, DT, L, np.array([4.0, 4.0, 0.0, 3.0]), k=60)
    assert s.contract_mwh.tolist() == [1.0, 1.0, 0.0, 0.75]
    assert s.contract_eur.tolist() == [60.0, 60.0, 0.0, 45.0]
    assert s.spot_eur.tolist() == [50 * -0.25, -20 * -0.25, 0.0, 0.0]  # surplus at -20 costs +5
    assert s.bought_mwh == 0.75 and s.sold_mwh == 0.5
    assert s.total_eur == pytest.approx(165.0 - 12.5 + 5.0)


def test_break_even_equalises_cost():
    pr = premium(PR, DTR, LR, WR, BLK, k=60)
    c_block_at_premium = settle(PR, DTR, LR, BLK, k=60 + pr.total).total_eur
    assert c_block_at_premium == pytest.approx(pr.c_ppa, rel=1e-12)


@pytest.mark.parametrize("k", [0.0, 60.0, 200.0])
def test_shape_plus_volume_equals_total_and_shape_is_k_independent(k):
    pr = premium(PR, DTR, LR, WR, BLK, k=k)
    ref = premium(PR, DTR, LR, WR, BLK, k=60.0)
    assert pr.shape + pr.volume == pytest.approx(pr.total, rel=1e-12)
    assert pr.shape == pytest.approx(ref.shape, rel=1e-12)


def test_shape_equals_baseload_minus_capture_when_flat_block():
    pr = premium(PR, DTR, LR, WR, BLK, k=60)
    baseload, cap_price, _ = capture(PR, DTR, WR)
    assert pr.shape == pytest.approx(baseload - cap_price, rel=1e-12)


def test_premium_independent_of_load_profile():
    other = rng.uniform(0, 8, N)
    a = premium(PR, DTR, LR, WR, BLK, k=60)
    b = premium(PR, DTR, other, WR, BLK, k=60)
    assert a.total == pytest.approx(b.total, rel=1e-12)
    assert a.c_ppa != pytest.approx(b.c_ppa)


def test_clause_keeps_zero_price_and_drops_negative():
    assert apply_clause(P, np.full(4, 5.0)).tolist() == [5.0, 0.0, 5.0, 5.0]


def test_clause_uplift_makes_buyer_indifferent():
    k = 60.0
    up = clause_uplift(PR, DTR, WR, k)
    assert up > 0
    c_plain = settle(PR, DTR, LR, WR, k).total_eur
    c_clause = settle(PR, DTR, LR, apply_clause(PR, WR), k + up).total_eur
    assert c_clause == pytest.approx(c_plain, rel=1e-12)


def test_all_in_adds_fee_and_subtracts_go():
    pr = premium(PR, DTR, LR, WR, BLK, k=60)
    assert all_in(pr, b=3.0, g=1.0) == pytest.approx(pr.total + 3.0 * pr.v_ppa / pr.v_block - 1.0)
    assert all_in(pr, b=0.0, g=0.0) == pytest.approx(pr.total)


def test_hourly_match_caps_at_load():
    key = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    dt = np.full(8, 0.25)
    load = np.full(8, 3.0)
    ppa = np.array([6.0] * 4 + [0.0] * 4)  # 2x load in hour 0, nothing in hour 1
    assert hourly_match(key, dt, load, ppa) == pytest.approx(0.5)


def test_hourly_match_sums_quarter_hours_before_capping():
    key = np.array([0, 0, 0, 0])
    dt = np.full(4, 0.25)
    load = np.full(4, 3.0)
    ppa = np.array([6.0, 6.0, 0.0, 0.0])  # hour total equals load: full match
    assert hourly_match(key, dt, load, ppa) == pytest.approx(1.0)


def test_capture_rate():
    base, cap, rate = capture(np.array([10.0, 30.0]), np.ones(2), np.array([3.0, 1.0]))
    assert base == 20.0 and cap == 15.0 and rate == 0.75
