"""Download plug, room-temperature and mains files for the enhanced homes (the only homes with plugs).

    .venv/bin/python viz2/fetch_appliance_data.py --dry-run   # list homes, files and sizes
    .venv/bin/python viz2/fetch_appliance_data.py             # download into data/ideal/sensordata/
    .venv/bin/python viz2/fetch_appliance_data.py --mains     # 1-second whole-home mains instead (household_sensors.zip)

Run from the project folder. IDEAL ships these files in one 10 GB zip on DataShare
(room_and_appliance_sensors.zip). The server accepts HTTP range requests, so this script
reads the zip's index and fetches only the chosen members, not the whole zip.

All 39 enhanced homes are fetched, so every evening-peak day that has appliance data is included.
With --evening-only, only the enhanced homes with at least MIN_DAYS labelled days whose share of
evening-routine days (full-period k-means, L > 1) is above the all-home median are fetched (15 homes).
"""
import argparse
import io
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

BASE = "https://datashare.ed.ac.uk/server/api/core/bitstreams/"
ROOM_ZIP = BASE + "b6e8483c-e5a8-4867-ba5a-1bcf0b4e96e2/content"       # room_and_appliance_sensors.zip, 10 GB
HOUSEHOLD_ZIP = BASE + "32316855-78ab-4279-8543-2992b12d322f/content"  # household_sensors.zip, 15.9 GB
OUT = Path("data/ideal/sensordata")
TIMEOUT_S = 60
RETRIES = 40  # waits up to 60 s between tries: rides out about 30 min of network loss
MIN_DAYS = 30


class HttpFile(io.RawIOBase):
    """Read-only, seekable view of a remote file through HTTP range requests."""

    def __init__(self, url):
        self.url, self.pos = url, 0
        req = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
        with urllib.request.urlopen(req) as r:
            self.size = int(r.headers["Content-Range"].split("/")[1])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: offset, 1: self.pos + offset, 2: self.size + offset}[whence]
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(b), self.size) - 1
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{end}"})
        for attempt in range(RETRIES):
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                    data = r.read()
                break
            except OSError as e:  # timeouts and dropped connections
                if attempt == RETRIES - 1:
                    raise
                print(f"  retry {attempt + 1} after: {e}", flush=True)
                time.sleep(min(60, 2 ** attempt))
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


def evening_peakers(evening_only):
    homes = pd.read_csv("data/ideal/metadata/home.csv", encoding="utf-8-sig")
    enhanced = set(homes.loc[homes.install_type == "enhanced", "homeid"])
    labels = pd.read_csv("clustering/output/full_labels.csv")
    names = pd.read_csv("clustering/output/full_summary.csv")
    evening = set(names.loc[names.leverage > 1, "cluster"])
    share = labels.assign(eve=labels.cluster.isin(evening)).groupby("homeid").eve.agg(["mean", "size"])
    cut = share["mean"].median()
    pick = share[share.index.isin(enhanced)]
    if evening_only:
        pick = pick[(pick["size"] >= MIN_DAYS) & (pick["mean"] > cut)]
    return pick.sort_values("mean", ascending=False), cut


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--evening-only", action="store_true", help="only enhanced homes with above-median evening-peak days")
    p.add_argument("--mains", action="store_true", help="fetch electric-mains files from household_sensors.zip")
    args = p.parse_args()

    pick, cut = evening_peakers(args.evening_only)
    print(f"{len(pick)} enhanced homes" + (f" above the all-home median ({cut:.0%} evening-peak days)" if args.evening_only else ""))
    print("  " + ", ".join(f"{h} ({m:.0%})" for h, m in pick["mean"].items()))

    url, kinds = (HOUSEHOLD_ZIP, ("electric-mains_electric-combined",)) if args.mains else \
        (ROOM_ZIP, ("electric-appliance", "room_temperature"))
    z = zipfile.ZipFile(io.BufferedReader(HttpFile(url), buffer_size=1 << 20))
    homes = {f"home{h}_" for h in pick.index}
    members = [i for i in z.infolist()
               if Path(i.filename).name.split("_")[0] + "_" in homes and any(k in i.filename for k in kinds)]
    for kind in kinds:
        sel = [i for i in members if kind in i.filename]
        print(f"{kind}: {len(sel)} files, {sum(i.compress_size for i in sel) / 1e6:.0f} MB")
    print(f"total: {len(members)} files, {sum(i.compress_size for i in members) / 1e6:.0f} MB")
    if args.dry_run:
        return

    OUT.mkdir(parents=True, exist_ok=True)
    for n, info in enumerate(members, 1):
        dest = OUT / Path(info.filename).name
        if dest.exists() and dest.stat().st_size == info.file_size:
            continue
        part = dest.with_name(dest.name + ".part")
        with z.open(info) as src, open(part, "wb") as dst:
            while chunk := src.read(1 << 22):
                dst.write(chunk)
        part.rename(dest)  # a file appears under its real name only when complete
        print(f"[{n}/{len(members)}] {dest.name} ({info.file_size / 1e6:.1f} MB)", flush=True)
    print("done")


if __name__ == "__main__":
    main()
