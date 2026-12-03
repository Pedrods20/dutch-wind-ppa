# Dutch Wind PPA Pricing Lab

**How much more can an industrial buyer pay for a flat power block before it
costs more than a pay-as-produced Dutch wind PPA?**

Site: <https://pedrods20.github.io/dutch-wind-ppa/> · All projects: <https://pedrods20.github.io/>

A reproducible case study on observed Dutch day-ahead prices and KNMI wind
data. It prices the break-even premium the way a desk would quote it, and
splits it into the part caused by wind's delivery shape and the part caused by
the wind year's volume. It then runs the same contract over eleven delivery
years and values a negative-price clause.

## Headline (delivery year 2025-26, reference strike K = €60/MWh)

| | |
|---|---|
| Break-even block premium | **€16.38/MWh** (shape €15.20 + volume €1.19) |
| All-in, with a €3 balancing fee and €1 GOs (illustrative) | €18.26/MWh |
| Shape discount, last five delivery years (2021-22 to 2025-26) | **13.1% to 15.0%** of baseload |
| Negative-price clause, maximum strike uplift | €5.22/MWh (€1.49 to €7.04 over five years) |
| Premium at the same K with the clause | €11.72/MWh |
| Hourly match of the wind PPA against a flat load | **63.1%**, against 95.7% over the year |
| Premium without the 22 days with gap-filled wind | €16.08/MWh |

The shape part does not depend on K or on the load profile. The volume part
depends on K and on how far the wind year lands from the ten-year P50.

## Method in brief

- **Buyer.** Flat 3 MW load (a data-centre-like baseload). A day-peak profile
  (4 MW 08:00–20:00, 2 MW otherwise) is available in the simulator.
- **Wind PPA.** A share of a hypothetical 10 MW park, modelled from KNMI station
  330 Hoek van Holland: hub wind = 1.4 × `FH`, cubic power curve from 3 to 12 m/s,
  cut-out at 25 m/s. The share is fixed ex ante so that the park's P50 (the mean
  over the ten previous delivery years) covers 100% of annual load.
- **Flat block.** 3 MW in every interval at K plus a premium.
- **Settlement.** Every residual is bought or sold at the NL day-ahead price,
  including negative prices: hourly to September 2025, quarter-hourly from
  October 2025.
- **Break-even.** `premium = (C_PPA − C_block) / V_block`. Shape = baseload −
  capture price; volume = the rest.
- **Clause.** No delivery while `p < 0`; uplift = saving / PPA volume under the
  clause.
- **Gap filling.** Missing station-330 hours are filled from 215 Voorschoten
  (from 2014) or 344 Rotterdam (before) by OLS, with every filled hour flagged
  (528 hours in total: 30 in 2023-24, 498 in 2025-26).
- **Validation.** The modelled park's capture rate stays within 5.5 percentage
  points of the actual Dutch wind fleet's in every year.

## Run it

```sh
python -m venv .venv
.venv/bin/pip install -e ".[dev]"      # Windows: .venv\Scripts\pip
python -m dutch_ppa build              # fetch (cached in data/raw/), evaluate, export
python -m dutch_ppa check --offline    # site data matches committed processed data
pytest -q

npm ci
npm test                               # browser simulator vs Python, every year
npm run dev                            # local preview of the site
```

The build calls Energy-Charts sequentially with backoff (the API rate-limits
fast calls) and caches every response in `data/raw/`. Processed data is
committed, so CI never calls an API.

## Assumptions and exclusions

Observed: day-ahead prices, KNMI hourly wind, Dutch wind fleet output (used for
validation only). Modelled or hypothetical: the park and its power curve, the
gap-filled hours, the load, the strike, the balancing fee and the GO cost.

Not included: grid tariffs, supply fees, credit risk, intraday and imbalance
costs (the balancing fee stands in for them), forward curves, price forecasts
and price scenarios. The eleven delivery years are shown one by one, with
ranges, not as a probability distribution.

## Data and licences

- Day-ahead prices: Bundesnetzagentur | SMARD.de via Fraunhofer ISE
  Energy-Charts, CC BY 4.0.
- Wind: KNMI hourly observations, stations 330, 215 and 344, CC BY 4.0.
- Dutch wind fleet: Energy-Charts.info, based on ENTSO-E Transparency Platform
  data, CC BY 4.0. Only yearly capture rates are published.

Details, URLs and retrieval dates are in [data/SOURCES.md](data/SOURCES.md).
Derived data keeps the CC BY 4.0 attribution. Code: MIT ([LICENSE](LICENSE)).

## Repository

```
src/dutch_ppa/   settle (maths), fetch, prices, wind, load, years, fleet, export, CLI
tests/           pytest suite with offline fixtures, incl. the two-day pilot (€15.78/MWh)
data/            SOURCES.md, processed/ (committed), raw/ (cache, git-ignored)
site/            Observable Framework page and the simulator module (sim.js + parity test)
docs/            the original two-day pilot script
```

Companion project: [German Power Market Research](https://github.com/Pedrods20/german-power-research).
