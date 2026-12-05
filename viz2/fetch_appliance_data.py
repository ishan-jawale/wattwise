"""Fetch only the selected IDEAL ZIP members using HTTP range requests."""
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
RETRIES = 40  # Allow for extended network outages.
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
            except OSError as e:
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

    if args.mains:
        url, kinds = HOUSEHOLD_ZIP, ("electric-mains_electric-combined",)
    else:
        url, kinds = ROOM_ZIP, ("electric-appliance", "room_temperature")
    z = zipfile.ZipFile(io.BufferedReader(HttpFile(url), buffer_size=1 << 20))
    homes = {f"home{h}" for h in pick.index}
    members = [info for info in z.infolist()
               if Path(info.filename).name.split("_")[0] in homes
               and any(kind in info.filename for kind in kinds)]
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
        part.rename(dest)  # Keep incomplete downloads under the temporary name.
        print(f"[{n}/{len(members)}] {dest.name} ({info.file_size / 1e6:.1f} MB)", flush=True)
    print("done")


if __name__ == "__main__":
    main()
