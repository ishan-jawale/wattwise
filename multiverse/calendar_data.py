"""Write calendar data. Each run stores one cluster digit or dot per home-day, in CSV row order."""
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
with open("multiverse/output/calendar_labels.txt", "w") as file:
    file.write("\n".join(lines) + "\n")
print(len(days), "home-days,", len(lines) - 1, "runs")
