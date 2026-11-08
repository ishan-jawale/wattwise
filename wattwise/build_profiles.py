"""
WattWise - Step 1: hourly mains load + normalised 24-hour home-day profiles.

Reads ONLY the 1-second combined mains files
    sensordata/home<id>_<room>_sensor<id>_electric-mains_electric-combined.csv.gz
(the duplicate "sensordata 2" folder and all non-mains files are ignored).

Per home:
  1. read the 1 s readings (Polars - ~4x faster than DuckDB on these gzip CSVs)
  2. drop null / negative values, keep one value per second (mean of duplicates;
     fixes the 17-Apr-2018 server error that wrote extra points)
  3. aggregate to UTC hours, place them on a complete hourly calendar,
     convert to Europe/London local time, group by local date + hour
  4. coverage = seconds with a reading / seconds expected in that local hour
     (3600 normally, 7200 for the repeated hour when clocks go back)
  5. energy_wh = mean power of present readings x expected hours
  6. one row per home-day: daily total + 24 shares p00..p23 (sum to 1)

Outputs (in --outdir):
  hourly_load.parquet       homeid, date, hour, energy_wh, n_readings, coverage, known_issue
                            (only hours that have at least one reading)
  homeday_profiles.parquet  homeid, date, weekday, is_weekend, is_dst_change, has_known_issue,
                            daily_wh, hours_present, hours_expected, min_hour_coverage,
                            mean_coverage, complete, p00..p23
                            (p00..p23 are null unless every existing hour has data)
No coverage threshold is applied - that is a multiverse choice made later.
Home attributes are NOT copied in; join metadata/home.csv on homeid.

Usage:
  python build_profiles.py --home 100            # test one home (also writes CSV)
  python build_profiles.py                       # all homes, resumable
  python build_profiles.py --workers 3 --csv     # all homes + CSV copies
"""
import argparse
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

LOCAL_TZ = "Europe/London"
# Known issue (IDEALdata.md): 17 Apr 2018 08:50-09:50 UTC is unreliable -> flag UTC hours 08 and 09
KNOWN_ISSUE_UTC_HOURS = ["2018-04-17 08:00:00", "2018-04-17 09:00:00"]
MAINS_PATTERN = "home*_electric-mains_electric-combined.csv.gz"
HOUR_COLS = [f"p{h:02d}" for h in range(24)]


def find_mains_files(sensordir: Path) -> dict:
    files = {}
    for f in sorted(sensordir.glob(MAINS_PATTERN)):
        homeid = int(re.match(r"home(\d+)_", f.name).group(1))
        if homeid in files:
            raise RuntimeError(f"More than one mains file for home {homeid}")
        files[homeid] = f
    return files


def process_home(homeid: int, path: Path, partdir: Path):
    """Process one home; writes two parquet part files and returns (homeid, n_days, seconds)."""
    import polars as pl

    t0 = time.time()

    # 1-2. read, clean, one value per second
    raw = pl.read_csv(
        path,
        has_header=False,
        new_columns=["ts", "value"],
        schema_overrides={"value": pl.Float64},
        try_parse_dates=True,
    )
    secs = (
        raw.lazy()
        .filter(pl.col("value").is_not_null() & (pl.col("value") >= 0) & pl.col("ts").is_not_null())
        .with_columns(pl.col("ts").dt.truncate("1s"))
        .group_by("ts")
        .agg(pl.col("value").mean())
    )

    # 3. UTC hourly sums and counts
    utc_hours = (
        secs.group_by(pl.col("ts").dt.truncate("1h").alias("hour_utc"))
        .agg(sum_w=pl.col("value").sum(), n=pl.len())
        .collect()
    )
    del raw
    if utc_hours.height == 0:
        return homeid, 0, 0.0

    # complete hourly calendar covering WHOLE local days (first local midnight -> last local midnight + 1 day)
    # so expected seconds are known for missing hours and partial install/end days are not "complete"
    span = utc_hours.select(
        pl.col("hour_utc").min().alias("lo"), pl.col("hour_utc").max().alias("hi")
    ).with_columns(
        pl.all().dt.replace_time_zone("UTC").dt.convert_time_zone(LOCAL_TZ).dt.truncate("1d")
    ).with_columns(pl.col("hi").dt.offset_by("1d")).with_columns(
        pl.all().dt.convert_time_zone("UTC").dt.replace_time_zone(None)
    )
    cal = pl.DataFrame(
        {"hour_utc": pl.datetime_range(span["lo"][0], span["hi"][0], interval="1h", closed="left", eager=True)}
    ).with_columns(pl.col("hour_utc").cast(utc_hours["hour_utc"].dtype))
    issue = pl.Series(KNOWN_ISSUE_UTC_HOURS).str.to_datetime()
    hourly = (
        cal.join(utc_hours, on="hour_utc", how="left")
        .with_columns(
            pl.col("sum_w").fill_null(0.0),
            pl.col("n").fill_null(0),
            pl.col("hour_utc").is_in(issue.implode()).alias("known_issue"),
            pl.col("hour_utc").dt.replace_time_zone("UTC").dt.convert_time_zone(LOCAL_TZ).alias("local"),
        )
        .with_columns(pl.col("local").dt.date().alias("date"), pl.col("local").dt.hour().cast(pl.Int8).alias("hour"))
        # 4-5. local hour aggregation (handles 23/25-hour clock-change days)
        .group_by("date", "hour")
        .agg(
            sum_w=pl.col("sum_w").sum(),
            n_readings=pl.col("n").sum(),
            expected_s=(pl.len() * 3600),
            known_issue=pl.col("known_issue").any(),
        )
        .with_columns(
            energy_wh=pl.when(pl.col("n_readings") > 0)
            .then(pl.col("sum_w") / pl.col("n_readings") * pl.col("expected_s") / 3600)
            .otherwise(None),
            coverage=pl.col("n_readings") / pl.col("expected_s"),
        )
        .sort("date", "hour")
    )

    # 6. home-day profiles
    days = (
        hourly.group_by("date")
        .agg(
            daily_wh=pl.col("energy_wh").sum(),
            hours_present=(pl.col("n_readings") > 0).sum().cast(pl.Int8),
            hours_expected=pl.len().cast(pl.Int8),
            day_seconds=pl.col("expected_s").sum(),
            min_hour_coverage=pl.col("coverage").min(),
            mean_coverage=pl.col("n_readings").sum() / pl.col("expected_s").sum(),
            has_known_issue=pl.col("known_issue").any(),
        )
        .filter(pl.col("hours_present") > 0)
    )
    wide = hourly.with_columns(pl.format("p{}", pl.col("hour").cast(pl.Utf8).str.zfill(2)).alias("col")).pivot(
        on="col", index="date", values="energy_wh"
    )
    for c in HOUR_COLS:  # spring-forward hour does not exist -> column may be missing
        if c not in wide.columns:
            wide = wide.with_columns(pl.lit(None, dtype=pl.Float64).alias(c))

    profiles = (
        days.join(wide.select(["date"] + HOUR_COLS), on="date", how="left")
        .with_columns(
            complete=(pl.col("hours_present") == pl.col("hours_expected")),
            is_dst_change=(pl.col("day_seconds") != 86400),
        )
        .with_columns(
            # complete day: only non-existent hours are null -> 0 energy; then divide by daily total
            [
                pl.when(pl.col("complete") & (pl.col("daily_wh") > 0))
                .then(pl.col(c).fill_null(0.0) / pl.col("daily_wh"))
                .otherwise(None)
                .cast(pl.Float32)
                .alias(c)
                for c in HOUR_COLS
            ]
        )
        .with_columns(
            pl.lit(homeid, dtype=pl.Int16).alias("homeid"),
            pl.col("date").dt.weekday().cast(pl.Int8).alias("weekday"),  # 1=Mon ... 7=Sun
        )
        .with_columns((pl.col("weekday") >= 6).alias("is_weekend"))
        .select(
            "homeid", "date", "weekday", "is_weekend", "is_dst_change", "has_known_issue",
            "daily_wh", "hours_present", "hours_expected", "min_hour_coverage", "mean_coverage",
            "complete", *HOUR_COLS,
        )
        .with_columns(pl.col(["daily_wh", "min_hour_coverage", "mean_coverage"]).cast(pl.Float32))
        .sort("date")
    )

    hourly_out = (
        hourly.filter(pl.col("n_readings") > 0)
        .with_columns(pl.lit(homeid, dtype=pl.Int16).alias("homeid"))
        .select(
            "homeid", "date", "hour",
            pl.col("energy_wh").cast(pl.Float32),
            pl.col("n_readings").cast(pl.Int32),
            pl.col("coverage").cast(pl.Float32),
            "known_issue",
        )
    )

    # write atomically so an interrupted run never leaves a half-written part
    for name, df in (("hourly", hourly_out), ("profiles", profiles)):
        tmp = partdir / name / f"home{homeid}.parquet.tmp"
        df.write_parquet(tmp)
        tmp.rename(partdir / name / f"home{homeid}.parquet")

    return homeid, profiles.height, time.time() - t0


def combine(partdir: Path, outdir: Path, suffix: str, homeids, write_csv: bool):
    import polars as pl

    for name, outname in (("hourly", "hourly_load"), ("profiles", "homeday_profiles")):
        parts = [partdir / name / f"home{h}.parquet" for h in sorted(homeids)]
        parts = [p for p in parts if p.exists()]
        df = pl.concat([pl.read_parquet(p) for p in parts]).sort("homeid", "date", *(["hour"] if name == "hourly" else []))
        out = outdir / f"{outname}{suffix}.parquet"
        df.write_parquet(out, compression="zstd")
        msg = f"  wrote {out}  ({df.height:,} rows)"
        if write_csv:
            df.write_csv(out.with_suffix(".csv"))
            msg += " + .csv"
        print(msg)


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sensordir", type=Path, default=here.parent / "sensordata")
    ap.add_argument("--outdir", type=Path, default=here / "output")
    ap.add_argument("--home", type=int, help="process only this homeid (testing); always also writes CSV")
    ap.add_argument("--workers", type=int, default=3, help="parallel homes (each ~3.5 GB RAM peak; 3 is safe on 16 GB)")
    ap.add_argument("--threads", type=int, default=3, help="Polars threads per worker")
    ap.add_argument("--csv", action="store_true", help="also write CSV copies of the combined outputs")
    ap.add_argument("--force", action="store_true", help="re-process homes that already have parts")
    args = ap.parse_args()

    files = find_mains_files(args.sensordir)
    print(f"Found {len(files)} mains files in {args.sensordir}")
    if args.home is not None:
        if args.home not in files:
            sys.exit(f"No mains file for home {args.home}")
        files = {args.home: files[args.home]}

    partdir = args.outdir / "parts"
    for sub in ("hourly", "profiles"):
        (partdir / sub).mkdir(parents=True, exist_ok=True)

    todo = {
        h: f for h, f in files.items()
        if args.force or not (partdir / "profiles" / f"home{h}.parquet").exists()
        or not (partdir / "hourly" / f"home{h}.parquet").exists()
    }
    print(f"{len(files) - len(todo)} already done, {len(todo)} to process")

    os.environ["POLARS_MAX_THREADS"] = str(args.threads)  # inherited by worker processes
    t0 = time.time()
    failed = []
    if todo:
        workers = 1 if len(todo) == 1 else args.workers
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(process_home, h, f, partdir): h for h, f in todo.items()}
            for i, fut in enumerate(as_completed(futs), 1):
                h = futs[fut]
                try:
                    _, ndays, secs = fut.result()
                    print(f"[{i}/{len(todo)}] home {h}: {ndays} days in {secs:.1f}s  (elapsed {time.time() - t0:.0f}s)")
                except Exception as e:  # keep going, report at the end
                    failed.append(h)
                    print(f"[{i}/{len(todo)}] home {h}: FAILED - {e!r}")

    print("Combining parts ...")
    suffix = f"_home{args.home}" if args.home is not None else ""
    combine(partdir, args.outdir, suffix, files.keys(), write_csv=args.csv or args.home is not None)
    if failed:
        print(f"Failed homes (re-run to retry): {sorted(failed)}")
    print(f"Done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
