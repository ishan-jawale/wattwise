"""Specification curve: early-evening leverage in every run, sorted, with the run settings below.

    python multiverse/spec_curve.py

Output: multiverse/output/spec_curve.png
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

runs = pd.read_csv("multiverse/output/runs.csv")
routines = pd.read_csv("multiverse/output/routines.csv")
early = routines[routines["routine"] == "Early-evening"][["run_id", "leverage"]]
d = runs.merge(early, on="run_id").sort_values("leverage").reset_index(drop=True)
missing = len(runs) - len(d)

STRIP = [("coverage", [0.7, 0.8, 0.9]), ("k", [4, 5, 6]), ("algorithm", ["kmeans", "kshape"]),
         ("days", ["all", "weekdays"]), ("peak", ["fixed", "top5"])]
labels = {"kmeans": "k-means", "kshape": "k-Shape", "all": "all days", "weekdays": "weekdays",
          "fixed": "5-8 pm", "top5": "top 5% hours"}

fig, (top, bottom) = plt.subplots(2, 1, figsize=(11, 7), sharex=True, gridspec_kw={"height_ratios": [2, 3]})
colors = ["#c0392b" if r else "#1f6f8b" for r in d["is_reference"]]
top.scatter(d.index, d["leverage"], c=colors, s=22, zorder=3)
top.axhline(1, color="grey", lw=1, ls="--")
top.text(len(d) - 1, 0.99, "fair share (leverage 1)", color="grey", fontsize=8, va="top", ha="right")
top.set_ylabel("Early-evening leverage\n(peak share / energy share)")
title = f"Early-evening leverage across {len(d)} runs, sorted (red = reference run)"
if missing:
    title += f"; {missing} runs have no early-evening match"
top.set_title(title, fontsize=11)
top.grid(axis="y", alpha=0.3)

y = 0
ticks = []
for choice, options in STRIP:
    for o in options:
        on = d[choice].astype(str) == str(o)
        bottom.scatter(d.index[on], [y] * on.sum(), marker="|", s=60, color="black")
        ticks.append((y, f"{choice}: {labels.get(o, o)}"))
        y -= 1
    y -= 0.6
bottom.set_yticks([t[0] for t in ticks], [t[1] for t in ticks], fontsize=8)
bottom.set_xlabel("Runs, sorted by early-evening leverage")
bottom.set_xticks([])
for s in ["top", "right"]:
    top.spines[s].set_visible(False)
    bottom.spines[s].set_visible(False)
fig.tight_layout()
fig.savefig("multiverse/output/spec_curve.png", dpi=160)
print("wrote multiverse/output/spec_curve.png")
