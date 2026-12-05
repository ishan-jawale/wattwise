"""Measure runtime and peak memory as the number of homes grows."""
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
        # Measure memory separately because tracing slows the step down.
        tracemalloc.start()
        fn()
        peak = round(tracemalloc.get_traced_memory()[1] / 1e6, 1)
        tracemalloc.stop()
    rows.append({"step": step, "homes": homes, "home_days": days, "seconds": round(seconds, 3), "peak_mb": peak})
    print(rows[-1], flush=True)
    return out


# Read once so library startup is outside the timings.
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
        model = KShape(n_clusters=5, n_init=1, random_state=42)
        scaled = TimeSeriesScalerMeanVariance().fit_transform(X)
        return model.fit_predict(scaled)
    # Tracing makes k-Shape too slow for this benchmark.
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
