"""Run the shared queries with one warm Spark session that reads partitioned Parquet from HDFS for every query."""

import argparse
import json
import os

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from src.modeling.query_workload import run_workload, write_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Query HDFS Parquet through a warm Spark session")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--output-subdir", default="31d_e3_compact")
    parser.add_argument("--workload", default="data/simulation/nosql_workload_31d.json")
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args()
    with open(args.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(args.workload, encoding="utf-8") as fh:
        workload = json.load(fh)

    cores = str(cfg["spark"]["executor_cores"])
    spark = (
        SparkSession.builder.appName("AIS_Parquet_Queries")
        .master(cfg["spark"]["master"])
        .config("spark.executor.cores", cores)
        .config("spark.cores.max", cores)  # one executor: each query touches a single day
        .config("spark.executor.memory", cfg["spark"]["executor_memory"])
        .getOrCreate()
    )
    base = f"{cfg['hdfs']['default_fs'].rstrip('/')}{cfg['hdfs']['parquet_dir']}/{args.output_subdir}"
    clean, events = spark.read.parquet(f"{base}/ais_clean"), spark.read.parquet(f"{base}/events")

    def q1(mmsi: str, day: str) -> list[tuple]:
        df = clean.filter((F.col("event_date") == day) & (F.col("mmsi") == mmsi)).orderBy("base_date_time")
        return [tuple(r) for r in df.select("mmsi", "base_date_time", "latitude", "longitude").collect()]

    def q2(zone: str, day: str) -> list[tuple]:
        df = events.filter((F.col("event_date") == day) & (F.col("zone_id") == zone)).orderBy("event_time")
        return [tuple(r) for r in df.select("mmsi", "segment_id", "event_type", F.col("event_time").cast("string")).collect()]

    result = run_workload(workload, cfg["nosql"]["warmup_queries"], {"q1": q1, "q2": q2})
    write_json(os.path.join(args.run_dir, "metrics.json"), {"engine": "parquet_spark", "load_sec": None, **result})
    spark.stop()


if __name__ == "__main__":
    main()
