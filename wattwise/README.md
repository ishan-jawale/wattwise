# WattWise: Step 1, hourly load and home-day profiles

This step turns the IDEAL per-second mains electricity readings into:

1. **hourly load** for each home, with the share of readings present in each hour;
2. **one 24-hour profile per home-day**, where each hour is divided by the day's total. These profiles are the input for k-means clustering.

The outputs are already built for all 254 homes in `output/`. You only need to run the script again if you change it or want to build the files on another machine.

## Quick start

```bash
# one-time setup (Python 3.9+)
pip install polars pyarrow          # duckdb is optional, used only for checks

cd wattwise
python build_profiles.py --home 100   # test on one home → output/*_home100.parquet + .csv
python build_profiles.py              # all homes (~3.5 min on a 10-core Mac, 16 GB RAM)
python build_profiles.py --csv        # all homes + CSV copies
```

| Flag | Default | Meaning |
|---|---|---|
| `--home N` | – | Process only home `N` (for testing). Always writes CSV too |
| `--sensordir` | `../sensordata` | Folder containing the `*.csv.gz` sensor files |
| `--outdir` | `./output` | Where results are written |
| `--workers` | 3 | Homes processed in parallel. Each uses up to about 3.5 GB of RAM |
| `--threads` | 3 | Polars threads per worker |
| `--csv` | off | Also write CSV copies of the combined files |
| `--force` | off | Re-process homes that already have results in `output/parts/` |

The script is **resumable**. Each home is saved to `output/parts/` as soon as it finishes, so after an interruption you can run the same command again and it picks up where it stopped.

Loading the results:

```python
import polars as pl                      # or pandas.read_parquet
profiles = pl.read_parquet("output/homeday_profiles.parquet")
hourly   = pl.read_parquet("output/hourly_load.parquet")
```

## Input

The script reads **only** the 1-second combined mains files:

```
sensordata/home<homeid>_<room><roomid>_sensor<id>_electric-mains_electric-combined.csv.gz
```

- There are 254 files, one per home (home 223 has no mains data, as noted in the IDEAL documentation), 15.7 GB compressed.
- Each file has no header and two columns, `timestamp` (UTC) and `value` (Watts), with one reading per second.
- The script does **not** read:
  - gas, tempprobe, room or appliance files;
  - `sensordata 2/`, which is a byte-for-byte duplicate of `sensordata/`;
  - the auxiliary hourly or propagation files, which split mains data into separate 30A and 100A clamps.

## Method

For each home:

1. **Read the file with Polars.** On these gzip CSVs Polars was about 4x faster than DuckDB (0.9 s vs 3.9 s for 35 million rows).
2. **Clean the readings.** Drop null and negative values, then keep one value per second (the mean of any duplicates). This also repairs the 17 April 2018 server error, which wrote extra points.
3. **Make an hourly calendar.** Sum the readings into UTC hours and place them on a calendar that covers **whole local days**. Hours with no readings still exist on the calendar, so the number of seconds expected in each hour is always known.
4. **Convert to local time (Europe/London).** Then group by local `date` and `hour`, because the 5–8 pm peak is a local-time idea.
5. **Coverage** is `n_readings / expected_seconds`. The expected number is 3600 seconds, or 7200 for the repeated 1 am hour when the clocks go back.
6. **Energy for the hour** is `mean power of the readings present × expected hours`, in Wh. If part of an hour is missing, the hour's average power is assumed for the missing part.
7. **Profile for the day.**
   - `daily_wh` is the sum of the hourly energies.
   - `p00`…`p23` are each hour's energy divided by `daily_wh`, so they sum to 1.
   - Profiles are only filled in on **complete** days, where every hour that exists has at least one reading. On other days `p00`…`p23` are left empty, but the row is kept.

The script does **not** filter on coverage. How much missing data to accept is one of the multiverse choices, so you filter at analysis time using the coverage columns.

## Outputs

### `output/hourly_load.parquet`: 1,529,208 rows, 10 MB

One row per home per local hour that has at least one reading. Hours with no data are simply absent.

| Column | Type | Description |
|---|---|---|
| `homeid` | int16 | Links to `metadata/home.csv` |
| `date` | date | Local (Europe/London) date |
| `hour` | int8 | Local hour 0–23 |
| `energy_wh` | float32 | Energy used in that hour (Wh), which is also the mean power in W for a 1-hour slot |
| `n_readings` | int32 | Distinct seconds with a valid reading |
| `coverage` | float32 | `n_readings / expected seconds`, between 0 and 1 |
| `known_issue` | bool | The hour falls in the unreliable server-error window of 17 Apr 2018, 08:50–09:50 UTC |

### `output/homeday_profiles.parquet`: 67,019 rows, 4.8 MB

One row per home-day with at least one reading.

| Column | Type | Description |
|---|---|---|
| `homeid` | int16 | Links to `metadata/home.csv` |
| `date` | date | Local date |
| `weekday` | int8 | 1 = Monday … 7 = Sunday |
| `is_weekend` | bool | Saturday or Sunday |
| `is_dst_change` | bool | The clocks change that day (a 23- or 25-hour day) |
| `has_known_issue` | bool | The day contains the 17 Apr 2018 unreliable window |
| `daily_wh` | float32 | Total energy for the day (Wh) |
| `hours_present` | int8 | Hours with at least one reading |
| `hours_expected` | int8 | Hours that exist on that local day (24, or 23 on the spring clock change) |
| `min_hour_coverage` | float32 | Lowest coverage of any hour that has data |
| `mean_coverage` | float32 | Share of the day's expected seconds that have a reading |
| `complete` | bool | `hours_present == hours_expected` |
| `p00` … `p23` | float32 | Share of the day's energy used in each local hour. They sum to 1. Empty unless `complete` |

Home details such as income, house type and residents are **not** copied into these files. Join `../metadata_and_surveys/metadata/home.csv` on `homeid` when you need them.

## How many days are usable

Across all 254 homes, from 2016-08-10 to 2018-07-01:

| Filter | Home-days |
|---|---|
| All rows | 67,019 |
| `complete` | 50,847 |
| `complete` and `min_hour_coverage >= 0.5` | 43,828 |
| `complete` and `min_hour_coverage >= 0.8` | 34,331 |
| `complete` and `min_hour_coverage >= 0.9` | 25,008 |

For hours that have any data, the median coverage is 0.98 and the mean is 0.91.

Example of selecting days for clustering:

```python
P = [f"p{h:02d}" for h in range(24)]
X = (profiles
     .filter(pl.col("complete") & (pl.col("min_hour_coverage") >= 0.8)
             & ~pl.col("is_dst_change") & ~pl.col("has_known_issue"))
     .select(["homeid", "date", *P]))
```

## Caveats

- **Clock-change days** (394 home-days, `is_dst_change`):
  - On the spring day the 1 am hour doesn't exist, so `p01 = 0`.
  - On the autumn day, `p01` holds two hours of energy.
  - It's usually simplest to exclude these days from clustering.
- **Partial first and last days** (the day of install and the day the home left the study) are marked incomplete, so their profiles are empty.
- **Filling in missing seconds:** when part of an hour is missing, the hour's average power is used for the gap. Use the coverage columns to decide how much of this you accept.
- **Absolute load:** `p00`…`p23` remove each day's overall size. For kW figures, use `daily_wh × p_hh` or join to `hourly_load`.
- **Test files:** `output/*_home100.*` and `output/*_home62.*` are left over from testing and can be deleted.

## Files

```
wattwise/
├── build_profiles.py        # the pipeline
├── README.md
└── output/
    ├── hourly_load.parquet / .csv
    ├── homeday_profiles.parquet / .csv
    ├── parts/                # one file per home (lets the script resume)
    └── run_all.log           # log of the full run
```
