"""Find periods longer than the trajectory gap with no cargo-ship point from any vessel, and count the trajectory splits they cause.

Run in the app image from the project root: python -m src.processing.feed_gaps
"""

import json

import duckdb

PARQUET = "data/interim/parquet_31d/ais_clean/*/*.parquet"
OUT = "data/simulation/quality/feed_gaps_31d.json"


def feed_gaps(con: duckdb.DuckDBPyConnection, gap_min: float, stop_sog: float) -> dict:
    """Expects a table or view `clean` with mmsi, event_ts and sog."""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE gaps AS SELECT * FROM
        (SELECT event_ts AS a, lead(event_ts) OVER (ORDER BY event_ts) AS b FROM clean) WHERE epoch(b) - epoch(a) > {gap_min * 60}""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE splits AS SELECT *, s0 <= {stop_sog} AND s1 <= {stop_sog} AS still FROM
        (SELECT lag(event_ts) OVER w AS pv, event_ts AS ts, lag(sog) OVER w AS s0, sog AS s1 FROM clean WINDOW w AS (PARTITION BY mmsi ORDER BY event_ts))
        WHERE epoch(ts) - epoch(pv) > {gap_min * 60}""")
    inside = "EXISTS (SELECT 1 FROM gaps WHERE pv <= a AND ts >= b)"
    total, by_feed, still = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE {inside}), count(*) FILTER (WHERE still AND {inside}) FROM splits").fetchone()
    rows = con.execute("SELECT a, b, (SELECT count(*) FROM splits WHERE pv <= a AND ts >= b) FROM gaps ORDER BY a").fetchall()
    return {"gaps": [{"start": str(a), "end": str(b), "minutes": round((b - a).total_seconds() / 60, 1), "splits": n} for a, b, n in rows],
            "splits_total": total, "splits_by_feed_gap": by_feed, "splits_by_feed_gap_stopped_both_sides": still}


def main() -> None:
    with open("configs/pipeline.json", encoding="utf-8") as fh:
        cfg = json.load(fh)
    f, t = cfg["filter"], cfg["trajectory"]
    con = duckdb.connect()
    con.execute("SET memory_limit = '1500MB'; SET threads = 4")
    con.execute(f"CREATE VIEW clean AS SELECT mmsi, event_ts, sog FROM read_parquet('{PARQUET}')")
    out = feed_gaps(con, t["gap_minutes"], t["stop_sog_knots"])
    # Count the same days in the NOAA files, so a gap in the source can be told apart from a fault in the ETL.
    out["raw_rows_per_hour"] = {}
    for day in sorted({g["start"][:10] for g in out["gaps"]}):
        rows = con.execute(f"""SELECT hour(base_date_time), count(*), count(*) FILTER (WHERE latitude BETWEEN {f['lat_min']} AND {f['lat_max']}
            AND longitude BETWEEN {f['lon_min']} AND {f['lon_max']}) FROM read_csv('data/raw/ais-{day}.csv.zst', header = true,
            types = {{'mmsi': 'VARCHAR', 'base_date_time': 'TIMESTAMP'}}) GROUP BY 1 ORDER BY 1""").fetchall()
        hours = {h: (n, box) for h, n, box in rows}
        out["raw_rows_per_hour"][day] = {"all": [hours.get(h, (0, 0))[0] for h in range(24)], "study_area": [hours.get(h, (0, 0))[1] for h in range(24)]}
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != "raw_rows_per_hour"}))


if __name__ == "__main__":
    main()
