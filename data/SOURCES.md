# Data sources

All inputs were retrieved on **2026-12-03**. `python -m dutch_ppa build` downloads
them once into `data/raw/` (git-ignored) and reuses that cache afterwards.

## NL day-ahead prices

- URL: `https://api.energy-charts.info/price?bzn=NL&start={Y}-10-01&end={Y+1}-09-30`,
  one call per delivery year, 2015-16 to 2025-26.
- Licence: **CC BY 4.0**, Bundesnetzagentur | SMARD.de, served by Fraunhofer ISE
  Energy-Charts. The pipeline reads `license_info` on every response and stops if
  it no longer names CC BY 4.0 and SMARD.
- Granularity: hourly up to 2025-09-30, 15-minute from 2025-10-01 (Amsterdam
  time). The validator rejects missing, duplicate or null intervals and any other
  time step.

## Wind observations (KNMI)

- URL pattern:
  `https://cdn.knmi.nl/knmi/map/page/klimatologie/gegevens/uurgegevens/uurgeg_{station}_{period}.zip`,
  periods 2001-2010, 2011-2020 and 2021-2030.
- Licence: **CC BY 4.0**, Royal Netherlands Meteorological Institute (KNMI).
- Variable: `FH`, hourly mean wind speed in 0.1 m/s. `HH` runs 1-24 and marks
  the hour ending at HH UTC.
- Primary station: **330 Hoek van Holland**.
- Gap filling: an OLS fit `FH_330 = a + b * FH_fill` over every hour both stations
  report, applied only to hours where 330 is missing:
  - **215 Voorschoten** from 2014 onwards. It has no 2001-2010 archive; KNMI's CDN
    answers HTTP 403 for that file and the pipeline skips it.
  - **344 Rotterdam** before 2014.
  - Gaps of 3 hours or less with no fill-station data are interpolated linearly.
    Longer gaps stop the build in a test year and are left out of the P50 in a
    calibration-only year.
- Outcome on this retrieval: 528 hours filled from station 215 (30 h in 2023-24,
  498 h in 2025-26: 13-28 May and 21-26 August 2026). Station 330 has no gaps in
  2005-2014, so station 344 fills none and no calibration hour is excluded.

## Dutch wind fleet generation (validation only)

- URL: `https://api.energy-charts.info/public_power?country=nl&start={Y}-10-01&end={Y+1}-09-30`,
  series "Wind onshore" and "Wind offshore".
- Licence: the response has no `license_info` field. The Energy-Charts API
  documentation (`https://api.energy-charts.info/openapi.json`, read 2026-12-03)
  states: "Unless stated otherwise, the data provided by the Energy-Charts API is
  licensed under the CC BY 4.0 license. Proper attribution to Energy-Charts.info
  as the source is required." No exception is stated for `public_power`. The
  upstream source is the ENTSO-E Transparency Platform, whose TSOs release their
  data under an open licence (ENTSO-E announcement, 2019-02-01).
- Use: only the yearly fleet capture rate is published, never the generation
  series. Attribution: Energy-Charts.info (Fraunhofer ISE), based on ENTSO-E
  Transparency Platform data, CC BY 4.0.

## Derived data

Everything in `data/processed/` and `site/data/` is derived from the sources
above and keeps their CC BY 4.0 attribution. The code is MIT-licensed.
