import sys

import numpy as np
import pandas as pd
from sklearn.metrics import adjusted_rand_score

sys.path.insert(0, "multiverse")
from run_grid import HOURS, cluster, filter_days, leverage, match, peak_wh

use_share, peak_share, lev = leverage(np.array([60.0, 40, 300]), np.array([30.0, 20, 50]), np.array([0, 0, 1]), 2)
assert np.allclose(use_share, [0.25, 0.75]) and np.allclose(peak_share, [0.5, 0.5])
assert np.allclose(lev, [2, 2 / 3])

ref = np.eye(3)
run = np.array([[0, 0, 1.0], [0.5, 0.5, 0], [1.0, 0, 0], [0, 0.9, 0.1]])
matched, distance = match(run, ref)
assert list(matched) == [2, -1, 0, 1], matched
assert distance[0] == 0 and np.isnan(distance[1])

p = pd.DataFrame({"date": ["d1", "d1", "d2", "d2"], "daily_wh": [24.0, 24, 24, 48]})
for h in HOURS:
    p[h] = 1 / 24
p.loc[2:3, HOURS] = 0.5 / 23
p.loc[2:3, "p18"] = 0.5
pk, is_peak = peak_wh(p, "top5")
# Ties at the 1 Wh cutoff put every hour of d1 in the peak.
assert is_peak.loc["d2", 18] and is_peak.loc["d1"].all() and is_peak.loc["d2"].sum() == 1
assert np.isclose(pk[2], 12) and np.isclose(pk[0], 24)
fixed, _ = peak_wh(p, "fixed")
assert np.isclose(fixed[0], 3)

# Compare the reference settings with the exported notebook run.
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
