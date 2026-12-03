"""Fixed contract parameters, data URLs and paths."""

from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Amsterdam")

# Hypothetical deal. Every value here is an assumption, labelled as such on the site.
PARK_MW = 10.0
LOAD_MW = 3.0
PEAK_MW = 4.0  # day-peak profile: 08:00-20:00 local
OFFPEAK_MW = 2.0
PEAK_START, PEAK_END = 8, 20
K_REF = 60.0  # reference wind strike, EUR/MWh
B_FEE = 3.0  # balancing / profile fee on PPA volume, EUR/MWh (illustrative)
G_GO = 1.0  # guarantee-of-origin cost on block volume, EUR/MWh (illustrative)

# Power curve: the pilot's transparent approximation.
HUB_MULT = 1.4
CUT_IN, RATED, CUT_OUT = 3.0, 12.0, 25.0

# Delivery years: Y-10-01 to (Y+1)-10-01 Amsterdam time.
YEARS = range(2015, 2026)
DETAIL_YEAR = 2025
CALIBRATION_YEARS = 10

# Simulator coverage grid, as fractions of annual load.
COVERAGE_MIN, COVERAGE_MAX, COVERAGE_STEP = 0.50, 1.50, 0.05

# Wind stations (KNMI): primary, fill from 2014, fill before 2014.
STATION = 330
FILL_RECENT = 215
FILL_OLD = 344
FILL_SWITCH_YEAR = 2014
MAX_INTERP_HOURS = 3

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
SITE_DATA = ROOT / "site" / "data"


def label(y: int) -> str:
    """Delivery-year label, e.g. 2025 -> '2025-26'."""
    return f"{y}-{(y + 1) % 100:02d}"
