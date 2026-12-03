import json
from pathlib import Path

from dutch_ppa.pilot import run

FIX = Path(__file__).parent / "fixtures"


def test_pilot_reproduces():
    prices = json.loads((FIX / "pilot_prices.json").read_text())
    knmi = (FIX / "knmi_330_20260628.txt").read_text(encoding="latin-1")
    r = run(prices, knmi)
    assert round(r["volume"], 2) == 183.33
    assert round(r["cost_ppa"], 2) == 9382.47
    assert round(r["cost_block"], 2) == 6488.63
    assert round(r["premium"], 2) == 15.78
