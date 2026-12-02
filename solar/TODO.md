# Solar extension: TODO

Pair each retained home-day's measured load with modelled rooftop solar for the same hour. Report how much of each k = 5 routine's use and 5 to 8 pm peak that solar can cover, with and without a battery. Every number is a scenario: no IDEAL home had panels.

Run every script from the repo root.

## Decisions

- One PVGIS point per IDEAL area, at the area's weather-centre town (metadata/location.csv): Edinburgh, Livingston (West Lothian), Penicuik (Midlothian), North Berwick (East Lothian), Kirkcaldy (Fife). IDEAL has no finer location. South-facing yield ranges from 801 (Midlothian) to 887 (East Lothian) kWh per kWp per year.
- Roof directions: south, east, west. Rooftop mounting, 35° tilt, 14% system loss.
- Battery: charges only from solar surplus, 90% round trip, starts each day empty, no power limit.
- Calibration: monthly factor from Sheffield Solar PV_Live region 18 (SP Distribution) against PVGIS Edinburgh south, applied to every area, because PVGIS runs high in winter.
- Money: bill saving = kWh not bought from the grid (direct + battery) x the home's tariff. Export payment = exported kWh x 5p (about the 2016-18 Feed-in Tariff export rate). Total = both. No set-up cost. Prices are 2016-18; the page says so.
- The page uses one fixed system for every home: 3 kWp facing south. Only the battery (none or 5 kWh) is a control. The other scenarios stay in solar/output for the report.
- Per year: each season's mean day x the days in that season, so a home needs data in all 4 seasons (152 of 252 homes). Others show totals over their own days. Area values pool all home-days in the area by season. Fife has no autumn days, so it has no per-year value.
- Flats (142 of 252 homes) stay in, flagged: they would need a shared roof.
- Home-days and routines come from `wattwise/clustering/data/homeday_profiles_clustered.csv` (team k = 5 run, local time).

## Steps

- [x] 1. `solar/fetch_pvgis.py`: hourly PVGIS output per kWp, 2016 to 2018, three directions, five areas.
- [x] 2. `solar/fetch_pvlive.py`: PV_Live region 18 half-hourly generation, 2016 to 2018.
- [x] 3. `solar/build_solar.py`: UTC to Europe/London local date and hour, monthly calibration factor, one solar table per area, yearly yield per area.
- [x] 4. `solar/simulate.py`: join home-days to solar, run every scenario (panel size x direction x battery x calibration).
- [x] 5. `solar/test_simulate.py`: hand-checked day for the self-use and battery maths.
- [x] 6. `solar/summarize.py`: results by routine and season, per home (per year and by month), per area, savings in pounds.
- [x] 7. `solar/averaging_error.py`: self-use from 1-second mains against hourly, homes 62, 68, 64. Hourly overstates direct self-use by 12 to 16% (3 to 4 points).
- [x] 8. View 4 on the wattwise page, "What would rooftop solar have saved?": map of the 5 areas with yield and pounds per typical home, one-home panel (kWh and pounds saved, generated, exported, a typical month), routine coverage of the 5 to 8 pm peak. Controls for panel size, direction and battery (0 or 5 kWh). Live on the Vercel site since 2026-12-02.
- [ ] 9. E4 subsection and figure for the final report and poster.

## Limits to state in the report

- Simulated solar against measured use, for these Scottish homes only.
- Roof direction, size and shading are unknown, so they are scenario inputs.
- Hourly data overstates direct self-use (Wright and Firth 2007): by 12 to 16% on 3 homes, load side only.
- Homes without a usable tariff get the median price, flagged.
