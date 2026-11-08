"""Reference k-means clustering of home-day load shapes, plus peak leverage.

Follows docs/kmeans-plan.md, steps 1 to 11.

    python clustering/kmeans_reference.py --window winter
    python clustering/kmeans_reference.py --window full --k 5

Without --k the script runs the k sweep (step 5) and stops, so k can be picked
from the plots. Run from the project folder.
"""
import argparse
import itertools
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, davies_bouldin_score, silhouette_score

PROFILES = "wattwise/output/homeday_profiles.parquet"
APPLIANCES = "data/ideal/metadata/appliance.csv"
OUT = Path("clustering/output")

HOURS = [f"p{h:02d}" for h in range(24)]
PEAK = ["p17", "p18", "p19"]
WINDOWS = {"winter": ("2017-12-01", "2018-03-31"), "full": (None, None)}
MIN_COVERAGE = 0.8
CAP = 60
SEED = 6242
K_RANGE = range(3, 11)


def progress(task, done, total, detail=""):
    """Write OUT/progress.json so the live report can show how far a long run is."""
    (OUT / "progress.json").write_text(json.dumps(
        {"task": task, "done": done, "total": total, "detail": detail}))


def load(window, min_coverage=MIN_COVERAGE, verbose=True):
    df = pd.read_parquet(PROFILES)
    df["date"] = pd.to_datetime(df["date"])
    if verbose:
        print(f"loaded: {len(df)} days, {df.homeid.nunique()} homes")
    start, end = WINDOWS[window]
    steps = [
        ("complete", df["complete"]),
        (f"min_hour_coverage >= {min_coverage}", df["min_hour_coverage"] >= min_coverage),
        ("not DST change", ~df["is_dst_change"]),
        ("no known issue", ~df["has_known_issue"]),
    ]
    if start:
        steps.append((f"{start} to {end}", df["date"].between(start, end)))
    keep = pd.Series(True, index=df.index)
    for name, mask in steps:
        keep &= mask
        if verbose:
            print(f"  after {name}: {keep.sum()} days, {df.loc[keep, 'homeid'].nunique()} homes")
    return df[keep].reset_index(drop=True)


def cap_days(df):
    return (df.groupby("homeid", group_keys=False)
              .apply(lambda g: g.sample(n=min(len(g), CAP), random_state=SEED))
              .reset_index(drop=True))


def balance(df, window):
    capped = cap_days(df)
    before = df.groupby("homeid").size()
    after = capped.groupby("homeid").size()
    assert after.max() <= CAP
    print(f"balanced: {len(capped)} days (cap {CAP}), max per home {before.max()} -> {after.max()}")

    fig, ax = plt.subplots(figsize=(6, 3.5))
    bins = np.arange(0, before.max() + 10, 10)
    ax.hist(before, bins=bins, alpha=0.6, label="before")
    ax.hist(after, bins=bins, alpha=0.6, label=f"after cap {CAP}")
    ax.set_xlabel("kept days per home")
    ax.set_ylabel("homes")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / f"{window}_days_per_home.png", dpi=150)
    plt.close(fig)
    return capped


def features(df):
    X = df[HOURS].to_numpy(dtype=np.float64)
    assert not np.isnan(X).any(), "missing values in X"
    assert np.abs(X.sum(axis=1) - 1).max() < 1e-5, "rows do not sum to 1"
    return X


def plot_means(df, window):
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.plot(range(24), df[HOURS].mean(), lw=2.5, color="k", label="all days")
    ax.plot(range(24), df.loc[~df.is_weekend, HOURS].mean(), label="weekday")
    ax.plot(range(24), df.loc[df.is_weekend, HOURS].mean(), label="weekend")
    if window == "full":
        month = df["date"].dt.month
        ax.plot(range(24), df.loc[month.isin([12, 1, 2]), HOURS].mean(), ls="--", label="winter (DJF)")
        ax.plot(range(24), df.loc[month.isin([6, 7, 8]), HOURS].mean(), ls="--", label="summer (JJA)")
    ax.axvspan(17, 20, color="orange", alpha=0.15)
    ax.axhline(1 / 24, color="grey", lw=0.8, ls=":")
    style_hour_axis(ax)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / f"{window}_mean_profile.png", dpi=150)
    plt.close(fig)
    peak = df[PEAK].sum(axis=1).mean()
    print(f"mean share in 17:00-20:00: {peak:.3f} (flat day 0.125)")


def style_hour_axis(ax):
    ax.set_xticks(range(0, 24, 3))
    ax.set_xticklabels([f"{h:02d}:00" for h in range(0, 24, 3)])
    ax.set_xlabel("hour (London local)")
    ax.set_ylabel("share of daily energy")


def sweep_k(X, window):
    rows, centers = [], {}
    for n, k in enumerate(K_RANGE):
        progress(f"k sweep, {window}", n, len(K_RANGE), f"fitting k = {k}")
        km = KMeans(n_clusters=k, init="k-means++", n_init=10, random_state=SEED).fit(X)
        rows.append({
            "k": k,
            "inertia": km.inertia_,
            "silhouette": silhouette_score(X, km.labels_, sample_size=min(10000, len(X)), random_state=SEED),
            "davies_bouldin": davies_bouldin_score(X, km.labels_),
        })
        centers[k] = km.cluster_centers_
        print(f"  k={k}: inertia {rows[-1]['inertia']:.2f}, silhouette {rows[-1]['silhouette']:.3f}, "
              f"DB {rows[-1]['davies_bouldin']:.3f}")
        pd.DataFrame(rows).to_csv(OUT / f"{window}_k_scores.csv", index=False)
    scores = pd.DataFrame(rows)
    progress(f"k sweep, {window}", len(K_RANGE), len(K_RANGE), "done")

    fig, axes = plt.subplots(1, 3, figsize=(11, 3))
    for ax, col in zip(axes, ["inertia", "silhouette", "davies_bouldin"]):
        ax.plot(scores.k, scores[col], "o-")
        ax.set_xlabel("k")
        ax.set_title(col)
    fig.tight_layout()
    fig.savefig(OUT / f"{window}_k_scores.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(2, 4, figsize=(17, 6), sharey=True)
    for ax, k in zip(axes.flat, centers):
        for c in centers[k]:
            ax.plot(range(24), c)
        ax.set_title(f"k={k}")
        ax.set_xticks(range(0, 24, 6))
    fig.tight_layout()
    fig.savefig(OUT / f"{window}_k_centroids.png", dpi=150)
    plt.close(fig)


def fit(X, k, seed):
    return KMeans(n_clusters=k, init="k-means++", n_init=10, random_state=seed).fit(X)


def relabel_by_peak_hour(km):
    """Sort clusters by the hour of their centroid maximum, so ids are stable across runs."""
    order = np.argsort(km.cluster_centers_.argmax(axis=1), kind="stable")
    new_id = np.empty_like(order)
    new_id[order] = np.arange(len(order))
    return new_id[km.labels_], km.cluster_centers_[order]


def seed_stability(X, k):
    labels = [fit(X, k, SEED + i).labels_ for i in range(10)]
    aris = [adjusted_rand_score(a, b) for a, b in itertools.combinations(labels, 2)]
    return float(np.median(aris)), float(np.min(aris))


def leverage(daily_wh, peak_share, labels):
    """Share of peak energy over share of total energy, per cluster."""
    t = pd.DataFrame({"cluster": labels, "total": daily_wh, "peak": daily_wh * peak_share})
    g = t.groupby("cluster")[["total", "peak"]].sum()
    g["share_of_use"] = g.total / g.total.sum()
    g["share_of_peak"] = g.peak / g.peak.sum()
    g["leverage"] = g.share_of_peak / g.share_of_use
    return g


def heated_homes():
    a = pd.read_csv(APPLIANCES, encoding="utf-8-sig")
    return set(a.loc[a.appliancetype.isin(["electricshower", "electricheater"]), "homeid"])


def plot_centroids(centers, names, window):
    fig, ax = plt.subplots(figsize=(8, 4))
    for i, c in enumerate(centers):
        ax.plot(range(24), c, lw=2, label=f"{i}: {names[i]}")
    ax.axvspan(17, 20, color="orange", alpha=0.15)
    ax.axhline(1 / 24, color="grey", lw=0.8, ls=":")
    style_hour_axis(ax)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / f"{window}_centroids.png", dpi=150)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--window", choices=WINDOWS, default="full")
    p.add_argument("--k", type=int, help="chosen k; omit to run the k sweep only")
    p.add_argument("--names", help="comma-separated routine names, in cluster id order")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    print("step 1: load and filter")
    full = load(args.window)
    print("step 2: balance homes")
    bal = balance(full, args.window)
    print("step 3: feature matrix")
    X = features(bal)
    print(f"  X shape {X.shape}")
    print("step 4: mean profiles")
    plot_means(bal, args.window)

    if args.k is None:
        print("step 5: k sweep")
        sweep_k(X, args.window)
        print("pick k from the plots, then rerun with --k")
        return

    k = args.k
    print(f"step 6: reference fit, k={k}")
    km = fit(X, k, SEED)
    bal["cluster"], centers = relabel_by_peak_hour(km)
    assert np.abs(centers.sum(axis=1) - 1).max() < 1e-6
    sizes = bal.cluster.value_counts(normalize=True).sort_index()
    print("  share of balanced days:", sizes.round(3).to_dict())

    print("step 7: seed stability")
    ari_med, ari_min = seed_stability(X, k)
    print(f"  ARI over 10 seeds: median {ari_med:.3f}, min {ari_min:.3f}")

    # Leverage on all kept days (before balancing): assign each to the nearest reference centroid.
    full["cluster"] = np.argmin(((features(full)[:, None, :] - centers[None]) ** 2).sum(axis=2), axis=1)

    print("step 8: describe routines")
    names = args.names.split(",") if args.names else [f"cluster {i}" for i in range(k)]
    assert len(names) == k
    plot_centroids(centers, names, args.window)
    heated = heated_homes()
    full["heated_home"] = full.homeid.isin(heated)

    print("step 9: peak leverage (all kept days, before balancing)")
    lev = leverage(full.daily_wh.to_numpy(np.float64), full[PEAK].sum(axis=1).to_numpy(np.float64), full.cluster)
    assert abs(lev.share_of_use.sum() - 1) < 1e-9 and abs(lev.share_of_peak.sum() - 1) < 1e-9

    by = full.groupby("cluster")
    summary = pd.DataFrame({
        "cluster": range(k),
        "name": names,
        "share_of_days": by.size() / len(full),
        "share_of_homes": by.homeid.nunique() / full.homeid.nunique(),
        "peak_share_mean": by.apply(lambda g: g[PEAK].sum(axis=1).mean()),
        "share_of_use": lev.share_of_use,
        "share_of_peak": lev.share_of_peak,
        "leverage": lev.leverage,
        "weekend_share": by.is_weekend.mean(),
        "heated_home_share": by.heated_home.mean(),
        "mean_daily_wh": by.daily_wh.mean(),
    })
    for h, col in enumerate(HOURS):
        summary[col] = centers[:, h]
    print(summary.drop(columns=HOURS).round(3).to_string(index=False))
    print(f"  all kept days: weekend share {full.is_weekend.mean():.3f}, "
          f"heated-home share {full.heated_home.mean():.3f}")

    print("step 11: export")
    labels = full[["homeid", "date", "cluster"]].copy()
    labels["date"] = labels.date.dt.strftime("%Y-%m-%d")
    labels.to_csv(OUT / f"{args.window}_labels.csv", index=False)
    summary.to_csv(OUT / f"{args.window}_summary.csv", index=False)
    assert len(labels) == len(full) and set(labels.cluster) <= set(summary.cluster)
    with open(OUT / f"{args.window}_run.txt", "w") as f:
        f.write(f"window={args.window} k={k} seed={SEED} cap={CAP} min_coverage={MIN_COVERAGE}\n")
        f.write(f"kept_days={len(full)} homes={full.homeid.nunique()} balanced_days={len(bal)}\n")
        f.write(f"seed_ari_median={ari_med:.4f} seed_ari_min={ari_min:.4f}\n")
    print(f"  wrote {OUT}/{args.window}_labels.csv, _summary.csv, _run.txt")


if __name__ == "__main__":
    main()
