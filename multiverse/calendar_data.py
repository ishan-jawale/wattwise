"""Data for the coverage calendar on the wattwise page (section 5).

    python multiverse/calendar_data.py

Reads every home-day in wattwise/output/homeday_profiles.parquet and the run labels in
multiverse/output/labels.parquet (from run_grid.py).

Outputs:
  multiverse/output/calendar_days.csv   one row per home-day: homeid, day (days since the
                                        first date), min hourly coverage (%), complete (0/1)
  multiverse/output/calendar_labels.txt first line: first date. Then one line per run:
                                        run_id, a tab, and one character per home-day in the
                                        order of calendar_days.csv: "." = not kept, or the
                                        run's cluster number
"""
import pandas as pd

days = pd.read_parquet("wattwise/output/homeday_profiles.parquet",
                       columns=["homeid", "date", "min_hour_coverage", "complete"])
days["date"] = days["date"].astype(str)
days = days.sort_values(["homeid", "date"]).reset_index(drop=True)
first = pd.to_datetime(days["date"]).min()

out = pd.DataFrame({"homeid": days["homeid"],
                    "day": (pd.to_datetime(days["date"]) - first).dt.days,
                    "coverage": (days["min_hour_coverage"] * 100).round().astype(int),
                    "complete": days["complete"].astype(int)})
out.to_csv("multiverse/output/calendar_days.csv", index=False)

labels = pd.read_parquet("multiverse/output/labels.parquet")
labels["date"] = labels["date"].astype(str)
key = days[["homeid", "date"]].reset_index()
lines = [first.strftime("%Y-%m-%d")]
for run_id, g in labels.groupby("run_id"):
    chars = ["."] * len(days)
    m = g.merge(key, on=["homeid", "date"])
    for i, c in zip(m["index"], m["cluster"]):
        chars[i] = str(c)
    lines.append(run_id + "\t" + "".join(chars))
open("multiverse/output/calendar_labels.txt", "w").write("\n".join(lines) + "\n")
print(len(days), "home-days,", len(lines) - 1, "runs")
