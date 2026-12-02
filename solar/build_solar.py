"""Build one hourly solar table per IDEAL area on wattwise local time.

    python solar/build_solar.py

PVGIS stamps "20160101:0011" mean the average over UTC hour 00:00 to 01:00.
PV_Live stamps mark the end of each half hour, so 00:30 and 01:00 make UTC hour 00.
Both are converted to Europe/London local date and hour, the same clock as
homeday_profiles (p00 to p23).

Calibration: for each month, PV_Live kWh per kWp (region 18, which covers all 5 areas)
divided by PVGIS Edinburgh south kWh per kWp. The same factor is applied to every area
and direction, so the differences between areas stay as PVGIS gives them.

Outputs:
  solar/data/solar_hourly.parquet   one row per area and UTC hour, kWh per kWp for each
                                    direction, raw and calibrated
  solar/output/area_yield.csv       kWh per kWp per year for each area and direction
"""
import json

import pandas as pd

AREAS = ["Edinburgh", "WestLothian", "Midlothian", "EastLothian", "Fife"]

parts = []
for area in AREAS:
    pv = None
    for direction in ["south", "east", "west"]:
        with open(f"solar/data/raw/pvgis_{area}_{direction}.json") as f:
            hours = json.load(f)["outputs"]["hourly"]
        d = pd.DataFrame(hours)[["time", "P"]]
        d["utc"] = pd.to_datetime(d["time"].str[:11], format="%Y%m%d:%H", utc=True)
        d[direction] = d["P"] / 1000  # W for 1 kWp over one hour -> kWh per kWp
        d = d[["utc", direction]]
        pv = d if pv is None else pv.merge(d, on="utc")
    pv.insert(0, "area", area)
    parts.append(pv)
pv = pd.concat(parts, ignore_index=True)

live = pd.read_csv("solar/data/raw/pvlive_region18.csv")
live["utc"] = pd.to_datetime(live["datetime_gmt"], utc=True) - pd.Timedelta(minutes=30)
live["utc"] = live["utc"].dt.floor("h")
live["kwh_per_kwp"] = live["generation_mw"] / live["capacity_mwp"]
live = live.groupby("utc", as_index=False)["kwh_per_kwp"].mean()
live = live[live["utc"].dt.year.between(2016, 2018)]

edinburgh = pv[pv["area"] == "Edinburgh"][["utc", "south"]].merge(live, on="utc", how="left")
edinburgh["month"] = edinburgh["utc"].dt.strftime("%Y-%m")
monthly = edinburgh.groupby("month")[["south", "kwh_per_kwp"]].sum()
monthly["factor"] = monthly["kwh_per_kwp"] / monthly["south"]

pv["month"] = pv["utc"].dt.strftime("%Y-%m")
pv = pv.merge(monthly[["factor"]], on="month")
for direction in ["south", "east", "west"]:
    pv[direction + "_cal"] = pv[direction] * pv["factor"]

local = pv["utc"].dt.tz_convert("Europe/London")
pv["date"] = local.dt.strftime("%Y-%m-%d")
pv["hour"] = local.dt.hour

cols = ["area", "utc", "date", "hour", "month", "factor",
        "south", "east", "west", "south_cal", "east_cal", "west_cal"]
pv[cols].to_parquet("solar/data/solar_hourly.parquet", index=False)

yearly = pv.groupby("area")[["south", "east", "west", "south_cal", "east_cal", "west_cal"]].sum() / 3
yearly.round(1).to_csv("solar/output/area_yield.csv")

print("rows:", len(pv), " missing PV_Live hours:", edinburgh["kwh_per_kwp"].isna().sum())
print("kWh per kWp per year:")
print(yearly.round(0).to_string())
print("PV_Live kWh per kWp per year:", round(edinburgh["kwh_per_kwp"].sum() / 3))
daily = edinburgh.assign(date=edinburgh["utc"].dt.date).groupby("date")[["south", "kwh_per_kwp"]].sum()
print("daily correlation PVGIS Edinburgh south vs PV_Live:", round(daily.corr().iloc[0, 1], 3))
