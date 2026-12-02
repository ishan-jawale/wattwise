"""How much do hourly averages overstate direct solar self-use? (Wright and Firth 2007)

    python solar/averaging_error.py

Takes the 3 homes with the most retained home-days (62, 68, 64), downloads only their
1-second mains files from IDEAL DataShare into solar/data/mains/ (git ignores it),
and compares, on their retained home-days, for 3 kWp south, calibrated, no battery:

  hourly:  min(mean load in the hour, solar in the hour)
  second:  mean over the hour's seconds of min(load that second, solar in the hour)

Solar is only hourly, so it is held flat inside each hour. This measures the error from
averaging the load only. Cloud changes inside an hour would add to it.

Output: solar/output/averaging_error.csv, one row per home.
"""
import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, "viz2")
from fetch_appliance_data import HOUSEHOLD_ZIP, HttpFile

HOMES = [62, 68, 64]
OUT = Path("solar/data/mains")
OUT.mkdir(parents=True, exist_ok=True)

z = None
files = {}
for home in HOMES:
    found = list(OUT.glob(f"home{home}_*electric-mains_electric-combined.csv.gz"))
    if found:
        files[home] = found[0]
        continue
    if z is None:
        z = zipfile.ZipFile(io.BufferedReader(HttpFile(HOUSEHOLD_ZIP), buffer_size=1 << 20))
    info = [i for i in z.infolist() if Path(i.filename).name.startswith(f"home{home}_")
            and "electric-mains_electric-combined" in i.filename][0]
    dest = OUT / Path(info.filename).name
    part = dest.with_name(dest.name + ".part")
    print(f"downloading {dest.name} ({info.compress_size / 1e6:.0f} MB)", flush=True)
    with z.open(info) as src, open(part, "wb") as dst:
        while chunk := src.read(1 << 22):
            dst.write(chunk)
    part.rename(dest)
    files[home] = dest

days = pd.read_csv("wattwise/clustering/data/homeday_profiles_clustered.csv", usecols=["homeid", "date"])
# homes 62, 68 and 64 are all in Edinburgh
solar = pd.read_parquet("solar/data/solar_hourly.parquet", columns=["area", "date", "hour", "south_cal"])
solar = solar[solar["area"] == "Edinburgh"]
solar["pv_w"] = solar["south_cal"] * 3 * 1000  # kWh in one hour for 3 kWp = mean W

rows = []
for home in HOMES:
    print("reading", files[home].name, flush=True)
    s = pd.read_csv(files[home], header=None, names=["ts", "w"])
    s["ts"] = pd.to_datetime(s["ts"], utc=True).dt.floor("s")
    s = s[s["w"] >= 0].groupby("ts", as_index=False)["w"].mean()
    local = s["ts"].dt.tz_convert("Europe/London")
    s["date"] = local.dt.strftime("%Y-%m-%d")
    s["hour"] = local.dt.hour
    s = s[s["date"].isin(days.loc[days["homeid"] == home, "date"])]
    s = s.merge(solar[["date", "hour", "pv_w"]], on=["date", "hour"])
    s["direct_w"] = np.minimum(s["w"], s["pv_w"])

    h = s.groupby(["date", "hour"]).agg(load_w=("w", "mean"), pv_w=("pv_w", "first"),
                                        second_direct_w=("direct_w", "mean"))
    h["hourly_direct_w"] = np.minimum(h["load_w"], h["pv_w"])
    hourly = h["hourly_direct_w"].sum()
    second = h["second_direct_w"].sum()
    rows.append({"homeid": home, "home_days": h.index.get_level_values("date").nunique(),
                 "load_kwh": h["load_w"].sum() / 1000,
                 "direct_kwh_hourly": hourly / 1000, "direct_kwh_second": second / 1000,
                 "share_of_use_hourly": hourly / h["load_w"].sum(),
                 "share_of_use_second": second / h["load_w"].sum(),
                 "overstatement": hourly / second - 1})
    print(rows[-1], flush=True)

out = pd.DataFrame(rows)
out.to_csv("solar/output/averaging_error.csv", index=False)
print(out.round(3).to_string(index=False))
