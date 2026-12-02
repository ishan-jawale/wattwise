"""Download hourly PVGIS solar output for the 5 IDEAL areas, 2016 to 2018, for 1 kWp.

    python solar/fetch_pvgis.py

IDEAL only gives each home's area (home.location). Each area is placed at the town IDEAL
uses as its weather centre (metadata/location.csv). One call per area and roof direction
(south, east, west). Rooftop mounting, 35 degree tilt, 14% system loss.
Raw JSON goes to solar/data/raw/, a rerun skips files already there.
"""
import json
import os
import time
import urllib.request

AREAS = {
    "Edinburgh": (55.95, -3.19),      # Edinburgh
    "WestLothian": (55.90, -3.52),    # Livingston
    "Midlothian": (55.83, -3.22),     # Penicuik
    "EastLothian": (56.06, -2.72),    # North Berwick
    "Fife": (56.11, -3.16),           # Kirkcaldy
}

os.makedirs("solar/data/raw", exist_ok=True)

for area, (lat, lon) in AREAS.items():
    for direction, aspect in [("south", 0), ("east", -90), ("west", 90)]:
        path = f"solar/data/raw/pvgis_{area}_{direction}.json"
        if os.path.exists(path):
            print("have", path)
            continue
        url = (f"https://re.jrc.ec.europa.eu/api/v5_3/seriescalc?lat={lat}&lon={lon}"
               "&startyear=2016&endyear=2018&pvcalculation=1&peakpower=1&loss=14"
               f"&angle=35&aspect={aspect}&mountingplace=building&outputformat=json")
        with urllib.request.urlopen(url, timeout=120) as r:
            data = json.load(r)
        with open(path, "w") as f:
            json.dump(data, f)
        hours = data["outputs"]["hourly"]
        kwh = sum(h["P"] for h in hours) / 1000 / 3
        print(f"{area} {direction}: {len(hours)} hours, {kwh:.0f} kWh per kWp per year")
        time.sleep(1)  # PVGIS allows about 30 calls a second, stay well below
