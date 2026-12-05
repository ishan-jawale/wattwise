"""Build the static site in site/. The 92 MB budget leaves room under Vercel's 100 MB limit."""
import json
import shutil
from pathlib import Path

import pandas as pd

SITE = Path("site")
PAGE = Path("wattwise/clustering/visualizations/index.html")
CLUSTER_DATA = Path("wattwise/clustering/data")
APPLIANCES = Path("viz2/data")
BUDGET_MB = 92
MIN_LABELLED_DAYS = 100

HOURS = [f"p{h:02d}" for h in range(24)]


def size_mb(path):
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6


def main():
    # Hidden files hold the local Vercel configuration.
    for old in SITE.glob("*"):
        if old.name.startswith("."):
            continue
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink()
    (SITE / "data").mkdir(parents=True)
    (SITE / "appliances").mkdir()

    page = PAGE.read_text()
    for old, new in [('"../data/homeday_profiles_clustered.csv"', '"data/homeday_profiles_clustered.csv"'),
                     ('"../data/cluster_peak_summary.csv"', '"data/cluster_peak_summary.csv"'),
                     ('"../../../viz2/data/"', '"appliances/"'),
                     ('"../../../solar/output/summary.csv"', '"data/solar_summary.csv"'),
                     ('"../../../solar/output/home_year.csv"', '"data/solar_home_year.csv"'),
                     ('"../../../solar/output/home_month.csv"', '"data/solar_home_month.csv"'),
                     ('"../../../solar/output/area_summary.csv"', '"data/solar_area_summary.csv"'),
                     ('"../../../multiverse/output/runs.csv"', '"data/multi_runs.csv"'),
                     ('"../../../multiverse/output/routines.csv"', '"data/multi_routines.csv"'),
                     ('"../../../multiverse/output/calendar_days.csv"', '"data/calendar_days.csv"'),
                     ('"../../../multiverse/output/calendar_labels.txt"', '"data/calendar_labels.txt"')]:
        assert old in page, old
        page = page.replace(old, new)
    (SITE / "index.html").write_text(page)

    profiles = pd.read_csv(CLUSTER_DATA / "homeday_profiles_clustered.csv")
    slim = profiles[["homeid", "date", "daily_wh", *HOURS, "cluster"]].copy()
    slim["daily_wh"] = slim.daily_wh.round(1)
    slim[HOURS] = slim[HOURS].round(5)
    slim.to_csv(SITE / "data" / "homeday_profiles_clustered.csv", index=False)
    shutil.copy(CLUSTER_DATA / "cluster_peak_summary.csv", SITE / "data")
    shutil.copy("multiverse/output/runs.csv", SITE / "data" / "multi_runs.csv")
    shutil.copy("multiverse/output/routines.csv", SITE / "data" / "multi_routines.csv")
    shutil.copy("multiverse/output/calendar_days.csv", SITE / "data")
    shutil.copy("multiverse/output/calendar_labels.txt", SITE / "data")
    for name in ["summary", "home_year", "home_month", "area_summary"]:
        solar = pd.read_csv(f"solar/output/{name}.csv")
        if "calibrated" in solar:
            solar = solar[solar.calibrated]
        solar = solar[solar.battery_kwh.isin([0, 5]) & (solar.kwp == 3) & (solar.direction == "south")]
        if name == "summary":
            solar = solar[["direction", "calibrated", "kwp", "battery_kwh", "routine", "season",
                           "solar_share_of_use", "solar_share_of_peak"]].round(4)
        if name == "home_month":
            solar = solar.drop(columns="export_kwh_per_day").round(2)
        if name == "home_year":
            solar = solar.drop(columns=["load_kwh_days", "load_kwh_year"]).round(2)
        solar.to_csv(SITE / "data" / f"solar_{name}.csv", index=False)

    summary = pd.read_csv(CLUSTER_DATA / "cluster_peak_summary.csv")
    evening = set(summary.loc[summary.leverage > 1, "cluster"])
    share = (profiles.assign(eve=profiles.cluster.isin(evening))
             .groupby("homeid").eve.agg(["mean", "size"]))
    homes = json.loads((APPLIANCES / "homes.json").read_text())
    ranked = sorted((h for h in homes if share["size"].get(h["home"], 0) >= MIN_LABELLED_DAYS),
                    key=lambda h: -share["mean"][h["home"]])

    kept = []
    for h in ranked:
        src = APPLIANCES / f"home{h['home']}"
        if size_mb(SITE) + size_mb(src) > BUDGET_MB:
            continue
        shutil.copytree(src, SITE / "appliances" / src.name)
        kept.append(h)
    (SITE / "appliances" / "homes.json").write_text(json.dumps(kept, indent=1))

    print(f"site/: {size_mb(SITE):.1f} MB, {sum(1 for f in SITE.rglob('*') if f.is_file())} files")
    print("homes: " + ", ".join(f"{h['home']} ({share['mean'][h['home']]:.0%})" for h in kept))


if __name__ == "__main__":
    main()
