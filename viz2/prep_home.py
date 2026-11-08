"""Build the Viz 2 data files for one enhanced home.

    .venv/bin/python viz2/prep_home.py --home 62

Run from the project folder. Writes viz2/data/home{N}/:
  overview.json      one row per local day: kWh per series, routine label, mean room temperatures
  YYYY-MM.json       1-minute power (W) per series and 10-minute room temperatures (tenths of a degree C)

All times are Europe/London wall-clock time. The spring clock-change hour is empty and
the autumn repeated hour is averaged, so each month is a plain minute grid.
Plug readings come at irregular times: each reading is held until the next one, for at
most 65 minutes (IDEAL docs: "reading on change (or approx every hour)"). Same rule as clustering/appliances.py.
"""
import argparse
import glob
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

SENSORS = "data/ideal/sensordata"
HOLD_S = 3900  # IDEAL docs: plugs report "on change (or approx every hour)"
GRID_S = 10


def local_minutes(series_utc):
    """UTC minute series -> London wall-clock minute series (autumn duplicate hour averaged)."""
    idx = series_utc.index.tz_localize("UTC").tz_convert("Europe/London").tz_localize(None)
    return series_utc.groupby(idx).mean()


def mains_minutes(home):
    f = glob.glob(f"{SENSORS}/home{home}_*electric-mains_electric-combined.csv.gz")[0]
    df = duckdb.sql(f"""
        select time_bucket(interval 1 minute, ts) as m, avg(w) as w
        from read_csv('{f}', header=false, columns={{'ts': 'TIMESTAMP', 'w': 'DOUBLE'}})
        where w >= 0 group by 1 order by 1""").df()
    return local_minutes(df.set_index("m").w)


def plug_minutes(path):
    d = pd.read_csv(path, header=None, names=["ts", "w"], parse_dates=["ts"])
    t = d.ts.to_numpy("datetime64[s]").astype(np.int64)
    w = d.w.to_numpy(float)
    start = t[0] - t[0] % 60
    grid = np.arange(start, t[-1] + HOLD_S, GRID_S)
    i = np.searchsorted(t, grid, side="right") - 1
    held = np.where((i >= 0) & (grid - t[np.clip(i, 0, None)] < HOLD_S), w[np.clip(i, 0, None)], 0.0)
    per_min = 60 // GRID_S
    n = len(held) // per_min * per_min
    minutes = held[:n].reshape(-1, per_min).mean(axis=1)
    idx = pd.to_datetime(start + 60 * np.arange(len(minutes)), unit="s")
    return local_minutes(pd.Series(minutes, index=idx))


def temp_10min(path):
    df = duckdb.sql(f"""
        select time_bucket(interval 10 minute, ts) as m, avg(v) as v
        from read_csv('{path}', header=false, columns={{'ts': 'TIMESTAMP', 'v': 'DOUBLE'}})
        group by 1 order by 1""").df()
    s = df.set_index("m").v
    idx = s.index.tz_localize("UTC").tz_convert("Europe/London").tz_localize(None)
    return s.groupby(idx).mean()


def ints(a):
    return [None if np.isnan(v) else int(round(v)) for v in a]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--home", type=int, default=62)
    home = p.parse_args().home
    out = Path(f"viz2/data/home{home}")
    out.mkdir(parents=True, exist_ok=True)

    plugs = {}
    for f in sorted(glob.glob(f"{SENSORS}/home{home}_*electric-appliance*.csv.gz")):
        name = f.split("_")[-1].removesuffix(".csv.gz")
        s = plug_minutes(f)
        # two plugs of one type (e.g. a replaced sensor): add them
        plugs[name] = plugs[name].add(s, fill_value=0) if name in plugs else s
        print(f"plug {name}: {len(s)} minutes")
    mains = mains_minutes(home)
    print(f"mains: {mains.notna().sum()} minutes")
    temps = {}
    for f in sorted(glob.glob(f"{SENSORS}/home{home}_*room_temperature*.csv.gz")):
        room = "".join(c for c in f.split("_")[1] if not c.isdigit())
        n = sum(r.startswith(room) for r in temps)
        temps[f"{room} {n + 1}" if n else room] = temp_10min(f)
    print(f"temperatures: {', '.join(temps)}")

    start = min(s.index.min() for s in plugs.values()).normalize()
    end = max(s.index.max() for s in plugs.values()).normalize() + pd.Timedelta(days=1)
    grid = pd.date_range(start, end, freq="min", inclusive="left")
    P = pd.DataFrame({k: v.reindex(grid).fillna(0) for k, v in plugs.items()})
    m = mains.reindex(grid)
    P[m.isna()] = np.nan  # no whole-home reading -> no stack either
    other = (m - P.sum(axis=1, min_count=1)).clip(lower=0)
    tgrid = pd.date_range(start, end, freq="10min", inclusive="left")
    T = pd.DataFrame({k: v.reindex(tgrid) for k, v in temps.items()})

    series = list(plugs) + ["other"]
    for month, rows in P.groupby(P.index.to_period("M")):
        tm = T[T.index.to_period("M") == month]
        doc = {"start": rows.index[0].strftime("%Y-%m-%dT%H:%M"), "step_min": 1, "n": len(rows),
               "mains": ints(m.loc[rows.index].to_numpy()),
               "series": {k: ints(rows[k].to_numpy()) for k in plugs},
               "temp_start": tm.index[0].strftime("%Y-%m-%dT%H:%M"), "temp_step_min": 10,
               "temps": {k: ints(tm[k].to_numpy()) for k in temps}}
        doc["series"]["other"] = ints(other.loc[rows.index].to_numpy())
        (out / f"{month}.json").write_text(json.dumps(doc, separators=(",", ":")))

    labels = pd.read_csv("clustering/output/full_labels.csv").query("homeid == @home")
    names = pd.read_csv("clustering/output/full_summary.csv").set_index("cluster").name
    routine = dict(zip(labels.date, labels.cluster))
    day = P.index.normalize()
    kwh = P.groupby(day).sum(min_count=1) / 60 / 1000
    kwh["other"] = other.groupby(day).sum(min_count=1) / 60 / 1000
    kwh["mains"] = m.groupby(day).sum(min_count=1) / 60 / 1000
    cover = m.notna().groupby(day).mean()
    tday = T.groupby(T.index.normalize()).mean() / 10
    days = []
    for d in kwh.index:
        key = d.strftime("%Y-%m-%d")
        days.append({"date": key, "coverage": round(float(cover[d]), 3), "routine": int(routine[key]) if key in routine else None,
                     "kwh": {k: (None if np.isnan(kwh.at[d, k]) else round(float(kwh.at[d, k]), 3)) for k in series + ["mains"]},
                     "temp": {k: (None if d not in tday.index or np.isnan(tday.at[d, k]) else round(float(tday.at[d, k]), 1)) for k in temps}})
    home_row = pd.read_csv("data/ideal/metadata/home.csv", encoding="utf-8-sig").query("homeid == @home").iloc[0]
    meta = {"home": home, "series": series, "rooms": list(temps), "routines": names.to_dict(),
            "hometype": home_row.hometype, "residents": int(home_row.residents), "location": home_row.location,
            "months": sorted(f.stem for f in out.glob("????-??.json")), "days": days}
    (out / "overview.json").write_text(json.dumps(meta, separators=(",", ":")))
    total = sum(f.stat().st_size for f in out.glob("*.json")) / 1e6
    print(f"wrote {len(meta['months'])} month files + overview.json to {out} ({total:.1f} MB)")


if __name__ == "__main__":
    main()
