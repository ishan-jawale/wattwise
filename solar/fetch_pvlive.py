"""Download half-hourly PV_Live generation and capacity for SP Distribution."""
import csv
import json
import os
import urllib.request

os.makedirs("solar/data/raw", exist_ok=True)
path = "solar/data/raw/pvlive_region18.csv"

rows = []
for year in [2016, 2017, 2018]:
    for month in range(1, 13):
        start = f"{year}-{month:02d}-01T00:00:00Z"
        end = f"{year + 1}-01-01T00:00:00Z" if month == 12 else f"{year}-{month + 1:02d}-01T00:00:00Z"
        url = ("https://api.solar.sheffield.ac.uk/pvlive/api/v4/pes/18"
               f"?start={start}&end={end}&extra_fields=capacity_mwp")
        with urllib.request.urlopen(url, timeout=120) as r:
            data = json.load(r)["data"]
        # The API repeats the shared endpoint in the next request.
        rows.extend(row for row in data if row[1] != end)
        print(year, month, len(data))

rows.sort(key=lambda row: row[1])
with open(path, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["datetime_gmt", "generation_mw", "capacity_mwp"])
    for d in rows:
        w.writerow([d[1], d[2], d[3]])
print(len(rows), "rows ->", path)
