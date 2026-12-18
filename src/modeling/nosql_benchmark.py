"""Load exported Parquet into MongoDB and Cassandra using deterministic IDs and benchmark queries."""

import argparse
import hashlib
import json
import os
import statistics
import time
import pyarrow.parquet as pq
from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args
from pymongo import ASCENDING, MongoClient, ReplaceOne


def stable_point_id(mmsi: str, base_date_time: str) -> str:
    return hashlib.sha1(f"{mmsi}|{base_date_time}".encode("utf-8")).hexdigest()


def stable_event_id(mmsi: str, segment_id: str, event_type: str, event_time: str, zone_id: str) -> str:
    return hashlib.sha1(f"{mmsi}|{segment_id}|{event_type}|{event_time}|{zone_id}".encode("utf-8")).hexdigest()


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def _hash_pairs(pairs: list[tuple]) -> str:
    h = hashlib.sha1()
    for p in pairs:
        h.update(("|".join(str(x) for x in p) + "\n").encode("utf-8"))
    return h.hexdigest()


def prepare_records(parquet_dir: str) -> tuple[list[dict], list[dict], float]:
    t0 = time.perf_counter()
    clean_df = pq.read_table(os.path.join(parquet_dir, "ais_clean")).to_pandas()
    events_df = pq.read_table(os.path.join(parquet_dir, "events")).to_pandas()

    points = []
    for row in clean_df[["mmsi", "base_date_time", "event_date", "latitude", "longitude", "sog", "zone_id"]].to_dict("records"):
        row["_id"] = stable_point_id(str(row["mmsi"]), str(row["base_date_time"]))
        row["mmsi"] = str(row["mmsi"])
        row["event_date"] = str(row["event_date"])
        points.append(row)

    events = []
    for row in events_df[["mmsi", "segment_id", "event_type", "zone_id", "event_time", "event_date", "latitude", "longitude", "sog"]].to_dict("records"):
        row["event_time"] = str(row["event_time"])
        row["event_date"] = str(row["event_date"])
        row["mmsi"] = str(row["mmsi"])
        row["_id"] = stable_event_id(row["mmsi"], str(row["segment_id"]), str(row["event_type"]), row["event_time"], str(row["zone_id"]))
        events.append(row)

    return points, events, round(time.perf_counter() - t0, 3)


def benchmark_mongodb(cfg: dict, points: list[dict], events: list[dict], workload: dict) -> dict:
    ncfg = cfg["nosql"]
    client = MongoClient(ncfg["mongo_uri"])
    db = client[ncfg["mongo_db"]]

    t0 = time.perf_counter()
    db.ais_clean.create_index([("mmsi", ASCENDING), ("event_date", ASCENDING), ("base_date_time", ASCENDING)])
    db.events.create_index([("zone_id", ASCENDING), ("event_date", ASCENDING), ("event_time", ASCENDING)])

    batch_size = 5000
    for i in range(0, len(points), batch_size):
        ops = [ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in points[i : i + batch_size]]
        if ops:
            db.ais_clean.bulk_write(ops, ordered=False)
    for i in range(0, len(events), batch_size):
        ops = [ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in events[i : i + batch_size]]
        if ops:
            db.events.bulk_write(ops, ordered=False)
    load_sec = round(time.perf_counter() - t0, 3)

    stats_pts = db.command("collStats", "ais_clean")
    stats_ev = db.command("collStats", "events")
    storage_mb = round((stats_pts.get("storageSize", 0) + stats_ev.get("storageSize", 0)) / (1024 * 1024), 2)

    q1_lat, q2_lat = [], []
    for mmsi, day in workload["q1"][: ncfg["warmup_queries"]]:
        list(db.ais_clean.find({"mmsi": mmsi, "event_date": day}).sort("base_date_time", ASCENDING))
    for zone_id, day in workload["q2"][: ncfg["warmup_queries"]]:
        list(db.events.find({"zone_id": zone_id, "event_date": day}).sort("event_time", ASCENDING))

    q1_counts = []
    for mmsi, day in workload["q1"]:
        tq = time.perf_counter()
        docs = list(db.ais_clean.find({"mmsi": mmsi, "event_date": day}, {"mmsi": 1, "base_date_time": 1}).sort("base_date_time", ASCENDING))
        q1_lat.append((time.perf_counter() - tq) * 1000.0)
        q1_counts.append(len(docs))

    q2_counts = []
    for zone_id, day in workload["q2"]:
        tq = time.perf_counter()
        docs = list(db.events.find({"zone_id": zone_id, "event_date": day}, {"mmsi": 1, "event_time": 1}).sort("event_time", ASCENDING))
        q2_lat.append((time.perf_counter() - tq) * 1000.0)
        q2_counts.append(len(docs))

    client.close()
    return {
        "engine": "mongodb_7_0_37",
        "load_sec": load_sec,
        "storage_mb": storage_mb,
        "q1_median_ms": round(statistics.median(q1_lat), 2),
        "q1_p95_ms": round(_percentile(q1_lat, 95), 2),
        "q2_median_ms": round(statistics.median(q2_lat), 2),
        "q2_p95_ms": round(_percentile(q2_lat, 95), 2),
        "q1_counts": q1_counts,
        "q2_counts": q2_counts,
    }


def benchmark_cassandra(cfg: dict, points: list[dict], events: list[dict], workload: dict) -> dict:
    ncfg = cfg["nosql"]
    cluster = Cluster([ncfg["cassandra_host"]], port=ncfg["cassandra_port"])
    session = cluster.connect()
    ks = ncfg["cassandra_keyspace"]

    session.execute(
        f"CREATE KEYSPACE IF NOT EXISTS {ks} WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': 1}}"
    )
    session.set_keyspace(ks)
    session.execute(
        """
        CREATE TABLE IF NOT EXISTS ais_points_by_mmsi_day (
            mmsi text,
            event_date text,
            base_date_time text,
            point_id text,
            latitude double,
            longitude double,
            sog double,
            zone_id text,
            PRIMARY KEY ((mmsi, event_date), base_date_time, point_id)
        ) WITH CLUSTERING ORDER BY (base_date_time ASC, point_id ASC)
        """
    )
    session.execute(
        """
        CREATE TABLE IF NOT EXISTS events_by_zone_day (
            zone_id text,
            event_date text,
            event_time text,
            event_id text,
            mmsi text,
            segment_id text,
            event_type text,
            PRIMARY KEY ((zone_id, event_date), event_time, event_id)
        ) WITH CLUSTERING ORDER BY (event_time ASC, event_id ASC)
        """
    )

    ins_pt = session.prepare(
        "INSERT INTO ais_points_by_mmsi_day (mmsi, event_date, base_date_time, point_id, latitude, longitude, sog, zone_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
    )
    ins_ev = session.prepare(
        "INSERT INTO events_by_zone_day (zone_id, event_date, event_time, event_id, mmsi, segment_id, event_type) VALUES (?, ?, ?, ?, ?, ?, ?)"
    )

    t0 = time.perf_counter()
    pt_args = [
        (p["mmsi"], p["event_date"], str(p["base_date_time"]), p["_id"], float(p["latitude"]), float(p["longitude"]), float(p["sog"]) if p["sog"] is not None else None, str(p["zone_id"]))
        for p in points
    ]
    ev_args = [
        (str(e["zone_id"]), e["event_date"], e["event_time"], e["_id"], e["mmsi"], str(e["segment_id"]), str(e["event_type"]))
        for e in events
    ]
    if pt_args:
        for i in range(0, len(pt_args), 50000):
            execute_concurrent_with_args(session, ins_pt, pt_args[i : i + 50000], concurrency=32)
    del pt_args
    if ev_args:
        execute_concurrent_with_args(session, ins_ev, ev_args, concurrency=32)
    del ev_args
    load_sec = round(time.perf_counter() - t0, 3)

    q1_stmt = session.prepare("SELECT mmsi, base_date_time FROM ais_points_by_mmsi_day WHERE mmsi = ? AND event_date = ?")
    q2_stmt = session.prepare("SELECT mmsi, event_time FROM events_by_zone_day WHERE zone_id = ? AND event_date = ?")

    for mmsi, day in workload["q1"][: ncfg["warmup_queries"]]:
        list(session.execute(q1_stmt, (mmsi, day)))
    for zone_id, day in workload["q2"][: ncfg["warmup_queries"]]:
        list(session.execute(q2_stmt, (zone_id, day)))

    q1_lat, q1_counts = [], []
    for mmsi, day in workload["q1"]:
        tq = time.perf_counter()
        rows = list(session.execute(q1_stmt, (mmsi, day)))
        q1_lat.append((time.perf_counter() - tq) * 1000.0)
        q1_counts.append(len(rows))

    q2_lat, q2_counts = [], []
    for zone_id, day in workload["q2"]:
        tq = time.perf_counter()
        rows = list(session.execute(q2_stmt, (zone_id, day)))
        q2_lat.append((time.perf_counter() - tq) * 1000.0)
        q2_counts.append(len(rows))

    cluster.shutdown()
    return {
        "engine": "cassandra_4_1_12",
        "load_sec": load_sec,
        "storage_mb": "chua_do_nodetool",
        "q1_median_ms": round(statistics.median(q1_lat), 2),
        "q1_p95_ms": round(_percentile(q1_lat, 95), 2),
        "q2_median_ms": round(statistics.median(q2_lat), 2),
        "q2_p95_ms": round(_percentile(q2_lat, 95), 2),
        "q1_counts": q1_counts,
        "q2_counts": q2_counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark MongoDB and Cassandra against Parquet workload")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--parquet-dir", default="data/interim/parquet_export")
    parser.add_argument("--workload", default="data/simulation/nosql_workload.json")
    parser.add_argument("--out", default="data/simulation/nosql_benchmarks/nosql_comparison.json")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(args.workload, "r", encoding="utf-8") as fh:
        workload = json.load(fh)

    points, events, prep_sec = prepare_records(args.parquet_dir)
    mongo_res = benchmark_mongodb(cfg, points, events, workload)
    cass_res = benchmark_cassandra(cfg, points, events, workload)

    equivalence = {
        "q1_counts_match": mongo_res["q1_counts"] == cass_res["q1_counts"],
        "q2_counts_match": mongo_res["q2_counts"] == cass_res["q2_counts"],
    }

    output = {
        "prep_sec": prep_sec,
        "point_count": len(points),
        "event_count": len(events),
        "equivalence": equivalence,
        "mongodb": mongo_res,
        "cassandra": cass_res,
    }

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(output, fh, indent=2)
    print(json.dumps({"prep_sec": prep_sec, "equivalence": equivalence}, indent=2))


if __name__ == "__main__":
    main()
