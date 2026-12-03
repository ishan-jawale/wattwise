"""E3: scalability. Time and peak memory of the analysis at 25, 50, 100 and all homes.

    python multiverse/benchmark.py

Steps timed for each home count (homes drawn at random, seed 42):
  filter      the reference filters on the home-day table
  kmeans      k-means k = 5, n_init 20 (the reference settings)
  kshape      k-Shape k = 5, n_init 1 (one start; run_grid.py uses 3)
  leverage    peak Wh and leverage
Time is measured without tracing. Peak memory is a second run of the step under tracemalloc
(Python and NumPy allocations); k-Shape is too slow under tracemalloc, so it has no memory figure.

Also: reading the home-day table from Parquet and from CSV (after one untimed read of each,
so library start-up is not counted), the hourly table from Parquet, and the grid's total
compute from multiverse/output/runs.csv.

Output: multiverse/output/benchmark.csv
"""
import sys
import time
import tracemalloc

import numpy as np
import pandas as pd

sys.path.insert(0, "multiverse")
from run_grid import HOURS, cluster, filter_days, leverage, peak_wh

rows = []


def timed(step, homes, days, fn, memory=True):
    start = time.perf_counter()
    out = fn()
    seconds = time.perf_counter() - start
    peak = None
    if memory:
        tracemalloc.start()
        fn()
        peak = round(tracemalloc.get_traced_memory()[1] / 1e6, 1)
        tracemalloc.stop()
    rows.append({"step": step, "homes": homes, "home_days": days, "seconds": round(seconds, 3), "peak_mb": peak})
    print(rows[-1], flush=True)
    return out


pd.read_parquet("wattwise/output/homeday_profiles.parquet")
pd.read_csv("wattwise/output/homeday_profiles.csv")
profiles = timed("read home-day table (Parquet)", None, None,
                 lambda: pd.read_parquet("wattwise/output/homeday_profiles.parquet"))
timed("read home-day table (CSV)", None, None, lambda: pd.read_csv("wattwise/output/homeday_profiles.csv"))
timed("read hourly table (Parquet)", None, None, lambda: pd.read_parquet("wattwise/output/hourly_load.parquet"))
profiles["date"] = profiles["date"].astype(str)

all_homes = profiles["homeid"].unique()
rng = np.random.default_rng(42)
for n in [25, 50, 100, len(all_homes)]:
    homes = rng.choice(all_homes, size=n, replace=False) if n < len(all_homes) else all_homes
    sub = profiles[profiles["homeid"].isin(homes)]
    p = timed("filter", n, None, lambda: filter_days(sub, 0.8, "all"))
    X = p[HOURS].to_numpy(np.float64)
    labels = timed("kmeans", n, len(p), lambda: cluster(X, 5, "kmeans"))

    def kshape():
        from tslearn.clustering import KShape
        from tslearn.preprocessing import TimeSeriesScalerMeanVariance
        return KShape(n_clusters=5, n_init=1, random_state=42).fit_predict(TimeSeriesScalerMeanVariance().fit_transform(X))
    timed("kshape", n, len(p), kshape, memory=False)
    timed("leverage", n, len(p),
          lambda: leverage(p["daily_wh"].to_numpy(np.float64), peak_wh(p, "fixed")[0], labels, 5))

runs = pd.read_csv("multiverse/output/runs.csv")
for algorithm, g in runs.groupby("algorithm"):
    rows.append({"step": f"grid total, {algorithm} ({len(g)} runs, one core each)", "homes": None,
                 "home_days": None, "seconds": round(g["seconds"].sum(), 1), "peak_mb": None})
out = pd.DataFrame(rows)
out.to_csv("multiverse/output/benchmark.csv", index=False)
print(out.to_string(index=False))
