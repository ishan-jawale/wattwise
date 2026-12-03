# Multiverse analysis (E1, part of E2): TODO

Run the full clustering and peak-leverage pipeline once for every reasonable combination of analyst choices. Keep every run. Report how much the routine findings move, not which run is best.

Run every script from the repo root.

## The grid: 3 x 3 x 2 x 2 x 2 = 72 runs

| Choice | Options | Reference |
|---|---|---|
| Minimum hourly coverage | 0.7, 0.8, 0.9 | 0.8 |
| k | 4, 5, 6 | 5 |
| Algorithm | k-means, k-Shape | k-means |
| Days | all, weekdays | all |
| Peak | fixed 17:00-20:00, top 5% of demand hours | fixed |

## Decisions

- Reference run: the team notebook run (`wattwise/clustering/notebooks/cluster_k_5.ipynb`): k-means, k = 5, random_state 42, n_init 20, on the 24 hourly shares. Its labels in `wattwise/clustering/data/homeday_profiles_clustered.csv` are the reference labels. The site and the solar view use the same run.
- Routine names for the reference clusters: 0 Mid-morning, 1 Late-evening, 2 Steady / daytime, 3 Early-evening, 4 Sharp morning (same as `solar/simulate.py`).
- Input: `wattwise/output/homeday_profiles.parquet`. Filters as in `clean_data.ipynb`: complete days, min_hour_coverage >= threshold, no clock-change days, no 2018-04-17. "Weekdays" also drops Saturday and Sunday.
- Features: the 24 hourly shares p00-p23, as in the notebook.
- k-means: random_state 42, n_init 20. k-Shape: tslearn KShape on z-normalised shares, random_state 42, n_init 3 (one fit takes about 90 s on all days).
- Peak "fixed": hours 17, 18, 19. Peak "top 5%": in each run, take every (date, hour), compute the mean Wh per retained home in that hour, and keep the top 5% of (date, hour) cells. A home-day's peak Wh is its Wh in those cells.
- Leverage of a cluster = its share of peak Wh / its share of total Wh (same as `peak_contributions.ipynb`).
- Matching: each cluster's mean share profile (mean of its members, so k-Shape compares in the same space as k-means) against the 5 reference profiles. Cost = Euclidean distance. Hungarian assignment (scipy linear_sum_assignment). With k = 6 one cluster stays unmatched; with k = 4 one reference routine has no match. Every match keeps its distance.
- Agreement: adjusted Rand index (ARI) against the reference labels on the home-days that both runs keep, reported next to the count and share of shared days.
- Runs execute locally in parallel (joblib). PACE is not needed.

## Steps

- [x] 1. `multiverse/run_grid.py`: build the 72 runs, fit, label, leverage, match, ARI. Outputs `multiverse/output/runs.csv` (one row per run), `routines.csv` (one row per run x cluster), `labels.parquet` (run x home-day, gitignored).
- [x] 2. `multiverse/test_multiverse.py`: the reference settings reproduce the team labels (ARI = 1) and `cluster_peak_summary.csv` leverage; leverage and matching on a hand-made example; top-5% peak picks the right cells.
- [x] 3. `multiverse/summarize.py`: per reference routine, median and range of leverage, share of runs with leverage > 1, match rate, median match distance. Per choice: median early-evening leverage for each option with the other choices held at every value (sensitivity). Named findings and the share of runs where each holds.
- [x] 4. `multiverse/spec_curve.py`: specification curve PNG for the report and poster (early-evening leverage, sorted, with a settings strip below).
- [x] 5. Cluster quality (E2): silhouette (10,000-day sample), cluster sizes and peak hour by algorithm and k, from runs.csv. Bootstrap over homes (100 resamples) on the reference settings for a leverage interval.
- [x] 6. View 5 on the wattwise page: interactive specification curve. Hover shows a run's settings; click shows that run's matched routine curves and leverage next to the reference. Copy the CSVs in `build_site.py` and deploy.
- [x] 7. Linked views (innovation 4): the run picked in section 5 shows in sections 1 and 2 (dashed curve on each routine card, black ticks on the peak bars, a banner with "Back to reference"). Every card and peak row shows the routine's leverage range over all runs.
- [x] 8. Weekly coverage chart in section 5 (`multiverse/calendar_data.py`): one stacked bar per week, kept home-days by the selected run's matched routine plus dropped days in grey; "Routine mix" shows each week as 100%; hover gives counts and drop reasons. (Replaced the first home x date raster, which was hard to read.)
- [x] 9. E3 scalability: `multiverse/benchmark.py` (25 / 50 / 100 / all homes, Parquet vs CSV, grid compute) and `multiverse/browser_latency.py` (redraw time per selection in headless Chrome).
- [x] 10. Radial heatmap, section 1b "Routine clock": one ring per home, 24 hourly cells scaled to the home's busiest hour, homes banded by their most common routine in the selected run, glowing 5-8 pm arc, season picker, hover and isolate. Dark console panel, styled on the earlier PeakLens mockup.
- [ ] 11. E1, E2 and E3 write-up for the final report and poster.

## Results (2026-12-02)

- Early-evening leverage > 1 in 71 of 72 runs (0.98-1.64). All 36 k-means runs: 1.47-1.64 (reference 1.61). Home bootstrap on the reference settings: 1.48-1.65 (95%).
- k-Shape runs: early-evening leverage 0.98-1.27, ARI with the reference about 0.01, silhouette below 0. k-Shape aligns days in time before comparing them, so its groups lose the clock timing that defines the routines; every k-Shape group peaks at 18-19 h. Algorithm is the only choice that moves the result much (median 1.59 vs 1.13). Coverage, k, days and peak definition each move the median by 0.06 or less.
- The group with the highest leverage peaks between 16:00 and 20:00 in 70 of 72 runs.
- Steady / daytime leverage < 1 in 54 of 72 runs. Late-evening is near 1 (0.76-1.21). Morning routines stay below 1 in the k-means runs.
- k-means ARI with the reference: 0.57-0.97 (k = 5 all days 0.87-1.0; weekdays-only runs about 0.6).
- Run time: k-means about 6 s per run, k-Shape 4-26 min per run (n_init 3); whole grid about 70 min on 7 cores.

- k = 6 k-means runs split the evening: the extra (unmatched) group is a second evening peak at 19:00 with leverage about 1.4. Matching flags it as unmatched instead of hiding it.

## E3 results (2026-12-02, this laptop, one core per step)

- k-means k = 5 (n_init 20): 0.46 s at 25 homes (3,097 days), 0.68 s at 100 homes, 3.4 s at all 254 homes (33,905 days); peak memory 13 MB. Filter and leverage take under 0.1 s.
- k-Shape k = 5 (one start): 25 s at 25 homes, 32 s at 50, 137 s at 100, 93 s at all homes. Time follows the number of iterations to converge more than the number of days, so it does not grow evenly.
- Grid compute: 36 k-means runs 203 s in total, 36 k-Shape runs 27,824 s (7.7 h) in total; 7 parallel workers brought the grid to about 70 min.
- Reading the home-day table: Parquet 0.011 s, CSV 0.18 s (after one untimed read of each).
- Browser (headless Chrome, precomputed CSVs): selecting a run redraws sections 1, 1b, 2 and 5 and the weekly chart in 20 ms (median, max 35 ms over 72 runs); switching routine 20 ms. (Re-measured 2026-12-03 after the chart change.) The largest download is the calendar labels file (4.8 MB, 0.2 s from localhost).
- The 209 s raw-file ingestion in the progress report is not re-measured: the raw sensor files are not on this machine.

## Limits to state in the report

- The grid covers 5 choices only. Feature scaling, distance and the day filters beyond coverage stay fixed.
- Matching by shape distance can pair a cluster with a routine it only partly resembles: the distance is reported for every match.
- The top-5% peak depends on which homes are present on each date; the mean per home reduces that.
