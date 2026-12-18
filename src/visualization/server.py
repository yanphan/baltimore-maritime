"""FastAPI backend serving the modern Plotly.js dashboard and experiment APIs."""

import glob
import json
import os
import statistics
from fastapi import FastAPI
from fastapi.responses import FileResponse
import pandas as pd
from src.simulation.diversion import VesselOrder, run_diversion_comparison

app = FastAPI(title="Baltimore AIS Big Data Dashboard")
STATIC_INDEX = os.path.join(os.path.dirname(__file__), "static", "index.html")


def _load_cfg() -> dict:
    with open("configs/pipeline.json", "r", encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_INDEX)


@app.get("/api/audit")
def api_audit() -> dict:
    path = "data/simulation/trajectory_audit.json"
    if not os.path.exists(path):
        return {"status": "chua_do"}
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/api/spark")
def api_spark() -> dict:
    files = sorted(glob.glob("data/simulation/spark_benchmarks/*.json"))
    run_files = [f for f in files if not os.path.basename(f).startswith("eventlog_")]
    event_files = [f for f in files if os.path.basename(f).startswith("eventlog_")]
    if not run_files:
        return {"status": "chua_do", "runs": [], "medians": [], "stages": [], "task_timeline": []}

    runs = [json.load(open(f, encoding="utf-8")) for f in run_files]
    medians = []
    for sub in ("1d", "3d", "7d", "31d", "mar_sample"):
        for ex in (1, 2, 3):
            m = [r for r in runs if r["run_id"].startswith(f"{sub}_e{ex}_r") and not r.get("warmup")]
            if m:
                medians.append(
                    {
                        "subset": sub,
                        "executors": ex,
                        "total_cores": ex * m[0].get("executor_cores", 2),
                        "runs_count": len(m),
                        "median_duration_sec": round(statistics.median([r["duration_sec"] for r in m]), 3),
                        "median_rows_per_sec": round(statistics.median([r["rows_per_sec"] for r in m]), 2),
                        "input_rows": m[0]["input_rows"],
                        "clean_rows": m[0]["clean_rows"],
                        "trajectory_rows": m[0]["trajectory_rows"],
                        "event_rows": m[0]["event_rows"],
                    }
                )

    stages, timeline = [], []
    if event_files:
        # Pick the latest non-empty event log
        for ef in reversed(event_files):
            ev = json.load(open(ef, encoding="utf-8"))
            if ev.get("stages"):
                stages = ev["stages"]
                timeline = ev.get("task_timeline", [])[:300]
                break

    return {"status": "ok", "runs": runs, "medians": medians, "stages": stages, "task_timeline": timeline}


@app.get("/api/nosql")
def api_nosql() -> dict:
    p_path = "data/simulation/nosql_benchmarks/parquet_baseline.json"
    n_path = "data/simulation/nosql_benchmarks/nosql_comparison.json"
    if not os.path.exists(p_path) and not os.path.exists(n_path):
        return {"status": "chua_do", "rows": []}

    rows = []
    equivalence = {}
    prep_sec = None
    if os.path.exists(p_path):
        p = json.load(open(p_path, encoding="utf-8"))
        rows.append(
            {
                "engine": "Apache Parquet (Spark ấm)",
                "load_sec": None,
                "storage_mb": None,
                "q1_median_ms": p["q1_median_ms"],
                "q1_p95_ms": p["q1_p95_ms"],
                "q2_median_ms": p["q2_median_ms"],
                "q2_p95_ms": p["q2_p95_ms"],
            }
        )
    if os.path.exists(n_path):
        n = json.load(open(n_path, encoding="utf-8"))
        prep_sec = n.get("prep_sec")
        equivalence = n.get("equivalence", {})
        for key, label in (("mongodb", "MongoDB 7.0.37"), ("cassandra", "Cassandra 4.1.12")):
            d = n[key]
            rows.append(
                {
                    "engine": label,
                    "load_sec": d["load_sec"],
                    "storage_mb": d["storage_mb"],
                    "q1_median_ms": d["q1_median_ms"],
                    "q1_p95_ms": d["q1_p95_ms"],
                    "q2_median_ms": d["q2_median_ms"],
                    "q2_p95_ms": d["q2_p95_ms"],
                }
            )
    return {"status": "ok", "prep_sec": prep_sec, "equivalence": equivalence, "rows": rows}


@app.get("/api/simulation")
def api_simulation(virginia_capacity: int = 10, baltimore_wait: float = 48.0) -> dict:
    traj_dir = "data/interim/parquet_export/trajectories"
    if not os.path.exists(traj_dir):
        return {"status": "chua_do"}

    cfg = _load_cfg()
    sim_cfg = dict(cfg["simulation"])
    sim_cfg["virginia_capacity_vessels"] = virginia_capacity
    sim_cfg["baltimore_wait_hours_base"] = baltimore_wait

    tdf = pd.read_parquet(traj_dir).head(40)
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
    summary = [
        {
            "policy": k,
            "diverted_count": v["diverted_count"],
            "delayed_shipments": v["delayed_shipments"],
            "total_overdue_hours": v["total_overdue_hours"],
        }
        for k, v in comp.items()
    ]
    return {
        "status": "ok",
        "assumptions": sim_cfg,
        "summary": summary,
        "priority_decisions": comp["priority_overdue"]["decisions"][:20],
    }
