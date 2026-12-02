"""Build one hourly solar table on wattwise local time.

    python solar/build_solar.py

PVGIS stamps "20160101:0011" mean the average over UTC hour 00:00 to 01:00.
PV_Live stamps mark the end of each half hour, so 00:30 and 01:00 make UTC hour 00.
Both are converted to Europe/London local date and hour, the same clock as
homeday_profiles (p00 to p23).

Calibration: for each month, PV_Live kWh per kWp (region 18) divided by PVGIS south
kWh per kWp. The same factor is applied to all three directions.

Output: solar/data/solar_hourly.csv, one row per UTC hour, with kWh per kWp
for each direction, raw and calibrated.
"""
import json

import pandas as pd

pv = None
for direction in ["south", "east", "west"]:
    with open(f"solar/data/raw/pvgis_{direction}.json") as f:
        hours = json.load(f)["outputs"]["hourly"]
    d = pd.DataFrame(hours)[["time", "P"]]
    d["utc"] = pd.to_datetime(d["time"].str[:11], format="%Y%m%d:%H", utc=True)
    d[direction] = d["P"] / 1000  # W for 1 kWp over one hour -> kWh per kWp
    d = d[["utc", direction]]
    pv = d if pv is None else pv.merge(d, on="utc")

live = pd.read_csv("solar/data/raw/pvlive_region18.csv")
live["utc"] = pd.to_datetime(live["datetime_gmt"], utc=True) - pd.Timedelta(minutes=30)
live["utc"] = live["utc"].dt.floor("h")
live["kwh_per_kwp"] = live["generation_mw"] / live["capacity_mwp"]
live = live.groupby("utc", as_index=False)["kwh_per_kwp"].mean()
live = live[live["utc"].dt.year.between(2016, 2018)]

pv = pv.merge(live.rename(columns={"kwh_per_kwp": "pvlive"}), on="utc", how="left")
pv["month"] = pv["utc"].dt.strftime("%Y-%m")
monthly = pv.groupby("month")[["south", "pvlive"]].sum()
monthly["factor"] = monthly["pvlive"] / monthly["south"]
pv = pv.merge(monthly[["factor"]], on="month")
for direction in ["south", "east", "west"]:
    pv[direction + "_cal"] = pv[direction] * pv["factor"]

local = pv["utc"].dt.tz_convert("Europe/London")
pv["date"] = local.dt.strftime("%Y-%m-%d")
pv["hour"] = local.dt.hour
pv["utc"] = pv["utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

cols = ["utc", "date", "hour", "month", "factor", "pvlive",
        "south", "east", "west", "south_cal", "east_cal", "west_cal"]
pv[cols].to_csv("solar/data/solar_hourly.csv", index=False)

print("hours:", len(pv), " missing PV_Live hours:", pv["pvlive"].isna().sum())
print("kWh per kWp per year (raw):", (pv[["south", "east", "west"]].sum() / 3).round(0).to_dict())
print("kWh per kWp per year (calibrated):",
      (pv[["south_cal", "east_cal", "west_cal"]].sum() / 3).round(0).to_dict())
print("PV_Live kWh per kWp per year:", round(pv["pvlive"].sum() / 3))
print("daily correlation PVGIS south vs PV_Live:",
      round(pv.groupby("date")[["south", "pvlive"]].sum().corr().iloc[0, 1], 3))
monthly["calendar_month"] = monthly.index.str[5:]
print("mean factor by calendar month:")
print(monthly.groupby("calendar_month")["factor"].mean().round(2).to_string())
