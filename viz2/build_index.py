"""List prepared homes for the Viz 2 selector in descending order of evening-peak day share."""
import json
from pathlib import Path

import pandas as pd

names = pd.read_csv("clustering/output/full_summary.csv")
evening = set(names.loc[names.leverage > 1, "cluster"])
homes = []
for f in sorted(Path("viz2/data").glob("home*/overview.json")):
    overview = json.loads(f.read_text())
    labelled = [d["routine"] for d in overview["days"] if d["routine"] is not None]
    homes.append({"home": overview["home"], "hometype": overview["hometype"], "residents": overview["residents"], "location": overview["location"],
                  "days": len(overview["days"]), "labelled_days": len(labelled),
                  "evening_share": round(sum(r in evening for r in labelled) / len(labelled), 3) if labelled else 0,
                  "plugs": [s for s in overview["series"] if s != "other"]})
homes.sort(key=lambda h: -h["evening_share"])
Path("viz2/data/homes.json").write_text(json.dumps(homes, indent=1))
print(f"{len(homes)} homes in viz2/data/homes.json")
