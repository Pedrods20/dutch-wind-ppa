"""Compare two Dutch wind PPA shapes in a two-day historical price scenario.

Run with Python 3.10+: python dutch-wind-ppa-pilot.py
Optional: pass a downloaded copy of the Energy-Charts JSON as a positional path.

Prices: Bundesnetzagentur | SMARD.de, via Fraunhofer ISE Energy-Charts.
Weather observations: Royal Netherlands Meteorological Institute (KNMI).
Both inputs are attributed under CC BY 4.0.
Price licence: https://www.smard.de/en/datennutzung
Weather dataset: https://dataplatform.knmi.nl/dataset/hourly-in-situ-meteorological-observations-1-0

The turbine, load, contract strike and hub-height multiplier are hypothetical.
The flat block is matched to the realized wind volume over these two days to
isolate the effect of delivery shape. The remaining load or surplus is settled
symmetrically at day-ahead prices. Fees and network charges are outside scope.
"""

import csv
import json
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from statistics import mean
from sys import argv
from urllib.request import urlopen
from zipfile import ZipFile


PRICE_URL = "https://api.energy-charts.info/price?bzn=NL&start=2026-06-28&end=2026-06-29"
WIND_URL = (
    "https://cdn.knmi.nl/knmi/map/page/klimatologie/gegevens/uurgegevens/"
    "uurgeg_330_2021-2030.zip"
)
UTC = timezone.utc


def fetch(url):
    with urlopen(url, timeout=25) as response:
        return response.read()


def read_wind(needed_hours):
    needed_dates = {hour.strftime("%Y%m%d") for hour in needed_hours}
    with ZipFile(BytesIO(fetch(WIND_URL))) as archive:
        name, = archive.namelist()
        lines = archive.read(name).decode("latin-1").splitlines()

    header = next(line for line in lines if line.startswith("# STN,YYYYMMDD"))
    fields = [field.strip() for field in header.removeprefix("# ").split(",")]
    wind_column = fields.index("FH")
    observed = {}
    for row in csv.reader(lines):
        if len(row) <= wind_column or row[1].strip() not in needed_dates:
            continue
        # KNMI indexes the first hour of each UTC day as 1.
        day = datetime.strptime(row[1].strip(), "%Y%m%d").replace(tzinfo=UTC)
        start = day + timedelta(hours=int(row[2]) - 1)
        if start in needed_hours and row[wind_column].strip():
            observed[start] = int(row[wind_column]) / 10
    if observed.keys() != needed_hours:
        raise ValueError("The KNMI sample is missing wind observations for this window.")
    return observed


def modeled_wind_mwh(station_speed_m_s):
    hub_speed_m_s = 1.4 * station_speed_m_s
    if hub_speed_m_s >= 25:
        return 0.0
    output_share = (hub_speed_m_s**3 - 3**3) / (12**3 - 3**3)
    return 10 * min(1, max(0, output_share)) * 0.25


def buyer_cost(strike, contract_mwh, spot_prices):
    load_mwh = 3 * 0.25
    return sum(
        strike * delivered + price * (load_mwh - delivered)
        for delivered, price in zip(contract_mwh, spot_prices, strict=True)
    )


def main():
    price_data = Path(argv[1]).read_bytes() if len(argv) > 1 else fetch(PRICE_URL)
    market = json.loads(price_data)
    timestamps = market["unix_seconds"]
    spot_prices = market["price"]
    start = datetime(2026, 6, 27, 22, tzinfo=UTC)
    expected_timestamps = [int(start.timestamp()) + i * 900 for i in range(192)]
    if (
        timestamps != expected_timestamps
        or len(spot_prices) != len(timestamps)
        or any(price is None for price in spot_prices)
    ):
        raise ValueError("Expected all 192 NL quarter-hours from June 28–29, 2026.")

    hours = [
        datetime.fromtimestamp(timestamp, UTC).replace(minute=0)
        for timestamp in timestamps
    ]
    wind = read_wind(set(hours))
    pay_as_produced = [modeled_wind_mwh(wind[hour]) for hour in hours]
    flat = [mean(pay_as_produced)] * len(pay_as_produced)
    strike = 60
    cost_variable = buyer_cost(strike, pay_as_produced, spot_prices)
    cost_flat = buyer_cost(strike, flat, spot_prices)
    premium = (cost_variable - cost_flat) / sum(flat)
    equal_cost = buyer_cost(strike + premium, flat, spot_prices)
    if abs(equal_cost - cost_variable) > 1e-6:
        raise ArithmeticError("The break-even premium does not reproduce equal costs.")

    print(f"Contract volume: {sum(flat):.2f} MWh across {len(spot_prices)} intervals")
    print(f"Pay-as-produced buyer cost at EUR {strike}/MWh: EUR {cost_variable:,.2f}")
    print(f"Flat block buyer cost at EUR {strike}/MWh: EUR {cost_flat:,.2f}")
    print(f"Break-even flat premium in this scenario: EUR {premium:.2f}/MWh")


if __name__ == "__main__":
    main()
