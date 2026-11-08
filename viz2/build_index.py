"""List the homes prepared for Viz 2 in viz2/data/homes.json (the page's home selector).

    .venv/bin/python viz2/build_index.py

Run from the project folder after prep_home.py. Homes are sorted by their share of
evening-peak days (routines with L > 1 in the full-period run), highest first.
"""
import json
from pathlib import Path

import pandas as pd

names = pd.read_csv("clustering/output/full_summary.csv")
evening = set(names.loc[names.leverage > 1, "cluster"])
homes = []
for f in sorted(Path("viz2/data").glob("home*/overview.json")):
    m = json.loads(f.read_text())
    labelled = [d["routine"] for d in m["days"] if d["routine"] is not None]
    homes.append({"home": m["home"], "hometype": m["hometype"], "residents": m["residents"], "location": m["location"],
                  "days": len(m["days"]), "labelled_days": len(labelled),
                  "evening_share": round(sum(r in evening for r in labelled) / len(labelled), 3) if labelled else 0,
                  "plugs": [s for s in m["series"] if s != "other"]})
homes.sort(key=lambda h: -h["evening_share"])
Path("viz2/data/homes.json").write_text(json.dumps(homes, indent=1))
print(f"{len(homes)} homes in viz2/data/homes.json")
