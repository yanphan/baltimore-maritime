"""Load the cleaned AIS Parquet into MongoDB or Cassandra and time the shared queries; DuckDB reads the Parquet directly.

Phases: workload (write the query list), load (fresh database, then timed writes), query (after Cassandra was flushed).
"""

import argparse
import glob
import hashlib
import json
import os
import time
from typing import Iterator

import duckdb
import pyarrow.dataset as ds
from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args
from pymongo import ASCENDING, MongoClient, ReplaceOne

from src.modeling.query_workload import run_workload, sample_workload, write_json

BENCH_DB = "ais_bench"  # dropped before every load; the older ais_baltimore data is left alone
POINT_COLS = ["mmsi", "event_date", "base_date_time", "latitude", "longitude", "sog", "zone_id"]
EVENT_COLS = ["zone_id", "event_date", "event_time", "mmsi", "segment_id", "event_type"]
POINT_KEY = ["mmsi", "base_date_time"]
EVENT_KEY = ["mmsi", "segment_id", "event_type", "event_time", "zone_id"]


def stable_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def batches(parquet_dir: str, table: str, cols: list[str], key: list[str], size: int = 5000) -> Iterator[list[dict]]:
    data = ds.dataset(os.path.join(parquet_dir, table), partitioning=ds.partitioning(flavor="hive"))
    for batch in data.to_batches(columns=cols, batch_size=size):
        rows = batch.to_pylist()
        for r in rows:
            if "event_time" in r:
                r["event_time"] = str(r["event_time"])
            r["_id"] = stable_id(*(str(r[k]) for k in key))
        if rows:
            yield rows


def load_mongodb(cfg: dict, parquet_dir: str) -> dict:
    client = MongoClient(cfg["mongo_uri"])
    client.drop_database(BENCH_DB)
    db = client[BENCH_DB]
    db.points.create_index([("mmsi", ASCENDING), ("event_date", ASCENDING), ("base_date_time", ASCENDING)])
    db.events.create_index([("zone_id", ASCENDING), ("event_date", ASCENDING), ("event_time", ASCENDING)])
    sec = 0.0
    for name, table, cols, key in (("points", "ais_clean", POINT_COLS, POINT_KEY), ("events", "events", EVENT_COLS, EVENT_KEY)):
        for rows in batches(parquet_dir, table, cols, key):
            t0 = time.perf_counter()
            db[name].bulk_write([ReplaceOne({"_id": r["_id"]}, r, upsert=True) for r in rows], ordered=False)
            sec += time.perf_counter() - t0
    client.admin.command("fsync")
    stats = [db.command("collStats", c) for c in ("points", "events")]
    return {"load_sec": round(sec, 3), "rows_loaded": [s["count"] for s in stats],
            "data_bytes": sum(s["storageSize"] for s in stats), "index_bytes": sum(s["totalIndexSize"] for s in stats)}


def load_cassandra(cfg: dict, parquet_dir: str) -> dict:
    cluster = Cluster([cfg["cassandra_host"]], port=cfg["cassandra_port"])
    session = cluster.connect()
    session.default_timeout = 60
    session.execute(f"DROP KEYSPACE IF EXISTS {BENCH_DB}")
    session.execute(f"CREATE KEYSPACE {BENCH_DB} WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': 1}}")
    session.set_keyspace(BENCH_DB)
    session.execute(
        "CREATE TABLE points (mmsi text, event_date text, base_date_time text, id text, latitude double, longitude double, "
        "sog double, zone_id text, PRIMARY KEY ((mmsi, event_date), base_date_time, id))")
    session.execute(
        "CREATE TABLE events (zone_id text, event_date text, event_time text, id text, mmsi text, segment_id text, "
        "event_type text, PRIMARY KEY ((zone_id, event_date), event_time, id))")
    sec, loaded = 0.0, []
    for name, table, cols, key in (("points", "ais_clean", POINT_COLS, POINT_KEY), ("events", "events", EVENT_COLS, EVENT_KEY)):
        stmt = session.prepare(f"INSERT INTO {name} ({', '.join(cols)}, id) VALUES ({', '.join('?' * (len(cols) + 1))})")
        n = 0
        for rows in batches(parquet_dir, table, cols, key):
            args = [(*(r[c] for c in cols), r["_id"]) for r in rows]
            t0 = time.perf_counter()
            execute_concurrent_with_args(session, stmt, args, concurrency=32)  # raises on the first failed insert
            sec += time.perf_counter() - t0
            n += len(args)
        loaded.append(n)
    cluster.shutdown()
    return {"load_sec": round(sec, 3), "rows_loaded": loaded}


def cassandra_storage(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        tables = json.load(fh)[BENCH_DB]["tables"]
    return {"data_bytes": sum(int(t["space_used_live"]) for t in tables.values()), "index_bytes": 0,
            "sstables": {k: t["sstable_count"] for k, t in tables.items()}}


def query_mongodb(cfg: dict, run) -> dict:
    db = MongoClient(cfg["mongo_uri"])[BENCH_DB]

    def find(coll: str, where: dict, order: str, cols: list[str]) -> list[tuple]:
        return [tuple(d[c] for c in cols) for d in db[coll].find(where, {"_id": 0, **{c: 1 for c in cols}}).sort(order, ASCENDING)]

    return run({
        "q1": lambda mmsi, day: find("points", {"mmsi": mmsi, "event_date": day}, "base_date_time", ["mmsi", "base_date_time", "latitude", "longitude"]),
        "q2": lambda zone, day: find("events", {"zone_id": zone, "event_date": day}, "event_time", ["mmsi", "segment_id", "event_type", "event_time"]),
    })


def query_cassandra(cfg: dict, run) -> dict:
    cluster = Cluster([cfg["cassandra_host"]], port=cfg["cassandra_port"])
    session = cluster.connect(BENCH_DB)
    s1 = session.prepare("SELECT mmsi, base_date_time, latitude, longitude FROM points WHERE mmsi = ? AND event_date = ?")
    s2 = session.prepare("SELECT mmsi, segment_id, event_type, event_time FROM events WHERE zone_id = ? AND event_date = ?")
    result = run({"q1": lambda *k: [tuple(r) for r in session.execute(s1, k)], "q2": lambda *k: [tuple(r) for r in session.execute(s2, k)]})
    cluster.shutdown()
    return result


def parquet_sql(parquet_dir: str, table: str) -> str:
    return f"read_parquet('{parquet_dir}/{table}/*/*.parquet', hive_partitioning = true)"


def query_duckdb(parquet_dir: str, run) -> dict:
    con = duckdb.connect()
    q1 = f"SELECT mmsi, base_date_time, latitude, longitude FROM {parquet_sql(parquet_dir, 'ais_clean')} WHERE mmsi = ? AND event_date = ?::DATE ORDER BY base_date_time"
    q2 = f"SELECT mmsi, segment_id, event_type, event_time::VARCHAR FROM {parquet_sql(parquet_dir, 'events')} WHERE zone_id = ? AND event_date = ?::DATE ORDER BY event_time"
    result = run({"q1": lambda *k: con.execute(q1, k).fetchall(), "q2": lambda *k: con.execute(q2, k).fetchall()})
    files = [f for t in ("ais_clean", "events") for f in glob.glob(f"{parquet_dir}/{t}/*/*.parquet")]
    return {"load_sec": None, "data_bytes": sum(map(os.path.getsize, files)), "index_bytes": 0, **result}


def main() -> None:
    parser = argparse.ArgumentParser(description="NoSQL versus Parquet on the same two queries")
    parser.add_argument("phase", choices=["workload", "load", "query"])
    parser.add_argument("--engine", choices=["mongodb", "cassandra", "parquet_duckdb"])
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--parquet-dir", default="/work/parquet_31d")
    parser.add_argument("--workload", default="data/simulation/nosql_workload_31d.json")
    parser.add_argument("--run-dir")
    args = parser.parse_args()
    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)["nosql"]

    if args.phase == "workload":
        keys = [duckdb.sql(f"SELECT DISTINCT {c}, event_date::VARCHAR FROM {parquet_sql(args.parquet_dir, t)}").fetchall()
                for c, t in (("mmsi", "ais_clean"), ("zone_id", "events"))]
        write_json(args.workload, sample_workload(*keys, cfg["num_queries"], cfg["seed"]))
        return

    load_path = os.path.join(args.run_dir, "load.json")
    if args.phase == "load":
        write_json(load_path, {"mongodb": load_mongodb, "cassandra": load_cassandra}[args.engine](cfg, args.parquet_dir))
        return

    with open(args.workload, encoding="utf-8") as fh:
        workload = json.load(fh)

    def run(queries: dict) -> dict:
        return run_workload(workload, cfg["warmup_queries"], queries)

    if args.engine == "parquet_duckdb":
        result = query_duckdb(args.parquet_dir, run)
    else:
        with open(load_path, encoding="utf-8") as fh:
            result = json.load(fh)
        if args.engine == "cassandra":
            result.update(cassandra_storage(os.path.join(args.run_dir, "tablestats.json")))
        result.update((query_mongodb if args.engine == "mongodb" else query_cassandra)(cfg, run))
    write_json(os.path.join(args.run_dir, "metrics.json"), {"engine": args.engine, **result})


if __name__ == "__main__":
    main()
