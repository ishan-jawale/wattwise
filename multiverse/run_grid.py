"""Run the 72-run multiverse: coverage x k x algorithm x days x peak definition.

    python multiverse/run_grid.py

Every run filters the home-days, clusters their 24 hourly shares, computes each
cluster's peak leverage, matches the clusters to the 5 reference routines (Hungarian
assignment on mean profiles) and measures agreement with the reference labels (ARI on
shared home-days). See multiverse/TODO.md for the decisions.

Outputs:
  multiverse/output/runs.csv        one row per run
  multiverse/output/routines.csv    one row per run x cluster (leverage, match, mean profile)
  multiverse/output/labels.parquet  run x home-day cluster labels (git ignores it)
"""
import itertools
import os
import time

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

HOURS = [f"p{h:02d}" for h in range(24)]
ROUTINES = {0: "Mid-morning", 1: "Late-evening", 2: "Steady / daytime", 3: "Early-evening", 4: "Sharp morning"}
COVERAGE = [0.7, 0.8, 0.9]
KS = [4, 5, 6]
ALGORITHMS = ["kmeans", "kshape"]
DAYS = ["all", "weekdays"]
PEAKS = ["fixed", "top5"]
REFERENCE = {"coverage": 0.8, "k": 5, "algorithm": "kmeans", "days": "all", "peak": "fixed"}


def run_id(coverage, k, algorithm, days, peak):
    return f"cov{coverage}_k{k}_{algorithm}_{days}_{peak}"


def filter_days(profiles, coverage, days):
    """Same filters as clean_data.ipynb, with the coverage threshold and day type as choices."""
    p = profiles[profiles["complete"] & (profiles["min_hour_coverage"] >= coverage)
                 & ~profiles["is_dst_change"] & (profiles["date"] != "2018-04-17")]
    if days == "weekdays":
        p = p[~p["is_weekend"]]
    return p.reset_index(drop=True)


def cluster(X, k, algorithm):
    if algorithm == "kmeans":
        return KMeans(n_clusters=k, random_state=42, n_init=20).fit_predict(X)
    from tslearn.clustering import KShape
    from tslearn.preprocessing import TimeSeriesScalerMeanVariance
    Z = TimeSeriesScalerMeanVariance().fit_transform(X)
    return KShape(n_clusters=k, n_init=3, random_state=42).fit_predict(Z)


def peak_wh(p, peak):
    """Wh of each home-day in the peak hours. Returns (peak Wh per home-day, peak mask)."""
    wh = p[HOURS].to_numpy() * p["daily_wh"].to_numpy()[:, None]
    if peak == "fixed":
        mask = np.zeros(24, dtype=bool)
        mask[17:20] = True
        return wh[:, mask].sum(axis=1), None
    # mean Wh per home in every (date, hour), then keep the top 5% of cells
    per_date = pd.DataFrame(wh, columns=range(24)).groupby(p["date"].to_numpy()).mean()
    cut = np.quantile(per_date.to_numpy().ravel(), 0.95)
    is_peak = per_date >= cut
    day_mask = is_peak.loc[p["date"]].to_numpy()
    return (wh * day_mask).sum(axis=1), is_peak


def leverage(daily_wh, peak, labels, k):
    use = np.bincount(labels, weights=daily_wh, minlength=k)
    pk = np.bincount(labels, weights=peak, minlength=k)
    use_share = use / use.sum()
    peak_share = pk / pk.sum()
    return use_share, peak_share, peak_share / use_share


def match(profiles, reference_profiles):
    """Hungarian assignment of run clusters to reference routines by Euclidean distance.
    Returns, for each run cluster, the reference routine id (or -1) and the distance."""
    cost = np.sqrt(((profiles[:, None, :] - reference_profiles[None, :, :]) ** 2).sum(axis=2))
    rows, cols = linear_sum_assignment(cost)
    matched = np.full(len(profiles), -1)
    distance = np.full(len(profiles), np.nan)
    matched[rows] = cols
    distance[rows] = cost[rows, cols]
    return matched, distance


def one_run(profiles, reference, reference_profiles, coverage, k, algorithm, days, peak):
    start = time.time()
    rid = run_id(coverage, k, algorithm, days, peak)
    p = filter_days(profiles, coverage, days)
    X = p[HOURS].to_numpy(np.float64)
    labels = cluster(X, k, algorithm)

    pk, _ = peak_wh(p, peak)
    use_share, peak_share, lev = leverage(p["daily_wh"].to_numpy(np.float64), pk, labels, k)
    mean_profiles = np.array([X[labels == c].mean(axis=0) for c in range(k)])
    matched, distance = match(mean_profiles, reference_profiles)

    shared = p[["homeid", "date"]].assign(cluster=labels).merge(reference, on=["homeid", "date"])
    ari = adjusted_rand_score(shared["reference"], shared["cluster"])
    sil = silhouette_score(X, labels, sample_size=10000, random_state=42)

    settings = {"run_id": rid, "coverage": coverage, "k": k, "algorithm": algorithm, "days": days, "peak": peak}
    run = dict(settings, is_reference=(rid == run_id(**REFERENCE)), home_days=len(p), homes=p["homeid"].nunique(),
               shared_days=len(shared), shared_share_of_reference=len(shared) / len(reference),
               ari=ari, silhouette=sil, seconds=round(time.time() - start, 1))
    routines = []
    for c in range(k):
        row = dict(settings, cluster=c, routine=ROUTINES.get(matched[c], "unmatched"),
                   match_distance=distance[c], days_share=(labels == c).mean(),
                   use_share=use_share[c], peak_share=peak_share[c], leverage=lev[c],
                   peak_hour=int(mean_profiles[c].argmax()))
        row.update(dict(zip(HOURS, mean_profiles[c])))
        routines.append(row)
    out_labels = p[["homeid", "date"]].assign(run_id=rid, cluster=labels.astype(np.int8))
    print(f"{rid}: {len(p)} days, ARI {ari:.3f}, {run['seconds']} s", flush=True)
    return run, routines, out_labels


if __name__ == "__main__":
    os.makedirs("multiverse/output", exist_ok=True)
    profiles = pd.read_parquet("wattwise/output/homeday_profiles.parquet")
    profiles["date"] = profiles["date"].astype(str)

    reference = pd.read_csv("wattwise/clustering/data/homeday_profiles_clustered.csv",
                            usecols=["homeid", "date", "cluster"] + HOURS)
    reference_profiles = reference.groupby("cluster")[HOURS].mean().sort_index().to_numpy()
    reference = reference[["homeid", "date", "cluster"]].rename(columns={"cluster": "reference"})

    grid = list(itertools.product(COVERAGE, KS, ALGORITHMS, DAYS, PEAKS))
    # k-Shape runs are slow, so start them first
    grid.sort(key=lambda g: g[2] != "kshape")
    print(len(grid), "runs", flush=True)
    results = Parallel(n_jobs=7)(delayed(one_run)(profiles, reference, reference_profiles, *g) for g in grid)

    runs = pd.DataFrame([r[0] for r in results]).sort_values("run_id")
    routines = pd.DataFrame([row for r in results for row in r[1]]).sort_values(["run_id", "cluster"])
    labels = pd.concat([r[2] for r in results], ignore_index=True)
    runs.round(4).to_csv("multiverse/output/runs.csv", index=False)
    routines.round(5).to_csv("multiverse/output/routines.csv", index=False)
    labels.to_parquet("multiverse/output/labels.parquet", index=False)
    print(runs[["run_id", "home_days", "ari", "silhouette"]].round(3).to_string(index=False))
