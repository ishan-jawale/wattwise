"""Simulate rooftop solar and a battery against every retained home-day.

    python solar/simulate.py

Load: hourly Wh = p00..p23 x daily_wh from the team's k = 5 home-days (local time).
Solar: solar/data/solar_hourly.parquet (kWh per kWp for each IDEAL area), joined on the
home's area (metadata/home.csv location) and local date and hour.

Scenarios: panel size 2, 3, 4 kWp x direction south, east, west x battery 0, 5, 10 kWh
x PVGIS raw or calibrated to PV_Live = 54 runs.

Each hour: solar first covers the load directly. Surplus charges the battery (90% round
trip, applied on charging) and the rest is exported. A deficit is taken from the battery,
then from the grid. The battery starts every day empty and has no power limit.

Outputs:
  solar/output/days.parquet       one row per home-day per scenario (daily Wh totals)
  solar/output/hourly_mean.csv    mean load, solar and grid import per hour, by routine,
                                  season and scenario
"""
import os

import numpy as np
import pandas as pd

os.makedirs("solar/output", exist_ok=True)

ROUTINES = {0: "Mid-morning", 1: "Late-evening", 2: "Steady / daytime", 3: "Early-evening", 4: "Sharp morning"}
SEASONS = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
           6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn", 11: "autumn"}


def simulate_day(load, pv, battery_kwh):
    """load and pv are (days, 24) arrays in Wh. Returns a dict of (days, 24) arrays."""
    soc = np.zeros(load.shape[0])
    cap = battery_kwh * 1000
    out = {k: np.zeros_like(load) for k in ["direct", "from_battery", "grid", "export"]}
    for h in range(24):
        direct = np.minimum(load[:, h], pv[:, h])
        surplus = pv[:, h] - direct
        deficit = load[:, h] - direct
        charge = np.minimum(surplus, (cap - soc) / 0.9)
        soc = soc + charge * 0.9
        discharge = np.minimum(deficit, soc)
        soc = soc - discharge
        out["direct"][:, h] = direct
        out["from_battery"][:, h] = discharge
        out["grid"][:, h] = deficit - discharge
        out["export"][:, h] = surplus - charge
    return out


if __name__ == "__main__":
    days = pd.read_csv("wattwise/clustering/data/homeday_profiles_clustered.csv")
    homes = pd.read_csv("data/ideal/metadata/home.csv", usecols=["homeid", "location"])
    days = days.merge(homes.rename(columns={"location": "area"}), on="homeid", how="left")
    assert days["area"].notna().all()
    shares = days[[f"p{h:02d}" for h in range(24)]].to_numpy()
    load = shares * days["daily_wh"].to_numpy()[:, None]

    solar = pd.read_parquet("solar/data/solar_hourly.parquet")
    solar = solar[solar["date"].isin(days["date"].unique())]
    # retained days exclude clock-change days, so every date has exactly 24 local hours
    assert (solar.groupby(["area", "date"]).size() == 24).all()
    assert not solar.duplicated(["area", "date", "hour"]).any()

    month = pd.to_datetime(days["date"]).dt.month
    days["season"] = month.map(SEASONS)
    days["routine"] = days["cluster"].map(ROUTINES)
    keys = days[["homeid", "area", "date", "cluster", "routine", "season"]]

    day_rows = []
    hour_rows = []
    for col in ["south", "east", "west", "south_cal", "east_cal", "west_cal"]:
        per_kwp = solar.pivot(index=["area", "date"], columns="hour", values=col)
        rows = pd.MultiIndex.from_frame(days[["area", "date"]])
        per_kwp = per_kwp.loc[rows].to_numpy() * 1000  # Wh per kWp
        assert not np.isnan(per_kwp).any()
        direction = col.replace("_cal", "")
        calibrated = col.endswith("_cal")
        for kwp in [2, 3, 4]:
            pv = per_kwp * kwp
            for battery in [0, 5, 10]:
                r = simulate_day(load, pv, battery)
                d = keys.copy()
                d["direction"] = direction
                d["calibrated"] = calibrated
                d["kwp"] = kwp
                d["battery_kwh"] = battery
                d["load_wh"] = load.sum(axis=1)
                d["pv_wh"] = pv.sum(axis=1)
                for k in ["direct", "from_battery", "grid", "export"]:
                    d[k + "_wh"] = r[k].sum(axis=1)
                d["peak_load_wh"] = load[:, 17:20].sum(axis=1)
                d["peak_grid_wh"] = r["grid"][:, 17:20].sum(axis=1)
                day_rows.append(d)

                hourly = pd.DataFrame({"routine": np.repeat(days["routine"].to_numpy(), 24),
                                       "season": np.repeat(days["season"].to_numpy(), 24),
                                       "hour": np.tile(np.arange(24), len(days)),
                                       "load_wh": load.ravel(), "pv_wh": pv.ravel(),
                                       "grid_wh": r["grid"].ravel()})
                for by in [["routine", "season", "hour"], ["season", "hour"]]:
                    m = hourly.groupby(by, as_index=False)[["load_wh", "pv_wh", "grid_wh"]].mean()
                    if "routine" not in by:
                        m["routine"] = "All"
                    m["direction"] = direction
                    m["calibrated"] = calibrated
                    m["kwp"] = kwp
                    m["battery_kwh"] = battery
                    hour_rows.append(m)
                print(f"{col} {kwp} kWp battery {battery} kWh done")

    out = pd.concat(day_rows, ignore_index=True)
    out.to_parquet("solar/output/days.parquet", index=False)
    pd.concat(hour_rows, ignore_index=True).to_csv("solar/output/hourly_mean.csv", index=False)
    print(len(out), "rows -> solar/output/days.parquet")
