"""NL day-ahead prices from Energy-Charts, validated per delivery year."""

from datetime import datetime, timezone

import httpx
import numpy as np
import polars as pl

from .config import TZ, label
from .fetch import get_json

UTC = timezone.utc
BASE_URL = "https://api.energy-charts.info/price?bzn=NL"
# NL day-ahead moved from hourly to 15-minute products for delivery 2025-10-01.
SWITCH = datetime(2025, 10, 1, tzinfo=TZ).astimezone(UTC)
LICENCE_MARKS = ("CC BY 4.0", "SMARD")


class PriceDataError(ValueError):
    pass


def year_bounds(y: int) -> tuple[datetime, datetime]:
    """Delivery year Y: Y-10-01 00:00 to (Y+1)-10-01 00:00 Amsterdam, in UTC."""
    return (
        datetime(y, 10, 1, tzinfo=TZ).astimezone(UTC),
        datetime(y + 1, 10, 1, tzinfo=TZ).astimezone(UTC),
    )


def price_url(y: int) -> str:
    return f"{BASE_URL}&start={y}-10-01&end={y + 1}-09-30"


def _expected(start: datetime, end: datetime) -> list[int]:
    s, e, sw = (int(t.timestamp()) for t in (start, end, SWITCH))
    before = list(range(s, min(e, sw), 3600)) if s < sw else []
    after = list(range(max(s, sw), e, 900)) if e > sw else []
    return before + after


def validate(raw: dict, start_utc: datetime, end_utc: datetime) -> None:
    lic = raw.get("license_info") or ""
    if not all(m in lic for m in LICENCE_MARKS):
        raise PriceDataError(f"Unexpected license_info: {lic!r}")
    ts, price = raw.get("unix_seconds"), raw.get("price")
    if not ts or price is None or len(ts) != len(price):
        raise PriceDataError("unix_seconds and price are missing or of different length")
    s, e = int(start_utc.timestamp()), int(end_utc.timestamp())
    pairs = [(t, p) for t, p in zip(ts, price, strict=True) if s <= t < e]
    got = [t for t, _ in pairs]
    if len(set(got)) != len(got):
        raise PriceDataError("Duplicate timestamps")
    want = _expected(start_utc, end_utc)
    if got != want:
        missing = sorted(set(want) - set(got))[:3]
        extra = sorted(set(got) - set(want))[:3]
        raise PriceDataError(
            f"Interval grid mismatch ({len(got)} vs {len(want)} expected): "
            f"missing {missing}, unexpected {extra}"
        )
    if any(p is None for _, p in pairs):
        raise PriceDataError("Null price")


def load_year(y: int, client: httpx.Client | None = None) -> pl.DataFrame:
    start, end = year_bounds(y)
    raw = get_json(
        price_url(y), f"price_NL_{label(y)}.json", lambda r: validate(r, start, end), client
    )
    s, e = int(start.timestamp()), int(end.timestamp())
    ts = np.array(raw["unix_seconds"], dtype=np.int64)
    keep = (ts >= s) & (ts < e)
    ts = ts[keep]
    price = np.array(raw["price"], dtype=float)[keep]
    dt_h = np.where(ts < int(SWITCH.timestamp()), 1.0, 0.25)
    return pl.DataFrame(
        {
            "utc": pl.Series(ts * 1_000_000).cast(pl.Datetime("us", "UTC")),
            "price": price,
            "dt_h": dt_h,
        }
    )
