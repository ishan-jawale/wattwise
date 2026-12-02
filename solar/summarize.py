"""Summarize the solar scenarios by routine, by home and by area.

    python solar/summarize.py

Reads solar/output/days.parquet (from simulate.py).

Routine measures (energy-weighted, summed over home-days before dividing):
  solar_share_of_use   (direct + from battery) / load
  solar_share_of_peak  1 - grid in 17:00-20:00 / load in 17:00-20:00
  self_use_share       (direct + from battery) / solar produced

Home measures (calibrated solar only). "Saved" means kWh the home did not buy from the
grid: solar used directly plus battery output. Set-up cost is not counted.
  Bill money   = saved kWh x the home's unit price.
  Export money = exported kWh x 5p, about the Feed-in Tariff export rate in 2016-18.
  Total money  = bill money + export money.
  Per year: for each season, the home's mean daily value x the days in that season,
  summed over the 4 seasons. Only for homes with retained days in all 4 seasons
  (full_year = True). Every home also gets totals over its retained days.
  Price: the median IDEAL tariff for the home, kept only between 8p and 30p per kWh.
  Homes without one get the median of the kept prices (price_source = "median").

Outputs:
  solar/output/summary.csv       scenario x routine x season
  solar/output/home_year.csv     scenario x home: per-year and over-the-days totals
  solar/output/home_month.csv    scenario x home x calendar month: mean kWh per day
  solar/output/area_summary.csv  scenario x area
"""
import pandas as pd

days = pd.read_parquet("solar/output/days.parquet")
scenario = ["direction", "calibrated", "kwp", "battery_kwh"]
sums = ["load_wh", "pv_wh", "direct_wh", "from_battery_wh", "grid_wh", "export_wh",
        "peak_load_wh", "peak_grid_wh"]


def measures(g):
    g["solar_share_of_use"] = (g["direct_wh"] + g["from_battery_wh"]) / g["load_wh"]
    g["solar_share_of_peak"] = 1 - g["peak_grid_wh"] / g["peak_load_wh"]
    g["self_use_share"] = (g["direct_wh"] + g["from_battery_wh"]) / g["pv_wh"]
    return g


# ---------- by routine and season ----------
parts = []
for by in [["routine", "season"], ["routine"], ["season"], []]:
    g = days.groupby(scenario + by, as_index=False)[sums].sum()
    n = days.groupby(scenario + by, as_index=False).size()
    g = g.merge(n, on=scenario + by).rename(columns={"size": "home_days"})
    if "routine" not in by:
        g["routine"] = "All"
    if "season" not in by:
        g["season"] = "all"
    parts.append(measures(g))
summary = pd.concat(parts, ignore_index=True)
summary.to_csv("solar/output/summary.csv", index=False)

# ---------- by home ----------
cal = days[days["calibrated"]].copy()
cal["saved_wh"] = cal["direct_wh"] + cal["from_battery_wh"]
values = ["load_wh", "pv_wh", "saved_wh", "export_wh"]
scenario = ["direction", "kwp", "battery_kwh"]

tariff = pd.read_csv("data/ideal/metadata/tariff.csv")
tariff = tariff[(tariff["energytype"] == "electricity")
                & tariff["unit_charge_pence_per_kwh"].between(8, 30)]
price = tariff.groupby("homeid")["unit_charge_pence_per_kwh"].median()
fallback = price.median()
info = pd.read_csv("data/ideal/metadata/home.csv", usecols=["homeid", "hometype", "residents"])

season_days = {"winter": 90.25, "spring": 92, "summer": 92, "autumn": 91}
by_season = cal.groupby(scenario + ["homeid", "season"], as_index=False).agg(
    days=("date", "size"), **{v: (v, "sum") for v in values})
for v in values:
    by_season[v + "_year"] = by_season[v] / by_season["days"] * by_season["season"].map(season_days)
homes = by_season.groupby(scenario + ["homeid"], as_index=False).agg(
    home_days=("days", "sum"), seasons=("season", "size"),
    **{v: (v, "sum") for v in values}, **{v + "_year": (v + "_year", "sum") for v in values})
homes["full_year"] = homes["seasons"] == 4

homes = homes.merge(cal[["homeid", "area"]].drop_duplicates(), on="homeid").merge(info, on="homeid")
homes["price_pence"] = homes["homeid"].map(price)
homes["price_source"] = homes["price_pence"].notna().map({True: "tariff", False: "median"})
homes["price_pence"] = homes["price_pence"].fillna(fallback)

out = homes[scenario + ["homeid", "area", "hometype", "residents", "home_days", "seasons", "full_year",
                        "price_pence", "price_source"]].copy()
for v in values:
    name = v.replace("_wh", "")
    out[name + "_kwh_days"] = homes[v] / 1000
    out[name + "_kwh_year"] = (homes[v + "_year"] / 1000).where(homes["full_year"])
out["saved_pounds_days"] = out["saved_kwh_days"] * out["price_pence"] / 100
out["saved_pounds_year"] = out["saved_kwh_year"] * out["price_pence"] / 100
out["export_pounds_days"] = out["export_kwh_days"] * 5 / 100
out["export_pounds_year"] = out["export_kwh_year"] * 5 / 100
out["total_pounds_days"] = out["saved_pounds_days"] + out["export_pounds_days"]
out["total_pounds_year"] = out["saved_pounds_year"] + out["export_pounds_year"]
out["bill_share_saved"] = homes["saved_wh"] / homes["load_wh"]
out.round(4).to_csv("solar/output/home_year.csv", index=False)

cal["month"] = pd.to_datetime(cal["date"]).dt.month
month = cal.groupby(scenario + ["homeid", "month"], as_index=False).agg(
    days=("date", "size"), **{v: (v, "sum") for v in values})
for v in values:
    month[v.replace("_wh", "_kwh_per_day")] = month[v] / month["days"] / 1000
month = month.drop(columns=values)
month.round(3).to_csv("solar/output/home_month.csv", index=False)

# ---------- by area ----------
yields = pd.read_csv("solar/output/area_yield.csv", index_col="area")
full = out[out["full_year"]]
area = out.groupby(scenario + ["area"], as_index=False).agg(
    homes=("homeid", "size"), flats=("hometype", lambda s: (s == "flat").sum()),
    home_days=("home_days", "sum"))
area = area.merge(full.groupby(scenario + ["area"], as_index=False).agg(
    full_year_homes=("homeid", "size"),
    median_pv_kwh_year=("pv_kwh_year", "median"),
    median_saved_kwh_year=("saved_kwh_year", "median"),
    median_saved_pounds_year=("saved_pounds_year", "median"),
    total_pv_kwh_year=("pv_kwh_year", "sum"),
    total_saved_kwh_year=("saved_kwh_year", "sum"),
    total_saved_pounds_year=("saved_pounds_year", "sum")), on=scenario + ["area"], how="left")
area["kwh_per_kwp_year"] = [yields.loc[a, d + "_cal"] for a, d in zip(area["area"], area["direction"])]

# typical home per year: pool all home-days in the area by season, so areas without
# full-year homes (Fife) still get a value. Mean per home-day x days in the season.
cal["pounds"] = cal["saved_wh"] / 1000 * cal["homeid"].map(price).fillna(fallback) / 100
pooled = cal.groupby(scenario + ["area", "season"], as_index=False).agg(
    days=("date", "size"), pv_wh=("pv_wh", "sum"), saved_wh=("saved_wh", "sum"),
    load_wh=("load_wh", "sum"), export_wh=("export_wh", "sum"), pounds=("pounds", "sum"))
for v in ["pv_wh", "saved_wh", "load_wh", "export_wh", "pounds"]:
    pooled[v] = pooled[v] / pooled["days"] * pooled["season"].map(season_days)
pooled = pooled.groupby(scenario + ["area"], as_index=False).agg(
    seasons=("season", "size"), typical_pv_kwh_year=("pv_wh", "sum"),
    typical_saved_kwh_year=("saved_wh", "sum"), typical_load_kwh_year=("load_wh", "sum"),
    typical_export_kwh_year=("export_wh", "sum"), typical_saved_pounds_year=("pounds", "sum"))
# Fife's homes joined in Dec 2017, so Fife has no autumn days and no per-year value
for v in ["typical_pv_kwh_year", "typical_saved_kwh_year", "typical_load_kwh_year", "typical_export_kwh_year",
          "typical_saved_pounds_year"]:
    pooled[v] = pooled[v].where(pooled["seasons"] == 4)
for v in ["typical_pv_kwh_year", "typical_saved_kwh_year", "typical_load_kwh_year", "typical_export_kwh_year"]:
    pooled[v] = pooled[v] / 1000
pooled["typical_export_pounds_year"] = pooled["typical_export_kwh_year"] * 5 / 100
pooled["typical_total_pounds_year"] = pooled["typical_saved_pounds_year"] + pooled["typical_export_pounds_year"]
area = area.merge(pooled.drop(columns="seasons"), on=scenario + ["area"])
area["all_homes_saved_pounds_year"] = area["typical_saved_pounds_year"] * area["homes"]
area["all_homes_total_pounds_year"] = area["typical_total_pounds_year"] * area["homes"]
area.round(2).to_csv("solar/output/area_summary.csv", index=False)

# ---------- headline: 3 kWp, south ----------
pick = lambda d: d[(d["direction"] == "south") & (d["kwp"] == 3)]
s = summary[(summary["direction"] == "south") & summary["calibrated"] & (summary["kwp"] == 3)]
print("3 kWp south, calibrated. Share of use / share of 5-8 pm peak covered by solar")
for battery in [0, 5]:
    t = s[(s["battery_kwh"] == battery) & (s["season"].isin(["all", "winter", "summer"]))]
    t = t.pivot(index="routine", columns="season", values=["solar_share_of_use", "solar_share_of_peak"])
    print(f"\nbattery {battery} kWh")
    print((t * 100).round(1).to_string())

h = pick(out)
print("\nhomes with all 4 seasons:", h[h["battery_kwh"] == 0]["full_year"].sum(), "of", h["homeid"].nunique())
print("per home per year (median, full-year homes):")
print(h[h["full_year"]].groupby("battery_kwh")[["pv_kwh_year", "saved_kwh_year", "saved_pounds_year",
                                                 "export_pounds_year", "total_pounds_year",
                                                 "bill_share_saved"]].median().round(2).to_string())
print("homes priced from tariff:", (h[h["battery_kwh"] == 0]["price_source"] == "tariff").sum(),
      " fallback price:", round(fallback, 2), "p")
print("\nby area, no battery:")
a = pick(area)
print(a[a["battery_kwh"] == 0][["area", "homes", "flats", "full_year_homes", "kwh_per_kwp_year",
                                "median_saved_pounds_year", "typical_saved_kwh_year",
                                "typical_saved_pounds_year", "typical_total_pounds_year",
                                "all_homes_total_pounds_year"]].round(1).to_string(index=False))
