"""Change one assumed parameter at a time on a saved instance; compare the baselines, the GA and the exact optimum.

python -m src.optimization.sensitivity --instance data/simulation/optimization/bridge_20240326_ga_r1/instance.json --run-id bridge_20240326_sensitivity_r1
"""

import argparse
import copy
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

from src.optimization.exact import best_orders, solve, total
from src.optimization.ga import run_ga
from src.optimization.model import Problem, Vessel
from src.optimization.run import OUT_DIR, git_commit, summary, write_csv, write_json

# Each list holds the base value too. Opening shift: hours added to every channel opening.
GRID = {"baltimore_frame_capacity": [1, 2, 3, 4], "virginia_frame_capacity": [1, 2, 3, 4, 5], "channel_open_shift_hours": [-12, -6, 0, 6, 12, 24],
        "deadline_after_arrival_hours": [48, 54, 60, 66, 72], "port_hours_both": [4, 8, 12, 16]}
SEEDS = (1, 2, 3)


def make(instance: dict, parameter: str, value: float) -> Problem:
    inst = copy.deepcopy(instance)
    cfg, vessels = inst["scenario"], inst["vessels"]
    if parameter == "channel_open_shift_hours":
        for v in vessels:
            v["open"] = max(0.0, v["open"] + value)
    elif parameter == "deadline_after_arrival_hours":
        for v in vessels:
            v["d"] = v["a"] + value
    elif parameter == "port_hours_both":
        cfg["port_hours_baltimore"] = cfg["port_hours_virginia"] = float(value)
    else:
        cfg[parameter] = value
    return Problem([Vessel(**v) for v in vessels], cfg)


def one(task: tuple) -> dict:
    instance, ga, parameter, value = task
    p = make(instance, parameter, value)
    row = {"parameter": parameter, "value": value}
    plans = p.baselines()
    for name, plan in plans.items():
        s = summary(p.simulate(*plan))
        row |= {f"{name}_{k}": s[k] for k in ("late_shipments", "late_hours", "unscheduled_vessels", "diverted")}
    start = [p.encode(*s) for s in plans.values()]
    runs = [run_ga(lambda u: p.evaluate(u).key, 2 * p.n, seed, start=start, **ga) for seed in SEEDS]
    best = p.evaluate(min(runs, key=lambda r: r["cost"])["best"])
    s, optimum = summary(best), solve(p)
    row |= {f"ga_{k}": s[k] for k in ("late_shipments", "late_hours", "unscheduled_vessels", "diverted")}
    row |= {"exact_late_shipments": optimum and optimum[0][0], "exact_late_hours": optimum and optimum[0][1],
            "ga_seeds_at_optimum": sum(optimum is not None and r["cost"] == (0, *optimum[0]) for r in runs), "ga_seeds": len(runs)}
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--config", default="configs/optimization.json", help="only its ga part is used")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    out = os.path.join(OUT_DIR, args.run_id)
    if os.path.exists(out):
        raise SystemExit(f"{out} already exists; choose another --run-id")
    with open(args.instance, encoding="utf-8") as fh:
        instance = json.load(fh)
    with open(args.config, encoding="utf-8") as fh:
        ga = json.load(fh)["ga"]
    started = datetime.now(timezone.utc).isoformat()
    tasks = [(instance, ga, k, v) for k, values in GRID.items() for v in values]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(one, tasks))

    # Same choice of port as each baseline, but with the best channel order: separates the two decisions.
    p = Problem([Vessel(**v) for v in instance["vessels"]], instance["scenario"])
    orders, optimum, split = best_orders(p), solve(p), {}
    for name, plan in p.baselines().items():
        res = p.simulate(*plan)
        value = total(p, orders, [i for i in range(p.n) if res.x[i]])
        split[name] = {"own_order": summary(res), "best_order": value and {"late_shipments": value[0], "late_hours": value[1]}}
    os.makedirs(out)
    write_csv(f"{out}/sensitivity.csv", rows)
    write_json(f"{out}/exact.json", {"late_shipments": optimum[0][0], "late_hours": optimum[0][1], "diverted_mmsi": [p.v[i].mmsi for i in optimum[1]], "baseline_choice_with_best_order": split})
    code = [f"src/optimization/{f}.py" for f in ("model", "ga", "run", "exact", "sensitivity")]
    write_json(f"{out}/meta.json", {"run_id": args.run_id, "instance": args.instance, "ga": ga, "seeds": SEEDS, "grid": GRID, "started_at": started,
                                    "ended_at": datetime.now(timezone.utc).isoformat(), "git_commit": git_commit(),
                                    "code_sha256": {f: hashlib.sha256(open(f, "rb").read()).hexdigest() for f in code}})
    print(f"Wrote {out}: {len(rows)} settings")


if __name__ == "__main__":
    main()
