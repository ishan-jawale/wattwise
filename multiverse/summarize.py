"""Summarize the multiverse: robustness per routine, sensitivity per choice, named findings.

    python multiverse/summarize.py

Reads multiverse/output/runs.csv and routines.csv (from run_grid.py).

Outputs:
  multiverse/output/routine_robustness.csv  per reference routine, over the runs that match it
  multiverse/output/sensitivity.csv         per choice and option: early-evening leverage and ARI
  multiverse/output/findings.csv            named findings and the share of runs where each holds
  multiverse/output/quality.csv             per algorithm and k: silhouette, smallest cluster, ARI
"""
import pandas as pd

runs = pd.read_csv("multiverse/output/runs.csv")
routines = pd.read_csv("multiverse/output/routines.csv")
CHOICES = ["coverage", "k", "algorithm", "days", "peak"]
n_runs = len(runs)

# ---------- per routine ----------
matched = routines[routines["routine"] != "unmatched"]
robust = matched.groupby("routine").agg(
    runs_matched=("run_id", "size"),
    median_leverage=("leverage", "median"), min_leverage=("leverage", "min"), max_leverage=("leverage", "max"),
    share_leverage_above_1=("leverage", lambda s: (s > 1).mean()),
    median_peak_share=("peak_share", "median"), median_days_share=("days_share", "median"),
    median_match_distance=("match_distance", "median"), max_match_distance=("match_distance", "max"))
robust["match_rate"] = robust["runs_matched"] / n_runs
ref = matched[matched["run_id"].isin(runs.loc[runs["is_reference"], "run_id"])].set_index("routine")["leverage"]
robust["reference_leverage"] = ref
robust = robust.sort_values("median_leverage", ascending=False)
robust.round(3).to_csv("multiverse/output/routine_robustness.csv")

# ---------- per choice ----------
early = matched[matched["routine"] == "Early-evening"].merge(runs[["run_id", "ari"]], on="run_id")
parts = []
for c in CHOICES:
    g = early.groupby(c).agg(runs=("run_id", "size"), median_leverage=("leverage", "median"),
                             min_leverage=("leverage", "min"), max_leverage=("leverage", "max"))
    g = g.join(runs.groupby(c).agg(median_ari=("ari", "median"), median_home_days=("home_days", "median")))
    g = g.reset_index().rename(columns={c: "option"})
    g.insert(0, "choice", c)
    g["option"] = g["option"].astype(str)
    parts.append(g)
sens = pd.concat(parts, ignore_index=True)
# spread of the option medians: how much this one choice moves the result
sens["choice_effect"] = sens.groupby("choice")["median_leverage"].transform(lambda s: s.max() - s.min())
sens.round(3).to_csv("multiverse/output/sensitivity.csv", index=False)

# ---------- named findings ----------
top = routines.loc[routines.groupby("run_id")["leverage"].idxmax()].set_index("run_id")
by_run = matched.pivot_table(index="run_id", columns="routine", values=["leverage", "peak_share"])
findings = [
    ("Early-evening routine is matched", early["run_id"].nunique(), n_runs),
    ("Early-evening leverage > 1", (early["leverage"] > 1).sum(), len(early)),
    ("Early-evening leverage > 1.3", (early["leverage"] > 1.3).sum(), len(early)),
    ("The highest-leverage cluster is the early-evening routine", (top["routine"] == "Early-evening").sum(), n_runs),
    ("The highest-leverage cluster peaks between 16:00 and 20:00", top["peak_hour"].between(16, 19).sum(), n_runs),
    ("Some cluster has leverage > 1.3", (top["leverage"] > 1.3).sum(), n_runs),
    ("Steady / daytime leverage < 1", (by_run[("leverage", "Steady / daytime")] < 1).sum(),
     by_run[("leverage", "Steady / daytime")].notna().sum()),
    ("Steady / daytime has the largest share of peak energy",
     (by_run["peak_share"].idxmax(axis=1) == "Steady / daytime").sum(), len(by_run)),
    ("Morning routines (Mid-morning, Sharp morning) have leverage < 1",
     ((by_run[("leverage", "Mid-morning")] < 1) & (by_run[("leverage", "Sharp morning")] < 1)).sum(),
     (by_run[("leverage", "Mid-morning")].notna() & by_run[("leverage", "Sharp morning")].notna()).sum()),
]
findings = pd.DataFrame(findings, columns=["finding", "runs_hold", "runs_tested"])
findings["share"] = findings["runs_hold"] / findings["runs_tested"]
findings.round(3).to_csv("multiverse/output/findings.csv", index=False)

# ---------- cluster quality (E2) ----------
smallest = routines.groupby("run_id")["days_share"].min().rename("smallest_cluster_share")
q = runs.merge(smallest, on="run_id").groupby(["algorithm", "k"]).agg(
    median_silhouette=("silhouette", "median"), min_silhouette=("silhouette", "min"),
    median_smallest_cluster_share=("smallest_cluster_share", "median"),
    median_ari=("ari", "median"), min_ari=("ari", "min")).reset_index()
q.round(3).to_csv("multiverse/output/quality.csv", index=False)

print("routines:\n", robust[["runs_matched", "reference_leverage", "median_leverage", "min_leverage",
                             "max_leverage", "share_leverage_above_1", "median_match_distance"]].round(2).to_string())
print("\nearly-evening leverage and ARI by choice:\n", sens.round(2).to_string(index=False))
print("\nfindings:\n", findings.round(2).to_string(index=False))
print("\nquality:\n", q.round(3).to_string(index=False))
print("\nARI: median", round(runs["ari"].median(), 3), " range", round(runs["ari"].min(), 3), "-",
      round(runs["ari"].max(), 3))
