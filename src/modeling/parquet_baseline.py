"""Parquet query baseline using a single warm Spark session on HDFS Parquet."""

import argparse
import hashlib
import json
import os
import random
import statistics
import time
from pyspark.sql import SparkSession
from pyspark.sql import functions as F


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def _hash_rows(rows: list[tuple]) -> str:
    h = hashlib.sha1()
    for r in rows:
        h.update(("|".join(str(x) for x in r) + "\n").encode("utf-8"))
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Parquet query baseline via warm Spark session")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--output-subdir", default="latest")
    parser.add_argument("--workload", default="data/simulation/nosql_workload.json")
    parser.add_argument("--out", default="data/simulation/nosql_benchmarks/parquet_baseline.json")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)

    hdfs_base = cfg["hdfs"]["default_fs"].rstrip("/")
    out_base = f"{hdfs_base}{cfg['hdfs']['parquet_dir']}/{args.output_subdir}"

    spark = (
        SparkSession.builder.appName("AIS_Parquet_Baseline")
        .master(cfg["spark"]["master"])
        .config("spark.executor.instances", "1")
        .config("spark.executor.cores", str(cfg["spark"]["executor_cores"]))
        .config("spark.cores.max", str(cfg["spark"]["executor_cores"]))
        .config("spark.executor.memory", cfg["spark"]["executor_memory"])
        .getOrCreate()
    )

    clean_df = spark.read.parquet(f"{out_base}/ais_clean").cache()
    events_df = spark.read.parquet(f"{out_base}/events").cache()
    clean_df.count()
    events_df.count()

    ncfg = cfg["nosql"]
    rng = random.Random(ncfg["seed"])

    q1_candidates = [
        (str(r["mmsi"]), str(r["event_date"]))
        for r in clean_df.select("mmsi", "event_date").distinct().limit(200).collect()
    ]
    q2_candidates = [
        (str(r["zone_id"]), str(r["event_date"]))
        for r in events_df.select("zone_id", "event_date").distinct().limit(200).collect()
    ]

    q1_params = [rng.choice(q1_candidates) for _ in range(ncfg["num_queries"])]
    q2_params = [rng.choice(q2_candidates) for _ in range(ncfg["num_queries"])]

    os.makedirs(os.path.dirname(args.workload), exist_ok=True)
    with open(args.workload, "w", encoding="utf-8") as fh:
        json.dump({"q1": q1_params, "q2": q2_params}, fh, indent=2)

    def run_q1(mmsi: str, day: str) -> tuple[int, str]:
        rows = (
            clean_df.filter((F.col("mmsi") == mmsi) & (F.col("event_date") == day))
            .orderBy("base_date_time")
            .select("mmsi", "base_date_time", "latitude", "longitude")
            .collect()
        )
        return len(rows), _hash_rows([(r[0], r[1]) for r in rows])

    def run_q2(zone_id: str, day: str) -> tuple[int, str]:
        rows = (
            events_df.filter((F.col("zone_id") == zone_id) & (F.col("event_date") == day))
            .orderBy("event_time")
            .select("mmsi", "segment_id", "event_type", "event_time")
            .collect()
        )
        return len(rows), _hash_rows([(r[0], r[1], r[2], str(r[3])) for r in rows])

    for mmsi, day in q1_params[: ncfg["warmup_queries"]]:
        run_q1(mmsi, day)
    for zone_id, day in q2_params[: ncfg["warmup_queries"]]:
        run_q2(zone_id, day)

    q1_lat_ms, q1_meta = [], []
    for mmsi, day in q1_params:
        t0 = time.perf_counter()
        cnt, h = run_q1(mmsi, day)
        q1_lat_ms.append((time.perf_counter() - t0) * 1000.0)
        q1_meta.append({"mmsi": mmsi, "event_date": day, "count": cnt, "hash": h})

    q2_lat_ms, q2_meta = [], []
    for zone_id, day in q2_params:
        t0 = time.perf_counter()
        cnt, h = run_q2(zone_id, day)
        q2_lat_ms.append((time.perf_counter() - t0) * 1000.0)
        q2_meta.append({"zone_id": zone_id, "event_date": day, "count": cnt, "hash": h})

    result = {
        "engine": "parquet_spark_warm",
        "q1_median_ms": round(statistics.median(q1_lat_ms), 2),
        "q1_p95_ms": round(_percentile(q1_lat_ms, 95), 2),
        "q2_median_ms": round(statistics.median(q2_lat_ms), 2),
        "q2_p95_ms": round(_percentile(q2_lat_ms, 95), 2),
        "q1_expected": q1_meta,
        "q2_expected": q2_meta,
    }

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    print(json.dumps({k: v for k, v in result.items() if not k.endswith("expected")}, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
