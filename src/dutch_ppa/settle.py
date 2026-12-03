"""Settlement maths for a buyer holding either a wind PPA or a flat block.

Every function works on aligned numpy arrays, one element per interval
(hour or quarter-hour). Power is in MW, `dt_h` is the interval length in
hours, prices are EUR/MWh. The buyer settles any residual against load at the
day-ahead price, buying shortfalls and selling surpluses at the same price.
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Settlement:
    contract_mwh: np.ndarray
    contract_eur: np.ndarray
    spot_mwh: np.ndarray  # load - contract: positive = bought, negative = sold
    spot_eur: np.ndarray

    @property
    def total_eur(self) -> float:
        return float(self.contract_eur.sum() + self.spot_eur.sum())

    @property
    def bought_mwh(self) -> float:
        return float(np.clip(self.spot_mwh, 0, None).sum())

    @property
    def sold_mwh(self) -> float:
        return float(np.clip(-self.spot_mwh, 0, None).sum())


@dataclass(frozen=True)
class Premium:
    total: float  # break-even block premium, EUR/MWh of block volume
    shape: float
    volume: float
    v_ppa: float
    v_block: float
    c_ppa: float
    c_block: float


def settle(price, dt_h, load_mw, contract_mw, k: float) -> Settlement:
    contract_mwh = contract_mw * dt_h
    spot_mwh = load_mw * dt_h - contract_mwh
    return Settlement(contract_mwh, k * contract_mwh, spot_mwh, price * spot_mwh)


def premium(price, dt_h, load_mw, ppa_mw, block_mw, k: float) -> Premium:
    """Premium on the block strike that makes both structures cost the same."""
    v_ppa = float((ppa_mw * dt_h).sum())
    v_block = float((block_mw * dt_h).sum())
    c_ppa = settle(price, dt_h, load_mw, ppa_mw, k).total_eur
    c_block = settle(price, dt_h, load_mw, block_mw, k).total_eur
    # PPA rescaled to the block's volume isolates the delivery shape.
    c_star = settle(price, dt_h, load_mw, ppa_mw * v_block / v_ppa, k).total_eur
    return Premium(
        total=(c_ppa - c_block) / v_block,
        shape=(c_star - c_block) / v_block,
        volume=(c_ppa - c_star) / v_block,
        v_ppa=v_ppa,
        v_block=v_block,
        c_ppa=c_ppa,
        c_block=c_block,
    )


def apply_clause(price, ppa_mw) -> np.ndarray:
    """Negative-price clause: no delivery while the price is strictly below zero."""
    return np.where(price < 0, 0.0, ppa_mw)


def clause_uplift(price, dt_h, ppa_mw, k: float) -> float:
    """Extra strike the buyer can pay for the clause and still break even."""
    neg = price < 0
    saved = float(((k - price) * ppa_mw * dt_h)[neg].sum())
    v_clause = float((apply_clause(price, ppa_mw) * dt_h).sum())
    return saved / v_clause


def all_in(p: Premium, b: float, g: float) -> float:
    """Premium after a balancing fee b on PPA volume and GO cost g on block volume."""
    return p.total + b * p.v_ppa / p.v_block - g


def hourly_match(hour_key, dt_h, load_mw, ppa_mw) -> float:
    """Share of load energy covered by PPA energy in the same clock hour."""
    _, idx = np.unique(hour_key, return_inverse=True)
    load_h = np.bincount(idx, weights=load_mw * dt_h)
    ppa_h = np.bincount(idx, weights=ppa_mw * dt_h)
    return float(np.minimum(load_h, ppa_h).sum() / load_h.sum())


def capture(price, dt_h, gen_mw) -> tuple[float, float, float]:
    """Time-weighted baseload, generation-weighted capture price and their ratio."""
    baseload = float((price * dt_h).sum() / dt_h.sum())
    cap = float((price * gen_mw * dt_h).sum() / (gen_mw * dt_h).sum())
    return baseload, cap, cap / baseload
