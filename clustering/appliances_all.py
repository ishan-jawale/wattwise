"""What fills the evening peak window on evening-peak days, across all enhanced homes.

    .venv/bin/python clustering/appliances_all.py

For each enhanced home, compares the 17:00-20:00 energy on its evening-peak days (routines with
L > 1 in the full-period run) with its other labelled days, split into appliance groups.
Whole-home energy is WattWise hourly load; plug energy uses the hold rule in appliances.py.
Writes clustering/output/appliance_peak_by_home.csv and appliance_peak_summary.csv.
"""
import glob

import pandas as pd

from appliances import HOLD_S, SENSORS
from kmeans_reference import OUT

GROUPS = {
    "cold": ["fridgefreezer", "freezer", "fridge"],
    "laundry": ["washingmachine", "washingmachinetumbledrier", "tumbledrier"],
    "dishwasher": ["dishwasher"],
    "kettle": ["kettle"],
    "cooking": ["microwave", "toaster", "grill", "electricoven"],
    "heating": ["electricheater"],
    "other plugs": ["vacuumcleaner", "other", "appliance", "dehumidifier"],
}
GROUP_OF = {a: g for g, apps in GROUPS.items() for a in apps}
PEAK_HOURS = [17, 18, 19]
MIN_DAYS = 10  # need this many evening-peak days and other days in a home


def plug_peak_wh(home):
    """Plug energy (Wh) per local date and appliance group, 17:00-20:00 only, and which
    groups reported at all on each date (a plug with no reading that day was offline)."""
    parts, seen = [], []
    for f in glob.glob(f"{SENSORS}/home{home}_*electric-appliance*.csv.gz"):
        group = GROUP_OF[f.split("_")[-1].removesuffix(".csv.gz")]
        d = pd.read_csv(f, header=None, names=["ts", "w"], parse_dates=["ts"])
        d["wh"] = d.w * d.ts.diff().dt.total_seconds().shift(-1).clip(upper=HOLD_S).fillna(0) / 3600
        t = d.ts.dt.tz_localize("UTC").dt.tz_convert("Europe/London")
        seen.append(pd.DataFrame({"date": t.dt.strftime("%Y-%m-%d").unique(), "group": group}))
        keep = t.dt.hour.isin(PEAK_HOURS)
        parts.append(pd.DataFrame({"date": t[keep].dt.strftime("%Y-%m-%d"), "group": group, "wh": d.wh[keep]}))
    if not parts:
        return None, None
    wh = pd.concat(parts).groupby(["date", "group"]).wh.sum().unstack(fill_value=0)
    online = pd.concat(seen).drop_duplicates().assign(on=True).pivot(index="date", columns="group", values="on")
    return wh, online.notna() & online.astype(bool, errors="ignore").fillna(False).astype(bool)


def main():
    homes = pd.read_csv("data/ideal/metadata/home.csv", encoding="utf-8-sig")
    enhanced = sorted(homes.loc[homes.install_type == "enhanced", "homeid"])
    names = pd.read_csv(OUT / "full_summary.csv")
    evening = set(names.loc[names.leverage > 1, "cluster"])
    labels = pd.read_csv(OUT / "full_labels.csv")
    hourly = pd.read_parquet("wattwise/output/hourly_load.parquet", columns=["homeid", "date", "hour", "energy_wh"])
    hourly = hourly[hourly.hour.isin(PEAK_HOURS) & hourly.homeid.isin(enhanced)]
    hourly["date"] = pd.to_datetime(hourly.date).dt.strftime("%Y-%m-%d")
    mains = hourly.groupby(["homeid", "date"]).energy_wh.sum()

    rows = []
    for home in enhanced:
        plugs, online = plug_peak_wh(home)
        lab = labels[labels.homeid == home]
        if plugs is None or lab.empty:
            continue
        d = lab.set_index("date")[["cluster"]].join(mains.loc[home].rename("peak_wh"), how="inner")
        d = d.join(plugs, how="left").fillna(0)
        on = online.reindex(d.index).fillna(False).astype(bool)
        d["evening"] = d.cluster.isin(evening)
        for ev, g in d.groupby("evening"):
            row = {"homeid": home, "evening": ev, "days": len(g), "peak_wh": g.peak_wh.mean()}
            for grp in GROUPS:  # mean over the days this group's plugs were online only
                days_on = on.loc[g.index, grp] if grp in on else pd.Series(False, index=g.index)
                vals = g[grp] if grp in g else pd.Series(0.0, index=g.index)  # online but no peak-hour reading = 0 Wh
                row[grp] = vals[days_on].mean() if days_on.sum() >= MIN_DAYS else float("nan")
                row[f"{grp}_days"] = int(days_on.sum())
            row["has"] = " ".join(grp for grp in GROUPS if grp in plugs.columns)
            rows.append(row)
    per = pd.DataFrame(rows)
    per.to_csv(OUT / "appliance_peak_by_home.csv", index=False)

    wide = per.pivot(index="homeid", columns="evening")
    ok = (wide["days"][True] >= MIN_DAYS) & (wide["days"][False] >= MIN_DAYS)
    homes_ok = wide.index[ok]
    out = []
    for col in ["peak_wh", *GROUPS]:
        diff = (wide[col][True] - wide[col][False])[homes_ok].dropna()
        out.append({"part": col, "homes_with_data": len(diff),
                    "evening_days_wh": wide[col][True][diff.index].mean(), "other_days_wh": wide[col][False][diff.index].mean(),
                    "extra_wh_mean": diff.mean(), "extra_wh_median": diff.median()})
    summ = pd.DataFrame(out)
    extra_total = summ.loc[summ.part == "peak_wh", "extra_wh_mean"].iloc[0]
    summ["share_of_extra"] = summ.extra_wh_mean / extra_total  # rough: groups are averaged over different homes
    summ.to_csv(OUT / "appliance_peak_summary.csv", index=False)
    print(f"{len(homes_ok)} enhanced homes with >= {MIN_DAYS} evening-peak and other days")
    print(summ.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
