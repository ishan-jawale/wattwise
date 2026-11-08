"""Appliance energy in the 17:00-20:00 window, per day routine, for one enhanced home.

    .venv/bin/python clustering/appliances.py --home 62

Writes clustering/output/home{N}_appliance_peak.csv (one row per routine) and
home{N}_appliance_hours.csv (share of each appliance's energy by local hour).
Plug readings come at irregular times. Each reading is held until the next one,
for at most 65 minutes (IDEAL docs: "reading on change (or approx every hour)").
"""
import argparse
import glob

import pandas as pd

from kmeans_reference import OUT

SENSORS = "data/ideal/sensordata"
HOLD_S = 3900  # IDEAL docs: plugs report "on change (or approx every hour)"


def plug_hours(home):
    parts = []
    for f in glob.glob(f"{SENSORS}/home{home}_*electric-appliance*.csv.gz"):
        app = f.split("_")[-1].removesuffix(".csv.gz")
        d = pd.read_csv(f, header=None, names=["ts", "w"], parse_dates=["ts"])
        d["wh"] = d.w * d.ts.diff().dt.total_seconds().shift(-1).clip(upper=HOLD_S).fillna(0) / 3600
        t = d.ts.dt.tz_localize("UTC").dt.tz_convert("Europe/London")
        parts.append(pd.DataFrame({"date": t.dt.date, "hour": t.dt.hour, "app": app, "wh": d.wh}))
    return pd.concat(parts).groupby(["date", "hour", "app"]).wh.sum().unstack(fill_value=0).reset_index()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--home", type=int, default=62)
    home = p.parse_args().home

    plugs = plug_hours(home)
    apps = [c for c in plugs.columns if c not in ("date", "hour")]
    mains = pd.read_parquet(f"wattwise/output/hourly_load_home{home}.parquet")[["date", "hour", "energy_wh"]]
    mains["date"] = pd.to_datetime(mains.date).dt.date
    labels = pd.read_csv(OUT / "full_labels.csv").query("homeid == @home")
    labels["date"] = pd.to_datetime(labels.date).dt.date
    names = pd.read_csv(OUT / "full_summary.csv")[["cluster", "name"]]

    m = (mains.merge(plugs, on=["date", "hour"], how="left").fillna(0)
              .merge(labels[["date", "cluster"]], on="date").merge(names, on="cluster"))
    m["other"] = (m.energy_wh - m[apps].sum(axis=1)).clip(lower=0)
    peak = m[m.hour.isin([17, 18, 19])]

    rows = []
    for (cluster, name), g in peak.groupby(["cluster", "name"]):
        days = g.date.nunique()
        row = {"cluster": cluster, "routine": name, "days": days, "peak_wh_per_day": g.energy_wh.sum() / days}
        row.update({f"{a}_wh_per_day": g[a].sum() / days for a in apps + ["other"]})
        rows.append(row)
    out = pd.DataFrame(rows)
    out.to_csv(OUT / f"home{home}_appliance_peak.csv", index=False)

    hours = m.groupby("hour")[apps].sum()
    (hours / hours.sum()).reset_index().to_csv(OUT / f"home{home}_appliance_hours.csv", index=False)

    share_all = m[apps].sum() / m.energy_wh.sum()
    print(f"home {home}: {m.date.nunique()} labelled days, plugs {share_all.sum():.0%} of whole-home energy")
    print(out.round(0).to_string(index=False))


if __name__ == "__main__":
    main()
