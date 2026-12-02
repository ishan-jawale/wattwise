"""Summarize the solar scenarios by routine and season.

    python solar/summarize.py

Reads solar/output/days.parquet and solar/output/hourly_mean.csv (from simulate.py).

Measures (energy-weighted, summed over home-days before dividing):
  solar_share_of_use   (direct + from battery) / load
  solar_share_of_peak  1 - grid in 17:00-20:00 / load in 17:00-20:00
  self_use_share       (direct + from battery) / solar produced

Savings: per home, mean daily kWh not bought from the grid x 365 x the home's unit price.
Price is the median IDEAL tariff for the home, kept only between 8p and 30p per kWh.
Homes without one get the median of the kept prices (price_source = "median").

Outputs:
  solar/output/summary.csv          scenario x routine x season
  solar/output/savings_by_home.csv  scenario x home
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

tariff = pd.read_csv("data/ideal/metadata/tariff.csv")
tariff = tariff[(tariff["energytype"] == "electricity")
                & tariff["unit_charge_pence_per_kwh"].between(8, 30)]
price = tariff.groupby("homeid")["unit_charge_pence_per_kwh"].median()
fallback = price.median()

homes = days.groupby(scenario + ["homeid"], as_index=False).agg(
    home_days=("date", "size"), load_wh=("load_wh", "sum"), grid_wh=("grid_wh", "sum"))
homes["saved_wh"] = homes["load_wh"] - homes["grid_wh"]
homes["price_pence"] = homes["homeid"].map(price)
homes["price_source"] = homes["price_pence"].notna().map({True: "tariff", False: "median"})
homes["price_pence"] = homes["price_pence"].fillna(fallback)
homes["kwh_per_year"] = homes["load_wh"] / homes["home_days"] * 365 / 1000
homes["saved_kwh_per_year"] = homes["saved_wh"] / homes["home_days"] * 365 / 1000
homes["saved_pounds_per_year"] = homes["saved_kwh_per_year"] * homes["price_pence"] / 100
homes["bill_share_saved"] = homes["saved_wh"] / homes["load_wh"]
homes.drop(columns=["load_wh", "grid_wh", "saved_wh"]).to_csv(
    "solar/output/savings_by_home.csv", index=False)

# headline: 3 kWp, south, calibrated
pick = lambda d: d[(d["direction"] == "south") & d["calibrated"] & (d["kwp"] == 3)]
s = pick(summary)
print("3 kWp south, calibrated. Share of use / share of 5-8 pm peak covered by solar")
for battery in [0, 5, 10]:
    t = s[(s["battery_kwh"] == battery) & (s["season"].isin(["all", "winter", "summer"]))]
    t = t.pivot(index="routine", columns="season", values=["solar_share_of_use", "solar_share_of_peak"])
    print(f"\nbattery {battery} kWh")
    print((t * 100).round(1).to_string())

h = pick(homes)
print("\nsavings per home per year (median):")
print(h.groupby("battery_kwh")[["saved_pounds_per_year", "bill_share_saved"]].median().round(2).to_string())
print("homes priced from tariff:", (h[h["battery_kwh"] == 0]["price_source"] == "tariff").sum(),
      "of", h["homeid"].nunique(), " fallback price:", round(fallback, 2), "p")
print("correlation of savings with yearly use:",
      round(h[h["battery_kwh"] == 0][["saved_pounds_per_year", "kwh_per_year"]].corr().iloc[0, 1], 2))

hm = pd.read_csv("solar/output/hourly_mean.csv")
hm = pick(hm)
hm = hm[(hm["routine"] == "All") & (hm["season"] == "winter")]
print("\nwinter, all home-days: mean Wh per home at 18:00 and 12:00")
for battery in [0, 5, 10]:
    r = hm[hm["battery_kwh"] == battery].set_index("hour")
    print(f"battery {battery}: load 18h {r.loc[18, 'load_wh']:.0f}, grid 18h {r.loc[18, 'grid_wh']:.0f}"
          f" | load 12h {r.loc[12, 'load_wh']:.0f}, grid 12h {r.loc[12, 'grid_wh']:.0f}")
