# Solar extension: TODO

Pair each retained home-day's measured load with modelled rooftop solar for the same hour. Report how much of each k = 5 routine's use and 5 to 8 pm peak that solar can cover, with and without a battery. Every number is a scenario: no IDEAL home had panels.

Run every script from the repo root.

## Decisions

- One PVGIS point, Edinburgh (55.95, -3.19), for all 252 homes. The other four IDEAL areas are 15 to 40 km away.
- Roof directions: south, east, west. Rooftop mounting, 35° tilt, 14% system loss.
- Battery: charges only from solar surplus, 90% round trip, starts each day empty, no power limit.
- Calibration: monthly factor from Sheffield Solar PV_Live region 18 (SP Distribution), because PVGIS runs high in winter.
- Home-days and routines come from `wattwise/clustering/data/homeday_profiles_clustered.csv` (team k = 5 run, local time).

## Steps

- [x] 1. `solar/fetch_pvgis.py`: hourly PVGIS output per kWp, 2016 to 2018, three directions.
- [x] 2. `solar/fetch_pvlive.py`: PV_Live region 18 half-hourly generation, 2016 to 2018.
- [x] 3. `solar/build_solar.py`: UTC to Europe/London local date and hour, monthly calibration factor, one solar table.
- [x] 4. `solar/simulate.py`: join home-days to solar, run every scenario (panel size x direction x battery x calibration).
- [x] 5. `solar/test_simulate.py`: hand-checked day for the self-use and battery maths.
- [x] 6. `solar/summarize.py`: results by routine and season, peak coverage, aggregate 18:00 peak, savings in pounds.
- [x] 7. `solar/averaging_error.py`: self-use from 1-second mains against hourly, homes 62, 68, 64. Hourly overstates direct self-use by 12 to 16% (3 to 4 points).
- [x] 8. View 4 on the wattwise page: hourly use, solar and grid import per routine and season, coverage bars per routine, controls for season, panel size, direction and battery. Live on the Vercel site since 2026-12-01.
- [ ] 9. E4 subsection and figure for the final report and poster.

## Limits to state in the report

- Simulated solar against measured use, for these Scottish homes only.
- Roof direction, size and shading are unknown, so they are scenario inputs.
- Hourly data overstates direct self-use (Wright and Firth 2007): by 12 to 16% on 3 homes, load side only.
- Homes without a usable tariff get the median price, flagged.
