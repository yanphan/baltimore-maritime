"""FastAPI backend: cargo vessels per hour, vessel list and one-day track from Parquet, plus benchmark figures and simulation."""

import json
import os
from datetime import date, datetime, timedelta
from typing import Any

import duckdb
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from src.simulation.diversion import VesselOrder, run_diversion_comparison

app = FastAPI(title="Baltimore AIS Big Data Dashboard")
STATIC_INDEX = os.path.join(os.path.dirname(__file__), "static", "index.html")
PARQUET_DIR = "data/interim/parquet_31d"
FEED_GAPS = "data/simulation/quality/feed_gaps_31d.json"
RUNS_DIR, OPT_DIR = "data/simulation/runs", "data/simulation/optimization"
FIGURES = {"engines": "duckdb_vs_spark_ver1.html", "improvement": "spark_improvement_ver1.html", "nosql": "nosql_vs_parquet_ver1.html"}
# An empty zone means the whole study area.
IN_SCOPE = "event_date = ?::DATE AND (? = '' OR zone_id = ?)"


def _load_cfg() -> dict:
    with open("configs/pipeline.json", "r", encoding="utf-8") as fh:
        return json.load(fh)


def query(sql: str, params: list[Any]) -> list[dict]:
    """{clean} and {events} stand for the partitioned Parquet tables; a fresh connection keeps requests independent."""
    tables = {k: f"read_parquet('{PARQUET_DIR}/{t}/*/*.parquet', hive_partitioning = true)" for k, t in (("clean", "ais_clean"), ("events", "events"))}
    with duckdb.connect() as con:
        cur = con.execute(sql.format(**tables), params)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_INDEX, headers={"Cache-Control": "no-cache"})  # otherwise browsers keep showing the old page after an update


@app.get("/api/options")
def api_options() -> dict:
    days = sorted(d.split("=")[1] for d in os.listdir(f"{PARQUET_DIR}/ais_clean") if d.startswith("event_date="))
    return {"days": days, "zones": _load_cfg()["zones"]}


def missing_minutes(day: date) -> list[int]:
    """Minutes of each hour (UTC) that fall in a gap of the NOAA feed. Only the gaps over 60 minutes listed by feed_gaps.py are known."""
    with open(FEED_GAPS, "r", encoding="utf-8") as fh:
        gaps = [(datetime.fromisoformat(g["start"]), datetime.fromisoformat(g["end"])) for g in json.load(fh)["gaps"]]
    starts = [datetime.fromisoformat(str(day)) + timedelta(hours=h) for h in range(24)]
    return [round(sum(max(0.0, (min(b, s + timedelta(hours=1)) - max(a, s)).total_seconds()) for a, b in gaps) / 60) for s in starts]


@app.get("/api/hours")
def api_hours(day: date, zone: str = "") -> list[dict]:
    """Distinct cargo vessels with at least one AIS point in the zone, for each of the 24 hours (UTC).

    missing_minutes above 0 means the source has no data for part of the hour, so a low or zero count is not a real drop in traffic.
    """
    rows = query(f"SELECT hour(event_ts) AS h, count(DISTINCT mmsi) AS n FROM {{clean}} WHERE {IN_SCOPE} GROUP BY 1", [str(day), zone, zone])
    found = {r["h"]: r["n"] for r in rows}
    missing = missing_minutes(day)
    return [{"hour": h, "vessels": found.get(h, 0), "missing_minutes": missing[h]} for h in range(24)]


@app.get("/api/vessels")
def api_vessels(day: date, hour: int, zone: str = "") -> list[dict]:
    return query(
        f"""SELECT mmsi, any_value(vessel_name) AS name, max(length) AS length, count(*) AS points,
                   strftime(min(event_ts), '%H:%M') AS first_seen, strftime(max(event_ts), '%H:%M') AS last_seen, round(avg(sog), 1) AS avg_sog
            FROM {{clean}} WHERE {IN_SCOPE} AND hour(event_ts) = ? GROUP BY mmsi ORDER BY name, mmsi""",
        [str(day), zone, zone, hour])


@app.get("/api/track")
def api_track(day: date, mmsi: str) -> dict:
    """All points of the vessel that day, and every stop that overlaps the day even if it began earlier."""
    points = query("SELECT strftime(event_ts, '%H:%M:%S') AS t, longitude AS lon, latitude AS lat, sog, zone_id FROM {clean} "
                   "WHERE event_date = ?::DATE AND mmsi = ? ORDER BY event_ts", [str(day), mmsi])
    stops = query("SELECT zone_id, longitude AS lon, latitude AS lat, strftime(stop_start, '%Y-%m-%d %H:%M') AS start, "
                  "strftime(stop_end, '%Y-%m-%d %H:%M') AS \"end\", round(stop_minutes, 1) AS minutes FROM {events} "
                  "WHERE event_type = 'stop' AND mmsi = ? AND stop_start < ?::DATE + INTERVAL 1 DAY AND stop_end >= ?::DATE ORDER BY stop_start",
                  [mmsi, str(day), str(day)])
    return {"points": points, "stops": stops}


@app.get("/api/map/positions")
def api_map_positions(day: date) -> list[dict]:
    """Last point of each vessel in every 10-minute step of the day (step 0 = 00:00 to 00:09), as [step, lon, lat, sog]."""
    return query("""WITH p AS (SELECT *, (hour(event_ts) * 60 + minute(event_ts)) // 10 AS step FROM {clean} WHERE event_date = ?::DATE),
        s AS (SELECT mmsi, step, any_value(vessel_name) AS name, max(length) AS length, round(arg_max(longitude, event_ts), 4) AS lon,
                     round(arg_max(latitude, event_ts), 4) AS lat, arg_max(sog, event_ts) AS sog FROM p GROUP BY mmsi, step)
        SELECT mmsi, any_value(name) AS name, max(length) AS length, list([step, lon, lat, sog] ORDER BY step) AS points
        FROM s GROUP BY mmsi ORDER BY name, mmsi""", [str(day)])


@app.get("/api/map/density")
def api_map_density(day: date | None = None) -> list[dict]:
    """Distinct moving vessels per 0.01 degree cell. Points under 10 minutes apart are joined by a straight line, so fast ships leave no holes;
    pairs that need over 30 knots are position errors and are not joined."""
    d = str(day) if day else None
    return query("""WITH p AS (SELECT mmsi, longitude AS x, latitude AS y, sog, event_ts AS t, lead(longitude) OVER w AS nx, lead(latitude) OVER w AS ny,
                                      lead(event_ts) OVER w AS nt FROM {clean} WHERE ?::DATE IS NULL OR event_date = ?::DATE WINDOW w AS (PARTITION BY mmsi ORDER BY event_ts))
        SELECT floor((x + (nx - x) * k / 4) * 100)::INT AS x, floor((y + (ny - y) * k / 4) * 100)::INT AS y, count(DISTINCT mmsi) AS n
        FROM p, range(4) r(k) WHERE sog > 1 AND nt - t < INTERVAL 10 MINUTE
          AND 60 * sqrt((ny - y) ** 2 + ((nx - x) * 0.79) ** 2) <= 30 * epoch(nt - t) / 3600 GROUP BY 1, 2""", [d, d])


@app.get("/api/map/flows")
def api_map_flows(day: date | None = None) -> list[dict]:
    """Trips between two configured zones, counted on arrival. Time outside the zones is skipped, but silence over 6 hours ends the trip.

    Jumps faster than 30 knots are position errors (one vessel "sails" from Baltimore to Virginia in 1.5 minutes) and are dropped.
    """
    d = str(day) if day else None
    return query("""WITH p AS (SELECT mmsi, event_ts AS t, event_date, zone_id AS z, longitude AS x, latitude AS y,
                                      event_ts - lag(event_ts) OVER (PARTITION BY mmsi ORDER BY event_ts) AS gap FROM {clean}),
        v AS (SELECT *, sum(coalesce(gap > INTERVAL 6 HOUR, false)::INT) OVER (PARTITION BY mmsi ORDER BY t) AS visit FROM p),
        n AS (SELECT *, lag(z) OVER w AS pz, epoch(t - lag(t) OVER w) / 3600 AS hours,
                     60 * sqrt((y - lag(y) OVER w) ** 2 + ((x - lag(x) OVER w) * 0.79) ** 2) AS miles
              FROM v WHERE z <> 'offshore' WINDOW w AS (PARTITION BY mmsi, visit ORDER BY t))
        SELECT pz AS origin, z AS target, count(*) AS trips, count(DISTINCT mmsi) AS vessels FROM n
        WHERE pz <> z AND miles <= 30 * hours AND (?::DATE IS NULL OR event_date = ?::DATE) GROUP BY 1, 2 ORDER BY trips DESC, 1, 2""", [d, d])


@app.get("/figures/{name}")
def figure(name: str) -> FileResponse:
    if name not in FIGURES:
        raise HTTPException(404)
    return FileResponse(os.path.join("docs/figures", FIGURES[name]))


@app.get("/api/benchmarks")
def api_benchmarks() -> dict:
    """Median of the measured ETL runs per setup and subset, with the spread of the total time. Warm-up runs are left out."""
    df = pd.read_csv(f"{RUNS_DIR}/index.csv", dtype={"executors": "Int64"})
    df = df[~df["warmup"] & (df["exit_code"] == 0) & df["engine"].isin(["spark", "duckdb"])]
    keys = ["subset", "engine", "executors", "variant", "source"]
    steps = ["step_count_input", "step_read_filter_dedup", "step_segment_events", "step_write_parquet"]
    groups = df.groupby(keys, dropna=False)
    out = groups[["input_rows", "duration_sec", "rows_per_sec", "peak_mem_gib", *steps]].median()
    out = out.assign(runs=groups.size(), min_sec=groups["duration_sec"].min(), max_sec=groups["duration_sec"].max()).reset_index()
    with open(f"{RUNS_DIR}/ingest_31d.json", "r", encoding="utf-8") as fh:
        days = json.load(fh)["days"]
    subsets = _load_cfg()["dataset"]["subsets"]
    ingest = {s: round(sum(d["decompress_sec"] + d["hdfs_upload_sec"] for d in days[: len(subsets[s])]), 1) for s in df["subset"].unique()}
    return {"setups": json.loads(out.to_json(orient="records")), "ingest_sec": ingest}


@app.get("/api/optimization")
def api_optimization(run: str = "") -> dict:
    """One saved optimisation run: its metrics and the schedule of the GA and of each baseline. No run name means the first one."""
    runs = sorted(d for d in os.listdir(OPT_DIR) if os.path.isfile(f"{OPT_DIR}/{d}/schedule.csv"))
    run = run or runs[0]
    if run not in runs:
        raise HTTPException(404, "unknown run")
    out = {"runs": runs, "run": run, "schedule": json.loads(pd.read_csv(f"{OPT_DIR}/{run}/schedule.csv", dtype={"mmsi": str}).to_json(orient="records"))}
    for name in ("metrics", "meta", "instance"):
        with open(f"{OPT_DIR}/{run}/{name}.json", "r", encoding="utf-8") as fh:
            out[name] = json.load(fh)
    out["scenario"] = out.pop("instance")["scenario"]
    return out


@app.get("/api/simulation")
def api_simulation(virginia_capacity: int = 10, baltimore_wait: float = 48.0) -> dict:
    cfg = _load_cfg()
    sim_cfg = dict(cfg["simulation"])
    sim_cfg["virginia_capacity_vessels"] = virginia_capacity
    sim_cfg["baltimore_wait_hours_base"] = baltimore_wait

    # Sorted so the same 40 trajectories are used whatever order the Parquet files come in.
    tdf = pd.read_parquet(f"{PARQUET_DIR}/trajectories").sort_values(["start_ts", "mmsi"]).head(40)
    vessels = [
        VesselOrder(
            mmsi=str(r["mmsi"]),
            arrival_hour=float(idx * 1.5),
            deadline_hour=float(idx * 1.5) + float(sim_cfg["default_deadline_hours"]),
            shipments=int(sim_cfg["shipments_per_vessel_default"]),
            draft_m=float(r["draft"]) if pd.notna(r["draft"]) else None,
        )
        for idx, (_, r) in enumerate(tdf.iterrows())
    ]
    comp = run_diversion_comparison(vessels, sim_cfg)
    summary = [{"policy": k, **{f: v[f] for f in ("diverted_count", "delayed_shipments", "total_overdue_hours")}} for k, v in comp.items()]
    return {"status": "ok", "assumptions": sim_cfg, "summary": summary}
