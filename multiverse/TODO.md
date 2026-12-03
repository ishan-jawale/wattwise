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
- [ ] 7. E1 write-up for the final report and poster.

## Results (2026-12-02)

- Early-evening leverage > 1 in 71 of 72 runs (0.98-1.64). All 36 k-means runs: 1.47-1.64 (reference 1.61). Home bootstrap on the reference settings: 1.48-1.65 (95%).
- k-Shape runs: early-evening leverage 0.98-1.27, ARI with the reference about 0.01, silhouette below 0. k-Shape aligns days in time before comparing them, so its groups lose the clock timing that defines the routines; every k-Shape group peaks at 18-19 h. Algorithm is the only choice that moves the result much (median 1.59 vs 1.13). Coverage, k, days and peak definition each move the median by 0.06 or less.
- The group with the highest leverage peaks between 16:00 and 20:00 in 70 of 72 runs.
- Steady / daytime leverage < 1 in 54 of 72 runs. Late-evening is near 1 (0.76-1.21). Morning routines stay below 1 in the k-means runs.
- k-means ARI with the reference: 0.57-0.97 (k = 5 all days 0.87-1.0; weekdays-only runs about 0.6).
- Run time: k-means about 6 s per run, k-Shape 4-26 min per run (n_init 3); whole grid about 70 min on 7 cores.

## Limits to state in the report

- The grid covers 5 choices only. Feature scaling, distance and the day filters beyond coverage stay fixed.
- Matching by shape distance can pair a cluster with a routine it only partly resembles: the distance is reported for every match.
- The top-5% peak depends on which homes are present on each date; the mean per home reduces that.
