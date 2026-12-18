"""FastAPI backend: cargo vessels per hour, vessel list and one-day track from Parquet, plus benchmark figures and simulation."""

import json
import os
from datetime import date
from typing import Any

import duckdb
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from src.simulation.diversion import VesselOrder, run_diversion_comparison

app = FastAPI(title="Baltimore AIS Big Data Dashboard")
STATIC_INDEX = os.path.join(os.path.dirname(__file__), "static", "index.html")
PARQUET_DIR = "data/interim/parquet_31d"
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
    return FileResponse(STATIC_INDEX)


@app.get("/api/options")
def api_options() -> dict:
    days = sorted(d.split("=")[1] for d in os.listdir(f"{PARQUET_DIR}/ais_clean") if d.startswith("event_date="))
    return {"days": days, "zones": _load_cfg()["zones"]}


@app.get("/api/hours")
def api_hours(day: date, zone: str = "") -> list[dict]:
    """Distinct cargo vessels with at least one AIS point in the zone, for each of the 24 hours (UTC)."""
    rows = query(f"SELECT hour(event_ts) AS h, count(DISTINCT mmsi) AS n FROM {{clean}} WHERE {IN_SCOPE} GROUP BY 1", [str(day), zone, zone])
    found = {r["h"]: r["n"] for r in rows}
    return [{"hour": h, "vessels": found.get(h, 0)} for h in range(24)]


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


@app.get("/figures/{name}")
def figure(name: str) -> FileResponse:
    if name not in FIGURES:
        raise HTTPException(404)
    return FileResponse(os.path.join("docs/figures", FIGURES[name]))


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
