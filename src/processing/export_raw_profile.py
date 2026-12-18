"""One scan of the raw January CSV: missing values per column, plus every raw point of the audited vessels, for notebook 01.

Stop MongoDB and Cassandra first and cap the container (--memory 2560m --memory-swap 2560m): next to them this scan
once starved the whole Docker VM of memory for 20 minutes.

Replaces audit_trajectory.py, which only looked at one raw day and so found no raw points for its vessel.
"""

import argparse
import glob
import json
import os

import duckdb

from src.processing.duckdb_etl import COLUMNS


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile raw AIS and extract the audited vessels")
    parser.add_argument("--csv-glob", default="/work/csv/*.csv")
    parser.add_argument("--audit", default="data/simulation/quality/vessel_audit_31d.json")
    parser.add_argument("--out-dir", default="data/simulation/quality")
    args = parser.parse_args()
    with open(args.audit, encoding="utf-8") as fh:
        vessels = {v["mmsi"]: v["raw_points"] for v in json.load(fh)["vessels"]}

    con = duckdb.connect()
    con.execute("SET memory_limit = '1500MB'")
    con.execute("SET threads = 4")
    scan = f"read_csv({sorted(glob.glob(args.csv_glob))!r}, header=true, delim=',', quote='\"', columns={COLUMNS!r})"
    points = os.path.join(args.out_dir, "vessel_points_raw_31d.parquet")
    con.execute(f"COPY (SELECT mmsi, base_date_time, longitude, latitude, sog FROM {scan} "
                f"WHERE mmsi IN {tuple(vessels)} ORDER BY mmsi, base_date_time) TO '{points}' (FORMAT parquet)")
    found = dict(con.execute(f"SELECT mmsi, count(*) FROM '{points}' GROUP BY 1").fetchall())
    assert found == vessels, f"raw point counts differ from the audit: {found} != {vessels}"

    counts = con.execute(f"SELECT count(*), {', '.join(f'count({c})' for c in COLUMNS)} FROM {scan}").fetchone()
    profile = {"rows": counts[0], "missing": {c: counts[0] - n for c, n in zip(COLUMNS, counts[1:])}}
    with open(os.path.join(args.out_dir, "raw_profile_31d.json"), "w", encoding="utf-8") as fh:
        json.dump(profile, fh, indent=2)
    print(f"Profiled {counts[0]} raw rows; points per vessel {found}")


if __name__ == "__main__":
    main()
