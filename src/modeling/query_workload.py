"""The two benchmark queries shared by every engine: workload sampling, timing and result hashing (stdlib only)."""

import hashlib
import json
import os
import random
import statistics
import time
from typing import Callable

# q1: track of one vessel on one day -> (mmsi, base_date_time, latitude, longitude)
# q2: events of one zone on one day  -> (mmsi, segment_id, event_type, event_time)


def sample_workload(q1_keys: list, q2_keys: list, n: int, seed: int) -> dict:
    """Same keys, n and seed always give the same queries; no query is repeated."""
    rng = random.Random(seed)
    return {"q1": rng.sample(sorted(q1_keys), n), "q2": rng.sample(sorted(q2_keys), n)}


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[round(p / 100 * (len(s) - 1))]


def rows_hash(rows: list[tuple]) -> str:
    """Rows are sorted first because events with the same time have no defined order."""
    return hashlib.sha1("\n".join(sorted("|".join(map(str, r)) for r in rows)).encode("utf-8")).hexdigest()


def run_workload(workload: dict, warmup: int, queries: dict[str, Callable[[str, str], list[tuple]]]) -> dict:
    """Time every query from the call until all rows are in Python; hashing stays outside the clock."""
    out = {}
    for name, fn in queries.items():
        for key in workload[name][:warmup]:
            fn(*key)
        lat, counts, hashes = [], [], []
        for key in workload[name]:
            t0 = time.perf_counter()
            rows = fn(*key)
            lat.append(round((time.perf_counter() - t0) * 1000, 3))
            counts.append(len(rows))
            hashes.append(rows_hash(rows))
        out[name] = {"median_ms": round(statistics.median(lat), 2), "p95_ms": round(percentile(lat, 95), 2),
                     "latency_ms": lat, "row_counts": counts, "row_hashes": hashes}
    return out


def write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)
