"""Write processed data, the site's data files and the simulator statistics."""

import io
import json
import math
from pathlib import Path

import numpy as np
import polars as pl

from . import fleet, load, pilot, wind, years
from .config import (
    B_FEE,
    CALIBRATION_YEARS,
    DETAIL_YEAR,
    G_GO,
    K_REF,
    LOAD_MW,
    PROCESSED,
    ROOT,
    SITE_DATA,
    YEARS,
    label,
)
from .years import coverage_grid, drop_filled_days, evaluate, max_coverage

RETRIEVED = "2026-12-03"
FLOAT_DP = 6
DT_FMT = "%Y-%m-%dT%H:%M:%S%:z"
DETAIL = label(DETAIL_YEAR)
RECENT = 5  # headline range: the five most recent delivery years
GRID_FIELDS = ("ppa_bought", "ppa_sold", "blk_bought", "blk_sold", "hourly_match")


def sums(df: pl.DataFrame) -> dict:
    """Per-year sums from which every cost and premium is linear in coverage."""
    p, dt, _, w, _ = years.arrays(df)
    peak = load.day_peak(df["utc"].dt.replace_time_zone(None).to_numpy())
    pos = p >= 0
    return {
        "H": float(dt.sum()),
        "P": float((p * dt).sum()),
        "PLpeak": float((p * peak * dt).sum()),
        "W": float((w * dt).sum()),
        "PW": float((p * w * dt).sum()),
        "Wpos": float((w * dt)[pos].sum()),
        "PWpos": float((p * w * dt)[pos].sum()),
    }


def grid(df: pl.DataFrame, p50_mw: float) -> dict:
    """Exposure and hourly match, which are not linear in coverage, on the 5 % grid."""
    cmax = max_coverage(p50_mw)
    out = {}
    for profile in ("flat", "day_peak"):
        for clause in (0, 1):
            rows = []
            for c in coverage_grid():
                if c > cmax + 1e-9:
                    break
                r = evaluate(df, p50_mw, coverage=float(c), profile=profile, clause=bool(clause))
                rows.append(
                    {"c": float(c)} | {f: round(getattr(r, f), FLOAT_DP) for f in GRID_FIELDS}
                )
            out[f"{profile}|{clause}"] = rows
    return out


def sim_year(df: pl.DataFrame, p50_mw: float) -> dict:
    r = evaluate(df, p50_mw)
    return {
        "p50": p50_mw,
        "max_coverage": r.max_coverage,
        "baseload": r.baseload,
        "sums": sums(df),
        "grid": grid(df, p50_mw),
    }


def yearly_row(
    y: int, df: pl.DataFrame, p50_mw: float, fleet_cr: float | None, excluded_hours: int = 0
) -> dict:
    r = evaluate(df, p50_mw)
    return {
        "year": label(y),
        "y": y,
        "p50": p50_mw,
        "p50_excluded_hours": excluded_hours,
        "s": r.s,
        "max_coverage": r.max_coverage,
        "baseload": r.baseload,
        "capture_price": r.capture_price,
        "capture_rate": r.capture_rate_model,
        "shape_discount": r.shape_discount,
        "shape": r.premium.shape,
        "volume": r.premium.volume,
        "premium": r.premium.total,
        "all_in": r.all_in,
        "uplift": r.uplift,
        "premium_clause": r.premium_clause,
        "hourly_match": r.hourly_match,
        "annual_match": r.annual_match,
        "neg_intervals": int((df["price"] < 0).sum()),
        "neg_hours": r.neg_hours,
        "neg_share": r.neg_share,
        "filled_hours": r.filled_hours,
        "fleet_capture_rate": fleet_cr,
        "fleet_gap_pp": None if fleet_cr is None else 100 * (r.capture_rate_model - fleet_cr),
    }


def _range(rows: list[dict], key: str) -> list[float]:
    vals = [r[key] for r in rows[-RECENT:]]
    return [min(vals), max(vals)]


def summary(rows: list[dict], df: pl.DataFrame, p50_mw: float, fleet_enabled: bool) -> dict:
    """Headline figures. `rows` are the yearly rows in order; `df` is the detail year."""
    last = rows[-1]
    kept = drop_filled_days(df)
    sens = evaluate(kept, p50_mw)
    days = df["local"].dt.date().n_unique() - kept["local"].dt.date().n_unique()
    return {
        "detail_year": last["year"],
        "k_ref": K_REF,
        "b_ref": B_FEE,
        "g_ref": G_GO,
        "load_mw": LOAD_MW,
        "premium_2025": last["premium"],
        "shape_2025": last["shape"],
        "volume_2025": last["volume"],
        "all_in_2025": last["all_in"],
        "baseload_2025": last["baseload"],
        "capture_rate_2025": last["capture_rate"],
        "shape_discount_2025": last["shape_discount"],
        "uplift_2025": last["uplift"],
        "premium_clause_2025": last["premium_clause"],
        "hourly_match_2025": last["hourly_match"],
        "annual_match_2025": last["annual_match"],
        "p50_2025": p50_mw,
        "s_2025": last["s"],
        "filled_hours_2025": last["filled_hours"],
        "neg_hours_2025": last["neg_hours"],
        "sensitivity_premium_2025": sens.premium.total,
        "sensitivity_shape_2025": sens.premium.shape,
        "sensitivity_days_dropped": int(days),
        "recent_years": [r["year"] for r in rows[-RECENT:]],
        "shape_discount_range_5y": _range(rows, "shape_discount"),
        "premium_range_5y": _range(rows, "premium"),
        "uplift_range_5y": _range(rows, "uplift"),
        "hourly_match_range_5y": _range(rows, "hourly_match"),
        "calibration_years": CALIBRATION_YEARS,
        "fleet_enabled": fleet_enabled,
        "fleet_source": fleet.SOURCE_NOTE,
        "retrieved": RETRIEVED,
    }


# ---------------------------------------------------------------- writing


def _csv(df: pl.DataFrame) -> str:
    buf = io.StringIO()
    df.write_csv(buf, float_precision=FLOAT_DP, datetime_format=DT_FMT)
    return buf.getvalue()


def _json(obj) -> str:
    return json.dumps(obj, indent=1, allow_nan=False) + "\n"


def _clean(obj):
    """Round floats for stable, readable JSON; NaN becomes null."""
    if isinstance(obj, float):
        return None if math.isnan(obj) else round(obj, 9)
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_clean(v) for v in obj]
    return obj


def episode_csv(intervals_csv: str) -> str:
    iv = pl.read_csv(io.StringIO(intervals_csv))
    first, last = (d.isoformat() for d in years.EPISODE)
    ep = iv.filter(pl.col("local").str.slice(0, 10).is_between(pl.lit(first), pl.lit(last))).select(
        "local",
        "price",
        "load_mw",
        "ppa_mw",
        "block_mw",
        (pl.col("load_mw") - pl.col("ppa_mw")).alias("ppa_spot_mw"),
        (pl.col("load_mw") - pl.col("block_mw")).alias("block_spot_mw"),
        "filled",
    )
    return _csv(ep)


def site_files(processed: dict[str, str]) -> dict[str, str]:
    """Site data that derives from processed files alone (checked offline in CI)."""
    monthly = pl.read_csv(io.StringIO(processed["monthly.csv"]))
    return {
        "summary.json": processed["summary.json"],
        "yearly.csv": processed["yearly.csv"],
        f"monthly_{DETAIL}.csv": _csv(monthly.filter(pl.col("year") == DETAIL)),
        "episode.csv": episode_csv(processed[f"intervals_{DETAIL}.csv"]),
    }


def frame_from_intervals(intervals_csv: str) -> pl.DataFrame:
    """Rebuild the detail year's evaluation frame from the committed intervals file."""
    iv = pl.read_csv(io.StringIO(intervals_csv))
    ts = pl.Datetime("us", "UTC")
    return iv.select(
        pl.col("utc").str.to_datetime(DT_FMT, time_unit="us").cast(ts),
        pl.col("local")
        .str.to_datetime(DT_FMT, time_unit="us")
        .dt.convert_time_zone("Europe/Amsterdam"),
        "price",
        "dt_h",
        "wind_mw",
        "filled",
        "hour_key",
        "month",
    )


def generate(hourly: pl.DataFrame | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Run the whole pipeline in memory and return (processed files, site files)."""
    hourly = wind.hourly_mw() if hourly is None else hourly
    rows, sim, monthly = [], {}, []
    detail = None
    for y in YEARS:
        df = years.frame(y, hourly)
        p = wind.p50(hourly, y)
        fl = fleet.capture_rate(y, df.select("utc", "price", "dt_h")) if fleet.ENABLED else None
        rows.append(yearly_row(y, df, p.mean_mw, fl, p.excluded_hours))
        sim[label(y)] = sim_year(df, p.mean_mw)
        monthly.append(years.monthly(years.intervals(df, p.mean_mw), label(y)))
        if y == DETAIL_YEAR:
            detail = (df, p.mean_mw)
    df, p50 = detail
    d = years.detail_2025(df, p50)
    summ = summary(rows, df, p50, fleet.ENABLED)
    summ["top_months"] = (
        d["top_months"].select("structure", "month", "spot_eur", "total_eur").to_dicts()
    )
    fx = ROOT / "tests" / "fixtures"
    summ["pilot"] = pilot.run(
        json.loads((fx / "pilot_prices.json").read_text()),
        (fx / "knmi_330_20260628.txt").read_text(encoding="latin-1"),
    )
    yearly = pl.DataFrame(rows)
    if not fleet.ENABLED:
        yearly = yearly.drop("fleet_capture_rate", "fleet_gap_pp")
    processed = {
        f"intervals_{DETAIL}.csv": _csv(d["intervals"]),
        "hourly_wind.csv": _csv(hourly.select("utc", "fh", "wind_mw", "filled", "source")),
        "monthly.csv": _csv(pl.concat(monthly)),
        "yearly.csv": _csv(yearly),
        "summary.json": _json(_clean(summ)),
    }
    site = site_files(processed)
    site["sim.json"] = _json(
        _clean({"k_ref": K_REF, "b_ref": B_FEE, "g_ref": G_GO, "load_mw": LOAD_MW, "years": sim})
    )
    return processed, site


def write(files: dict[str, str], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8", newline="\n")


def build() -> dict:
    processed, site = generate()
    write(processed, PROCESSED)
    write(site, SITE_DATA)
    return json.loads(processed["summary.json"])


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.exists() else None


def check(offline: bool = False) -> list[str]:
    """Return the committed outputs that differ from what the pipeline produces."""
    if not offline:
        processed, site = generate()
        return [f"processed/{n}" for n, t in processed.items() if _read(PROCESSED / n) != t] + [
            f"site/{n}" for n, t in site.items() if _read(SITE_DATA / n) != t
        ]

    names = ["summary.json", "yearly.csv", "monthly.csv", f"intervals_{DETAIL}.csv"]
    processed = {n: _read(PROCESSED / n) or "" for n in names}
    diffs = [f"site/{n}" for n, t in site_files(processed).items() if _read(SITE_DATA / n) != t]
    sim_text = _read(SITE_DATA / "sim.json")
    committed = json.loads(sim_text)["years"][DETAIL] if sim_text else None
    fresh = sim_year(
        frame_from_intervals(processed[f"intervals_{DETAIL}.csv"]),
        json.loads(processed["summary.json"])["p50_2025"],
    )
    if committed is None or not _close(
        {k: fresh[k] for k in ("sums", "grid")}, {k: committed[k] for k in ("sums", "grid")}
    ):
        diffs.append(f"site/sim.json ({DETAIL} statistics)")
    return diffs


def _close(a, b, rel: float = 1e-5, tol: float = 1e-5) -> bool:
    """Numeric comparison that tolerates the 6-decimal rounding of the committed CSV."""
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_close(a[k], b[k], rel, tol) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_close(x, z, rel, tol) for x, z in zip(a, b, strict=True))
    return bool(np.isclose(a, b, rtol=rel, atol=tol))
