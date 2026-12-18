"""Single-machine DuckDB version of ais_etl.py: same filters, duplicate rule, segments, events and Parquet layout."""

import argparse
import json
import os
import resource
import shutil
import threading
import time

import duckdb

# Column order and types match AIS_SCHEMA in ais_etl.py; the order also decides which duplicate is kept.
COLUMNS = {
    "mmsi": "VARCHAR", "base_date_time": "VARCHAR", "longitude": "DOUBLE", "latitude": "DOUBLE", "sog": "DOUBLE",
    "cog": "DOUBLE", "heading": "INTEGER", "vessel_name": "VARCHAR", "imo": "VARCHAR", "call_sign": "VARCHAR",
    "vessel_type": "INTEGER", "status": "INTEGER", "length": "DOUBLE", "width": "DOUBLE", "draft": "DOUBLE",
    "cargo": "INTEGER", "transceiver": "VARCHAR",
}
TABLES = ("ais_clean", "trajectories", "events")


def build_sql(cfg: dict, files: list[str]) -> dict[str, str]:
    flt, traj = cfg["filter"], cfg["trajectory"]
    scan = f"read_csv({files!r}, header=true, delim=',', quote='\"', columns={COLUMNS!r})"
    zone = " ".join(
        f"WHEN latitude BETWEEN {z['lat_min']}::DOUBLE AND {z['lat_max']}::DOUBLE "
        f"AND longitude BETWEEN {z['lon_min']}::DOUBLE AND {z['lon_max']}::DOUBLE THEN '{z['zone_id']}'"
        for z in cfg["zones"]
    )
    order = ", ".join(f"{c} ASC NULLS LAST" for c in COLUMNS)
    event_cols = "mmsi, segment_id, '{kind}' AS event_type, zone_id, event_ts AS event_time, event_date, latitude, longitude, sog"
    no_stop = "NULL::TIMESTAMP AS stop_start, NULL::TIMESTAMP AS stop_end, NULL::DOUBLE AS stop_minutes"
    return {
        "count_input": f"SELECT count(*) FROM {scan}",
        "ais_clean": f"""
            CREATE TEMP TABLE ais_clean AS
            SELECT *, strftime(event_ts, '%Y-%m-%d') AS event_date, CASE {zone} ELSE 'offshore' END AS zone_id
            FROM (SELECT *, try_strptime(base_date_time, '%Y-%m-%d %H:%M:%S') AS event_ts FROM {scan})
            WHERE length(trim(mmsi)) > 0 AND event_ts IS NOT NULL
              AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180
              AND (sog IS NULL OR sog BETWEEN 0 AND {flt['max_sog_knots']}::DOUBLE)
              AND latitude BETWEEN {flt['lat_min']}::DOUBLE AND {flt['lat_max']}::DOUBLE
              AND longitude BETWEEN {flt['lon_min']}::DOUBLE AND {flt['lon_max']}::DOUBLE
              AND vessel_type BETWEEN {flt['vessel_type_min']} AND {flt['vessel_type_max']}
            QUALIFY row_number() OVER (PARTITION BY mmsi, base_date_time ORDER BY {order}) = 1""",
        "points": f"""
            CREATE TEMP TABLE points AS
            WITH lagged AS (
                SELECT *, lag(event_ts) OVER w AS prev_ts, lag(zone_id) OVER w AS prev_zone,
                       CASE WHEN sog <= {traj['stop_sog_knots']}::DOUBLE THEN 1 ELSE 0 END AS is_stopped
                FROM ais_clean WINDOW w AS (PARTITION BY mmsi ORDER BY event_ts)
            ), flagged AS (
                SELECT *, CASE WHEN prev_ts IS NULL OR epoch(event_ts) - epoch(prev_ts) > {traj['gap_minutes'] * 60}
                               THEN 1 ELSE 0 END AS is_new_seg FROM lagged
            ), numbered AS (
                SELECT *, mmsi || '_' || (sum(is_new_seg) OVER (PARTITION BY mmsi ORDER BY event_ts))::BIGINT AS segment_id
                FROM flagged
            )
            SELECT *, lead(zone_id) OVER s AS next_zone, lag(is_stopped) OVER s AS prev_stopped
            FROM numbered WINDOW s AS (PARTITION BY segment_id ORDER BY event_ts)""",
        "trajectories": """
            CREATE TEMP TABLE trajectories AS
            SELECT *, (epoch(end_ts) - epoch(start_ts)) / 60.0::DOUBLE AS duration_minutes,
                   CASE WHEN end_zone = 'offshore' THEN 'chua_xac_dinh' ELSE end_zone END AS next_zone_status
            FROM (SELECT mmsi, segment_id, min(event_ts) AS start_ts, max(event_ts) AS end_ts, min(event_date) AS event_date,
                         count(*) AS point_count, arg_min(zone_id, event_ts) AS start_zone, arg_max(zone_id, event_ts) AS end_zone,
                         avg(sog) AS avg_sog, max(draft) AS draft, max(length) AS length, sum(is_stopped)::BIGINT AS stopped_points
                  FROM points GROUP BY mmsi, segment_id)""",
        "events": f"""
            CREATE TEMP TABLE events AS
            WITH runs AS (
                SELECT *, sum(CASE WHEN prev_stopped IS NULL OR is_stopped <> prev_stopped THEN 1 ELSE 0 END)
                          OVER (PARTITION BY segment_id ORDER BY event_ts) AS stop_run
                FROM points
            ), stops AS (
                SELECT mmsi, segment_id, min(event_ts) AS stop_start, max(event_ts) AS stop_end,
                       arg_min(zone_id, event_ts) AS zone_id, arg_min(event_date, event_ts) AS event_date,
                       arg_min(latitude, event_ts) AS latitude, arg_min(longitude, event_ts) AS longitude, avg(sog) AS sog
                FROM runs WHERE is_stopped = 1 GROUP BY mmsi, segment_id, stop_run
            )
            SELECT {event_cols.format(kind='enter_zone')}, {no_stop} FROM points WHERE is_new_seg = 1 OR zone_id <> prev_zone
            UNION ALL
            SELECT {event_cols.format(kind='leave_zone')}, {no_stop} FROM points WHERE zone_id <> next_zone
            UNION ALL
            SELECT mmsi, segment_id, 'stop', zone_id, stop_start, event_date, latitude, longitude, sog,
                   stop_start, stop_end, (epoch(stop_end) - epoch(stop_start)) / 60.0::DOUBLE AS stop_minutes
            FROM stops WHERE (epoch(stop_end) - epoch(stop_start)) / 60.0 >= {traj['min_stop_minutes']}""",
    }


class SpillWatch(threading.Thread):
    """Largest size of DuckDB's temp folder, polled every 0.2 s (shorter spills can be missed)."""

    def __init__(self, path: str):
        super().__init__(daemon=True)
        self.path, self.peak, self.done = path, 0, threading.Event()

    def run(self) -> None:
        while not self.done.wait(0.2):
            size = 0
            for root, _, names in os.walk(self.path):
                for n in names:
                    try:
                        size += os.path.getsize(os.path.join(root, n))
                    except OSError:
                        pass  # file removed between listing and stat
            self.peak = max(self.peak, size)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the AIS ETL with DuckDB on one machine")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--subset", default="1d")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source", choices=["csv", "zst"], required=True, help="Decompressed CSV, or the raw .csv.zst")
    parser.add_argument("--csv-dir", default="/work/csv")
    parser.add_argument("--out-dir", default="/work/out")
    parser.add_argument("--temp-dir", default="/work/tmp")
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--memory-limit", default="3GB")
    parser.add_argument("--warmup", action="store_true")
    parser.add_argument("--runs-dir", default="data/simulation/runs")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    dates = cfg["dataset"]["subsets"][args.subset]
    folder, ext = (args.csv_dir, "csv") if args.source == "csv" else (cfg["dataset"]["raw_dir"], "csv.zst")
    files = [f"{folder}/ais-{d}.{ext}" for d in dates]
    sql = build_sql(cfg, files)
    out = f"{args.out_dir}/{args.run_id}"
    shutil.rmtree(args.temp_dir, ignore_errors=True)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(args.temp_dir)
    os.makedirs(out)

    spill = SpillWatch(args.temp_dir)
    spill.start()
    steps = {}
    t_init = time.perf_counter()
    con = duckdb.connect(config={"threads": args.threads, "memory_limit": args.memory_limit, "temp_directory": args.temp_dir,
                                 "preserve_insertion_order": False})
    init_sec = time.perf_counter() - t_init

    # Same step names and same work as ais_etl.py, including its separate input count.
    t0 = ts = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal ts
        now = time.perf_counter()
        steps[name], ts = round(now - ts, 3), now

    input_rows = con.execute(sql["count_input"]).fetchone()[0]
    lap("count_input")
    con.execute(sql["ais_clean"])
    lap("read_filter_dedup")
    for name in ("points", "trajectories", "events"):
        con.execute(sql[name])
    rows = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
    lap("segment_events")
    for t in TABLES:
        con.execute(f"COPY {t} TO '{out}/{t}' (FORMAT parquet, COMPRESSION snappy, PARTITION_BY (event_date), OVERWRITE)")
    lap("write_parquet")
    duration = time.perf_counter() - t0
    spill.done.set()
    spill.join()

    result = {
        "run_id": args.run_id, "warmup": args.warmup, "engine_version": duckdb.__version__, "source": args.source,
        "dates": dates, "threads": args.threads, "memory_limit": args.memory_limit,
        "input_rows": input_rows, "clean_rows": rows["ais_clean"], "trajectory_rows": rows["trajectories"],
        "event_rows": rows["events"], "engine_init_sec": round(init_sec, 3), "steps_sec": steps,
        "duration_sec": round(duration, 3), "rows_per_sec": round(input_rows / duration, 2),
        "process_peak_rss_gib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20, 3),
        "disk_spill_mb": round(spill.peak / 1e6, 1), "output_path": out,
    }
    run_dir = os.path.join(args.runs_dir, args.run_id)
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
