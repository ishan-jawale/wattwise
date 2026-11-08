# wattwise

wattwise asks which household daily routines build the evening electricity peak (5 to 8 pm, UK local time). It uses the IDEAL Household Energy Dataset: second-level electricity, appliance and room data from 255 homes in and around Edinburgh, 2016 to 2018. This is Team 024's group project for CSE 6242 at Georgia Tech.

The repo holds the code, every derived dataset the team built, and the visualizations. The raw IDEAL sensor files are not here (see [Raw data](#raw-data)).

## Visualizations

The wattwise page (`wattwise/clustering/visualizations/index.html`) has three linked views. To open it locally, see [Viewing the visualizations](#viewing-the-visualizations).

### 1. Daily routines

k-means (k = 5) groups 33,905 home-days by the shape of their 24-hour load. Each card shows a routine's average day, the middle 50% of days at each hour, and its share of total consumption. The two routines with peak leverage above 1 carry an "evening peaker" badge.

![Daily routines found by k-means, one card per routine](docs/images/routines.png)

### 2. Who drives the peak?

Each routine's share of total use against its share of the 5 to 8 pm peak. Leverage is share of peak divided by share of use. The early-evening routine supplies 33.8% of the peak from 21.0% of use (×1.61). Selecting a routine here makes view 3 step through that routine's days.

![Share of use and share of peak for each routine, with leverage](docs/images/peak-leverage.png)

### 3. Inside the evening peak

One enhanced home at a time. Plug-metered appliances are stacked under the whole-home total, with room temperatures underneath and the whole study at the bottom, colored by each day's routine. Homes are listed by their share of evening-peaker days. Previous and Next step through those days, and a brush or scroll zooms from months down to minutes.

![Appliance power under the whole-home total for one home, with room temperatures and the study overview](docs/images/appliance-view.png)

### Results report

`clustering/output/report.html` documents the reference run (k = 6) and the robustness checks: the full period against winter, a coverage × k sweep over 48 runs, what k-means sees in real days, and the appliance comparison across the 39 enhanced homes.

![Results report: summary, and real days behind each k-means centre](docs/images/report.png)

## Layout

```
wattwise/                     step 1 pipeline and the team's k = 5 clustering
  build_profiles.py           1-second mains -> hourly load and 24-hour home-day profiles
  README.md                   method and column spec for the step 1 outputs
  output/                     hourly_load and homeday_profiles (parquet + CSV), per-home parts, run log
  clustering/
    notebooks/                clean_data, cluster_k_5, peak_contributions
    data/                     homeday_profiles_cleaned.csv, homeday_profiles_clustered.csv, cluster_peak_summary.csv
    visualizations/
      index.html              the wattwise page: routines, peak leverage, appliance view
      viz1.html               routines and peak leverage on their own
clustering/                   reference k-means (k = 6), robustness sweep, appliance analysis
  kmeans_reference.py         filters, k sweep, fit, seed stability, peak leverage, export
  sweep.py                    coverage threshold x k (3 to 10) x window, 48 runs
  test_leverage.py            unit test for the leverage formula
  appliances.py               one home: appliance energy in 5 to 8 pm per routine
  appliances_all.py           all enhanced homes: evening-peak days against other days
  report.py, serve.py         results report (output/report.html) and a live local server for it
  output/                     labels, cluster summaries, sweep, scores, plots, report
viz2/                         appliance view data pipeline
  fetch_appliance_data.py     downloads only the needed files from IDEAL DataShare (HTTP range requests)
  prep_home.py                one home -> minute-level JSON for the appliance view
  build_index.py              writes data/homes.json for the home selector
  index.html, viz2.js         standalone appliance view
  data/                       prepared data for the 39 enhanced homes
data/ideal/metadata/          IDEAL metadata (homes, appliances, rooms, sensors, tariffs)
```

## Setup

Python 3.9 or newer.

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Run every script from the repo root. The paths inside the scripts are relative to it.

## Viewing the visualizations

The pages load their data with `fetch`, so they need a local web server. They also load D3 from a CDN, so you need an internet connection.

```
python3 -m http.server 8767
```

Then open http://localhost:8767/wattwise/clustering/visualizations/index.html for the full wattwise page. The standalone appliance view is at http://localhost:8767/viz2/.

For the results report, run `.venv/bin/python clustering/serve.py` and open http://localhost:8765. It rebuilds the report whenever a file in `clustering/output/` changes.

## Rebuilding the results

All derived data is already in the repo. You only need these steps to change or check something.

1. Step 1 profiles: `wattwise/README.md` explains `build_profiles.py`. It needs the full 1-second mains set (15.7 GB), which is not in this repo.
2. Team clustering (k = 5): run the notebooks in `wattwise/clustering/notebooks/` in this order: `clean_data`, `cluster_k_5`, `peak_contributions`.
3. Reference clustering and sweep:
   ```
   .venv/bin/python clustering/test_leverage.py
   .venv/bin/python clustering/kmeans_reference.py --window full --k 6 --names "morning spike,late morning,daytime/steady,early evening peak,evening peak,late evening"
   .venv/bin/python clustering/sweep.py
   ```
4. Appliance analysis and the appliance view need the raw plug, room temperature and mains files (next section):
   ```
   .venv/bin/python clustering/appliances_all.py
   .venv/bin/python viz2/prep_home.py --home 61
   .venv/bin/python viz2/build_index.py
   ```

## Raw data

The raw IDEAL files are public on [Edinburgh DataShare](https://datashare.ed.ac.uk/items/15e82917-56ed-4282-99ef-7f211bf87f9d), about 32 GB in total. They go in `data/ideal/sensordata/`, which git ignores. To get only what the appliance work needs (39 enhanced homes, about 2.8 GB):

```
.venv/bin/python viz2/fetch_appliance_data.py --dry-run   # list homes, files and sizes
.venv/bin/python viz2/fetch_appliance_data.py             # plugs and room temperatures
.venv/bin/python viz2/fetch_appliance_data.py --mains     # 1-second whole-home mains
```

The script reads the zip's index and downloads only the matching files. If the connection drops, it retries, and a rerun skips files that are already complete.

## Things to know

- wattwise times (`date`, `hour`, `p00` to `p23`) are Europe/London local time. IDEAL timestamps are UTC.
- Appliance plugs report "on change (or approx every hour)", so each reading is held for up to 65 minutes. Plugs report on about 44% of labelled days (median), and an offline plug shows as 0 W.
- Two clusterings are in the repo. The team's k = 5 run (`wattwise/clustering/`) drives the wattwise page. The k = 6 reference run and the sweep (`clustering/`) check how robust the leverage result is.

## Data licence and citation

IDEAL data is released under CC BY 4.0. Cite:

Pullinger, M., Kilgour, J., Goddard, N., et al. (2021). The IDEAL household energy dataset, electricity, gas, contextual sensor data and survey data for 255 UK homes. *Scientific Data*, 8, 146. https://doi.org/10.1038/s41597-021-00921-y
