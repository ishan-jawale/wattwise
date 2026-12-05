"""Resample homes with replacement to see how peak leverage depends on which homes are included."""
import sys

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.cluster import KMeans

sys.path.insert(0, "multiverse")
from run_grid import HOURS, ROUTINES, filter_days, leverage, match, peak_wh

profiles = pd.read_parquet("wattwise/output/homeday_profiles.parquet")
profiles["date"] = profiles["date"].astype(str)
p = filter_days(profiles, 0.8, "all")
reference = pd.read_csv("wattwise/clustering/data/homeday_profiles_clustered.csv", usecols=["cluster"] + HOURS)
reference_profiles = reference.groupby("cluster")[HOURS].mean().sort_index().to_numpy()
homes = p["homeid"].unique()
rows_of = p.groupby("homeid").indices


def one(i):
    rng = np.random.default_rng(i)
    pick = rng.choice(homes, size=len(homes), replace=True)
    s = p.iloc[np.concatenate([rows_of[h] for h in pick])].reset_index(drop=True)
    X = s[HOURS].to_numpy(np.float64)
    labels = KMeans(n_clusters=5, random_state=i, n_init=5).fit_predict(X)
    pk, _ = peak_wh(s, "fixed")
    _, peak_share, lev = leverage(s["daily_wh"].to_numpy(np.float64), pk, labels, 5)
    profs = np.array([X[labels == c].mean(axis=0) for c in range(5)])
    matched, distance = match(profs, reference_profiles)
    return [{"resample": i, "routine": ROUTINES[matched[c]], "leverage": lev[c], "peak_share": peak_share[c],
             "days_share": (labels == c).mean(), "match_distance": distance[c]} for c in range(5)]


resamples = Parallel(n_jobs=7)(delayed(one)(i) for i in range(100))
out = pd.DataFrame([row for sample in resamples for row in sample])
out.round(4).to_csv("multiverse/output/bootstrap.csv", index=False)
ci = out.groupby("routine")["leverage"].quantile([0.025, 0.5, 0.975]).unstack().round(2)
print(ci.sort_values(0.5, ascending=False).to_string())
