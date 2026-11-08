"""Robustness sweep: coverage threshold x k (3 to 10), for both windows.

    python clustering/sweep.py

For each run, the "peak routines" are the clusters whose centroid puts at least
25% of the day into 17:00-20:00 (twice a flat day). The rule "centroid is highest
in 17-19" was tried first, but it also caught near-flat daytime clusters whose
maximum is barely at 17:00. Clusters are not matched across runs.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import silhouette_score

from kmeans_reference import (K_RANGE, OUT, PEAK, SEED, cap_days, features, fit, leverage, load,
                              progress, relabel_by_peak_hour)

rows = []
total = 2 * 3 * len(K_RANGE)
for window in ["winter", "full"]:
    for cov in [0.5, 0.8, 0.9]:
        kept = load(window, cov, verbose=False)
        bal = cap_days(kept)
        X = features(bal)
        for k in K_RANGE:
            progress("robustness sweep", len(rows), total, f"{window}, coverage {cov}, k = {k}")
            km = fit(X, k, SEED)
            labels, centers = relabel_by_peak_hour(km)
            peak_hour = centers.argmax(axis=1)
            Xk = features(kept)
            kept_labels = np.argmin(((Xk[:, None, :] - centers[None]) ** 2).sum(axis=2), axis=1)
            lev = leverage(kept.daily_wh.to_numpy(np.float64), kept[PEAK].sum(axis=1).to_numpy(np.float64),
                           kept_labels)
            window_share = centers[:, 17:20].sum(axis=1)
            is_peak = window_share >= 0.25
            days = np.bincount(kept_labels, minlength=k) / len(kept_labels)
            rows.append({
                "window": window,
                "min_coverage": cov,
                "k": k,
                "kept_days": len(kept),
                "homes": kept.homeid.nunique(),
                "silhouette": silhouette_score(X, labels, sample_size=min(10000, len(X)), random_state=SEED),
                "peak_hours": " ".join(str(h) for h in peak_hour),
                "n_peak_routines": int(is_peak.sum()),
                "peak_routines_share_of_days": days[is_peak].sum(),
                "peak_routines_share_of_peak": lev.share_of_peak[is_peak].sum(),
                "peak_routines_L": lev.share_of_peak[is_peak].sum() / lev.share_of_use[is_peak].sum(),
                "top_routine_L": lev.leverage.iloc[window_share.argmax()],
                "min_L_peak_routine": lev.leverage[is_peak].min(),
                "max_L_other_routine": lev.leverage[~is_peak].max(),
            })
            print({k_: (round(v, 3) if isinstance(v, float) else v) for k_, v in rows[-1].items()})
            pd.DataFrame(rows).to_csv(OUT / "sweep.csv", index=False)

out = pd.DataFrame(rows)
progress("robustness sweep", total, total, "done")
print(out.drop(columns=["homes"]).round(3).to_string(index=False))
