"""Build the instance from AIS, run the GA with several seeds and save everything needed to reuse the result.

python -m src.optimization.run --run-id bridge_20240326_ga_r1
"""

import argparse
import csv
import hashlib
import json
import os
import platform
import statistics
import time
from dataclasses import asdict
from datetime import datetime, timezone

import numpy as np

from src.optimization.ga import run_ga
from src.optimization.model import Problem, Result, Vessel, haversine_nm

OUT_DIR = "data/simulation/optimization"
CODE = [f"src/optimization/{f}.py" for f in ("model", "ga", "run")]


def tier(tiers: list, draft: float | None) -> float:
    """Opening hour for a draft; an unknown draft waits for the last (deepest) opening."""
    return next((h for top, h in tiers if draft is not None and (top is None or draft <= top)), tiers[-1][1])


def transit_hours(cfg: dict, length: float | None, draft: float | None) -> float:
    if length is None or draft is None:
        return cfg["channel_transit_default_hours"]
    return next(t["hours"] for t in cfg["channel_transit_tiers"]
                if t["max_length_m"] is None or (length <= t["max_length_m"] and draft <= t["max_draft_m"]))


def build_instance(cfg: dict, zones: dict[str, dict]) -> dict:
    """Vessels bound for Baltimore at t0, from AIS points at or before t0 only.

    AIS here has no destination. A vessel counts as inbound if it lies still in the Baltimore anchorage or channel, or if it moves on a northward
    course inside the bay. Vessels already in the port are past the closed channel and are left out.
    """
    import duckdb

    rows = duckdb.execute(
        """WITH p AS (SELECT * FROM read_parquet($path, hive_partitioning = true) WHERE event_ts <= $t0::TIMESTAMP)
        SELECT mmsi, arg_max(vessel_name, event_ts) AS name, strftime(max(event_ts), '%Y-%m-%d %H:%M:%S') AS position_time, arg_max(latitude, event_ts) AS lat,
               arg_max(longitude, event_ts) AS lon, arg_max(sog, event_ts) AS sog, arg_max(cog, event_ts) AS cog, arg_max(zone_id, event_ts) AS zone,
               arg_max(draft, event_ts) FILTER (draft > 0) AS draft, max(length) FILTER (length > 0) AS length, max(width) FILTER (width > 0) AS width,
               avg(sog) FILTER (sog > $moving) AS speed
        FROM p GROUP BY mmsi HAVING max(event_ts) > $t0::TIMESTAMP - to_hours($age) ORDER BY mmsi""",
        {"path": f"{cfg['parquet_dir']}/ais_clean/*/*.parquet", "t0": cfg["t0"], "moving": cfg["moving_sog_knots"], "age": cfg["max_position_age_hours"]})
    names = [d[0] for d in rows.description]
    seen = [dict(zip(names, r)) for r in rows.fetchall()]

    def inbound(s: dict) -> bool:
        if s["zone"] == "baltimore_port":
            return False
        if s["sog"] is None or s["sog"] <= cfg["moving_sog_knots"]:
            return s["zone"] in ("baltimore_anchorage", "baltimore_channel")
        return s["lat"] >= cfg["inbound_lat_min"] and s["cog"] is not None and (s["cog"] >= cfg["inbound_cog_from"] or s["cog"] <= cfg["inbound_cog_to"])

    fleet = [s for s in seen if inbound(s)]
    if not fleet:
        raise SystemExit("No inbound vessel at t0")
    center = {z: ((c["lat_min"] + c["lat_max"]) / 2, (c["lon_min"] + c["lon_max"]) / 2) for z, c in zones.items()}
    # Mean speed for vessels never seen moving, and mean size over the vessels with all three dimensions.
    fleet_speed = statistics.mean(s["speed"] for s in fleet if s["speed"])
    full = [s for s in fleet if s["length"] and s["width"] and s["draft"]]
    mean = {k: statistics.mean(s[k] for s in full) for k in ("length", "width", "draft")}
    vessels = []
    for s in fleet:
        speed = s["speed"] or fleet_speed
        d_bal = 0.0 if s["zone"] == "baltimore_anchorage" else haversine_nm(s["lat"], s["lon"], *center["baltimore_anchorage"])
        d_va = haversine_nm(s["lat"], s["lon"], *center["virginia_port"])
        size = np.prod([(s[k] or mean[k]) / mean[k] for k in mean])
        a = d_bal / speed
        s.update(speed_used=speed, speed_assumed=not s["speed"], distance_baltimore_nm=d_bal, distance_virginia_nm=d_va)
        vessels.append(Vessel(s["mmsi"], s["name"] or s["mmsi"], a, d_va / speed, s["draft"], max(1, int(cfg["standard_shipments"] * size + 1e-9)),
                              transit_hours(cfg, s["length"], s["draft"]), tier(cfg["channel_open_tiers"], s["draft"]), a + cfg["deadline_after_arrival_hours"]))
    return {"scenario": cfg, "vessels_seen": len(seen), "fleet_speed_knots": fleet_speed, "fleet_mean_size": mean,
            "vessels": [asdict(v) for v in vessels], "ais": fleet}


def summary(res: Result) -> dict:
    return {"feasible": res.feasible, "late_shipments": res.key[1] if res.feasible else None, "late_hours": res.key[2] if res.feasible else None,
            "unscheduled_vessels": 0 if res.feasible else res.key[1], "diverted": sum(res.x)}


def schedule(problem: Problem, method: str, res: Result) -> list[dict]:
    """One row per vessel; an infeasible plan has no finish times because its queue stops early."""
    rows = []
    for i, v in enumerate(problem.v):
        s = res.start.get(i)
        f = problem.finish(i, res.start) if res.feasible else None
        rows.append({"method": method, "mmsi": v.mmsi, "name": v.name, "decision": "divert_virginia" if res.x[i] else "wait_baltimore",
                     "queue_position": None if res.x[i] else res.order.index(i) + 1, "arrive_baltimore_h": v.a, "channel_open_h": v.open, "ready_h": problem.r[i],
                     "enter_channel_h": s, "leave_channel_h": None if s is None else s + v.p, "arrive_virginia_h": v.b, "delivered_h": f, "deadline_h": v.d,
                     "late": None if f is None else int(f - v.d >= 1e-9), "late_hours": None if f is None else max(0.0, f - v.d), "shipments": v.w,
                     "draft_m": v.draft, "eligible_virginia": problem.eligible[i], "urgency_g": problem.g[i]})
    return rows


def write_csv(path: str, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        out = csv.DictWriter(fh, rows[0].keys(), lineterminator="\n")
        out.writeheader()
        out.writerows({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in rows)


def write_json(path: str, data: dict) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)


def git_commit() -> str | None:
    """Read .git directly: the app image has no git."""
    try:
        with open(".git/HEAD", encoding="utf-8") as fh:
            head = fh.read().strip()
        if not head.startswith("ref: "):
            return head
        with open(f".git/{head[5:]}", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def plot(path: str, history: list[dict], baselines: dict) -> None:
    import plotly.graph_objects as go

    fig = go.Figure()
    seeds = sorted({h["seed"] for h in history})
    for s in seeds:
        rows = [h for h in history if h["seed"] == s and h["best_late_shipments"] is not None]
        fig.add_scatter(x=[h["generation"] for h in rows], y=[h["best_late_shipments"] for h in rows], line={"color": "#257de0", "width": 2, "shape": "hv"}, opacity=0.5,
                        name="GA, mỗi đường một seed", legendgroup="ga", showlegend=s == seeds[0], hovertemplate=f"seed {s}, thế hệ %{{x}}: %{{y}} lô<extra></extra>")
    names = {"all_wait": "Tất cả chờ", "fcfs_divert": "Chuyển theo thứ tự đến", "priority_g": "Ưu tiên theo g"}
    for k, b in baselines.items():
        if b["feasible"]:
            fig.add_hline(y=b["late_shipments"], line={"color": "#777", "width": 1, "dash": "dash"}, annotation_text=f"{names[k]}: {b['late_shipments']} lô", annotation_position="top right")
    fig.update_layout(title="Số lô quy đổi giao trễ tốt nhất theo thế hệ", template="plotly_white", xaxis_title="Thế hệ", yaxis_title="Số lô quy đổi giao trễ", yaxis_rangemode="tozero")
    fig.write_html(path, include_plotlyjs="cdn")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default="configs/optimization.json")
    parser.add_argument("--instance", help="instance.json of an earlier run: reuse its vessels and scenario instead of reading AIS")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--seeds", type=int, default=10, help="independent runs, seeds 1..N")
    parser.add_argument("--no-baseline-start", action="store_true", help="start from random solutions only")
    args = parser.parse_args()
    out = os.path.join(OUT_DIR, args.run_id)
    if os.path.exists(out):
        raise SystemExit(f"{out} already exists; choose another --run-id")
    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    if args.instance:
        with open(args.instance, encoding="utf-8") as fh:
            instance = json.load(fh)
    else:
        with open("configs/pipeline.json", encoding="utf-8") as fh:
            instance = build_instance(cfg["scenario"], {z["zone_id"]: z for z in json.load(fh)["zones"]})
    problem = Problem([Vessel(**v) for v in instance["vessels"]], instance["scenario"])

    started = datetime.now(timezone.utc).isoformat()
    plans = {k: problem.simulate(*s) for k, s in problem.baselines().items()}
    start = [] if args.no_baseline_start else [problem.encode(r.x, s[1]) for r, s in zip(plans.values(), problem.baselines().values())]
    runs, history = [], []
    for seed in range(1, args.seeds + 1):
        clock = time.perf_counter()
        got = run_ga(lambda u: problem.evaluate(u).key, 2 * problem.n, seed, start=start, **cfg["ga"])
        seconds, best = time.perf_counter() - clock, None
        for generation, costs in enumerate(got["history"]):
            feasible = [c for c in costs if c[0] == 0]
            low = min(costs)
            best = low if best is None else min(best, low)
            history.append({"seed": seed, "generation": generation, "best_late_shipments": None if best[0] else best[1], "best_late_hours": None if best[0] else best[2],
                            "generation_best_late_shipments": None if low[0] else low[1], "mean_late_shipments": statistics.mean(c[1] for c in feasible) if feasible else None,
                            "feasible_individuals": len(feasible)})
        res = problem.evaluate(got["best"])
        runs.append({"seed": seed, **summary(res), "best_generation": got["best_generation"], "evaluations": sum(map(len, got["history"])), "seconds": round(seconds, 3),
                     "x": res.x, "queue_mmsi": [problem.v[i].mmsi for i in res.order], "u": got["best"].tolist()})
        print(f"seed {seed}: {res.key} generation {got['best_generation']} {seconds:.1f} s", flush=True)
    top = min(runs, key=lambda r: problem.evaluate(r["u"]).key)
    plans["ga_best"] = problem.evaluate(top["u"])
    base = {k: summary(r) for k, r in plans.items() if k != "ga_best"}
    win = summary(plans["ga_best"])
    for b in base.values():  # (21): only when both plans are feasible and the baseline has late shipments
        ok = win["feasible"] and b["feasible"] and b["late_shipments"] > 0
        b["reduction_late_shipments"] = b["late_shipments"] - win["late_shipments"] if ok else None
        b["reduction_percent"] = round(100 * (b["late_shipments"] - win["late_shipments"]) / b["late_shipments"], 2) if ok else None
    spread = {}
    for k in ("late_shipments", "late_hours", "best_generation", "seconds"):
        vals = [r[k] for r in runs if r[k] is not None]
        spread[k] = {"min": min(vals), "median": statistics.median(vals), "mean": statistics.mean(vals), "max": max(vals), "stdev": statistics.stdev(vals) if len(vals) > 1 else 0.0} if vals else None

    os.makedirs(out)
    write_json(f"{out}/instance.json", instance)
    write_json(f"{out}/metrics.json", {"vessels": problem.n, "eligible_virginia": sum(problem.eligible), "total_shipments": sum(v.w for v in problem.v), "best_seed": top["seed"],
                                       "ga_best": win, "baselines": base, "across_seeds": spread})
    write_json(f"{out}/solutions.json", {"mmsi": [v.mmsi for v in problem.v], "runs": runs})
    write_csv(f"{out}/runs.csv", [{k: v for k, v in r.items() if k not in ("x", "u", "queue_mmsi")} for r in runs])
    write_csv(f"{out}/convergence.csv", history)
    write_csv(f"{out}/schedule.csv", [row for k, r in plans.items() for row in schedule(problem, k, r)])
    plot(f"{out}/convergence.html", history, base)
    write_json(f"{out}/meta.json", {"run_id": args.run_id, "algorithm": "ga", "ga": cfg["ga"], "seeds": args.seeds, "baseline_start": not args.no_baseline_start,
                                    "instance_from": args.instance or instance["scenario"]["parquet_dir"], "started_at": started, "ended_at": datetime.now(timezone.utc).isoformat(),
                                    "git_commit": git_commit(), "code_sha256": {f: hashlib.sha256(open(f, "rb").read()).hexdigest() for f in CODE},
                                    "python": platform.python_version(), "numpy": np.__version__})
    print(json.dumps({"ga_best": win, "baselines": base, "across_seeds": spread}, indent=1))


if __name__ == "__main__":
    main()
