"""Download hourly PVGIS solar output for Edinburgh, 2016 to 2018, for 1 kWp.

    python solar/fetch_pvgis.py

One call per roof direction (south, east, west). Rooftop mounting, 35 degree tilt,
14% system loss. Raw JSON goes to solar/data/raw/, a rerun skips files already there.
"""
import json
import os
import urllib.request

os.makedirs("solar/data/raw", exist_ok=True)

for direction, aspect in [("south", 0), ("east", -90), ("west", 90)]:
    path = f"solar/data/raw/pvgis_{direction}.json"
    if os.path.exists(path):
        print("have", path)
        continue
    url = ("https://re.jrc.ec.europa.eu/api/v5_3/seriescalc?lat=55.95&lon=-3.19"
           "&startyear=2016&endyear=2018&pvcalculation=1&peakpower=1&loss=14"
           f"&angle=35&aspect={aspect}&mountingplace=building&outputformat=json")
    with urllib.request.urlopen(url, timeout=120) as r:
        data = json.load(r)
    with open(path, "w") as f:
        json.dump(data, f)
    hours = data["outputs"]["hourly"]
    kwh = sum(h["P"] for h in hours) / 1000 / 3
    print(f"{direction}: {len(hours)} hours, {kwh:.0f} kWh per kWp per year")
