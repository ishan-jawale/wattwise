"""Checks for run_grid.py.

    python multiverse/test_multiverse.py
"""
import sys

import numpy as np
import pandas as pd
from sklearn.metrics import adjusted_rand_score

sys.path.insert(0, "multiverse")
from run_grid import HOURS, cluster, filter_days, leverage, match, peak_wh

# 1. leverage on a hand-made example: cluster 0 uses 100 Wh with 50 in the peak,
#    cluster 1 uses 300 Wh with 50 in the peak
use_share, peak_share, lev = leverage(np.array([60.0, 40, 300]), np.array([30.0, 20, 50]), np.array([0, 0, 1]), 2)
assert np.allclose(use_share, [0.25, 0.75]) and np.allclose(peak_share, [0.5, 0.5])
assert np.allclose(lev, [2, 2 / 3])

# 2. matching: run clusters are the reference routines in another order, plus one extra
ref = np.eye(3)
run = np.array([[0, 0, 1.0], [0.5, 0.5, 0], [1.0, 0, 0], [0, 0.9, 0.1]])
matched, distance = match(run, ref)
assert list(matched) == [2, -1, 0, 1], matched
assert distance[0] == 0 and np.isnan(distance[1])

# 3. top-5% peak: two homes on two dates; the busiest (date, hour) cells must be picked
p = pd.DataFrame({"date": ["d1", "d1", "d2", "d2"], "daily_wh": [24.0, 24, 24, 48]})
for h in HOURS:
    p[h] = 1 / 24
p.loc[2:3, HOURS] = 0.5 / 23
p.loc[2:3, "p18"] = 0.5  # on d2 both homes use half the day at 18:00
pk, is_peak = peak_wh(p, "top5")
# cells: d1 all 1 Wh; d2 18:00 18 Wh, d2 other hours 0.78 Wh. The cut lands on 1 Wh,
# so d2 18:00 and every d1 hour are peak, and no other d2 hour is.
assert is_peak.loc["d2", 18] and is_peak.loc["d1"].all() and is_peak.loc["d2"].sum() == 1
assert np.isclose(pk[2], 12) and np.isclose(pk[0], 24)
fixed, _ = peak_wh(p, "fixed")
assert np.isclose(fixed[0], 3)

# 4. the reference settings reproduce the team notebook run
profiles = pd.read_parquet("wattwise/output/homeday_profiles.parquet")
profiles["date"] = profiles["date"].astype(str)
team = pd.read_csv("wattwise/clustering/data/homeday_profiles_clustered.csv")
p = filter_days(profiles, 0.8, "all")
assert len(p) == len(team) == 33905
labels = cluster(p[HOURS].to_numpy(np.float64), 5, "kmeans")
both = p[["homeid", "date"]].assign(run=labels).merge(team[["homeid", "date", "cluster"]], on=["homeid", "date"])
ari = adjusted_rand_score(both["cluster"], both["run"])
print("reference ARI", round(ari, 4))
assert ari > 0.99

pk, _ = peak_wh(p, "fixed")
_, _, lev = leverage(p["daily_wh"].to_numpy(np.float64), pk, labels, 5)
summary = pd.read_csv("wattwise/clustering/data/cluster_peak_summary.csv")
pairs = both.groupby("run")["cluster"].agg(lambda s: s.mode()[0])
assert np.allclose(lev[pairs.index], summary.set_index("cluster").loc[pairs.values, "leverage"], atol=0.01)
print("all checks pass")
