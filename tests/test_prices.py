import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from dutch_ppa.prices import PriceDataError, price_url, validate, year_bounds

FIX = Path(__file__).parent / "fixtures"
UTC = timezone.utc
LIC = "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from Bundesnetzagentur | SMARD.de"


def ts(*parts) -> int:
    return int(datetime(*parts, tzinfo=UTC).timestamp())


# Synthetic window across the 2025-10-01 granularity switch (2025-09-30T22:00Z).
START, SWITCH, END = ts(2025, 9, 30, 20), ts(2025, 9, 30, 22), ts(2025, 9, 30, 23)


def window() -> dict:
    stamps = [START, START + 3600] + [SWITCH + 900 * i for i in range(4)]
    return {"license_info": LIC, "unix_seconds": stamps, "price": [10.0] * len(stamps)}


def check(raw):
    validate(raw, datetime.fromtimestamp(START, UTC), datetime.fromtimestamp(END, UTC))


def test_year_bounds_dst():
    assert year_bounds(2025) == (
        datetime(2025, 9, 30, 22, tzinfo=UTC),
        datetime(2026, 9, 30, 22, tzinfo=UTC),
    )
    assert year_bounds(2015)[0] == datetime(2015, 9, 30, 22, tzinfo=UTC)
    s, e = year_bounds(2015)
    assert (e - s).total_seconds() / 3600 == 8784  # 2016 is a leap year


def test_price_url():
    assert price_url(2025).endswith("bzn=NL&start=2025-10-01&end=2026-09-30")


def test_validate_accepts_synthetic_window():
    check(window())


def _mutations():
    raw = window()
    missing = copy.deepcopy(raw)
    del missing["unix_seconds"][3], missing["price"][3]
    dup = copy.deepcopy(raw)
    dup["unix_seconds"][3] = dup["unix_seconds"][2]
    null = copy.deepcopy(raw)
    null["price"][1] = None
    fine_before = copy.deepcopy(raw)
    fine_before["unix_seconds"] = [START + 900 * i for i in range(8)] + raw["unix_seconds"][2:]
    fine_before["price"] = [1.0] * len(fine_before["unix_seconds"])
    coarse_after = copy.deepcopy(raw)
    coarse_after["unix_seconds"] = [START, START + 3600, SWITCH]
    coarse_after["price"] = [1.0] * 3
    lic = copy.deepcopy(raw)
    lic["license_info"] = "Bundesnetzagentur | SMARD.de"
    ragged = copy.deepcopy(raw)
    ragged["price"] = ragged["price"][:-1]
    return {
        "missing": missing,
        "duplicate": dup,
        "null": null,
        "900s_before_switch": fine_before,
        "3600s_after_switch": coarse_after,
        "licence": lic,
        "ragged": ragged,
    }


@pytest.mark.parametrize("case", list(_mutations()))
def test_validate_rejects(case):
    with pytest.raises(PriceDataError):
        check(_mutations()[case])


def test_validate_accepts_fixture_window():
    raw = json.loads((FIX / "pilot_prices.json").read_text())
    validate(raw, datetime(2026, 6, 27, 22, tzinfo=UTC), datetime(2026, 6, 29, 22, tzinfo=UTC))


def test_validate_ignores_points_outside_window():
    raw = window()
    raw["unix_seconds"] = [START - 3600, *raw["unix_seconds"], END]
    raw["price"] = [1.0, *raw["price"], 1.0]
    check(raw)
