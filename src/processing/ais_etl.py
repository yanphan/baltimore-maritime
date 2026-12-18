"""PySpark ETL: clean AIS points, extract multi-day trajectories and zone events, write Parquet to HDFS."""

import argparse
import json
import os
import time
from contextlib import contextmanager

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType, IntegerType, StringType, StructField, StructType

AIS_SCHEMA = StructType(
    [
        StructField("mmsi", StringType(), True),
        StructField("base_date_time", StringType(), True),
        StructField("longitude", DoubleType(), True),
        StructField("latitude", DoubleType(), True),
        StructField("sog", DoubleType(), True),
        StructField("cog", DoubleType(), True),
        StructField("heading", IntegerType(), True),
        StructField("vessel_name", StringType(), True),
        StructField("imo", StringType(), True),
        StructField("call_sign", StringType(), True),
        StructField("vessel_type", IntegerType(), True),
        StructField("status", IntegerType(), True),
        StructField("length", DoubleType(), True),
        StructField("width", DoubleType(), True),
        StructField("draft", DoubleType(), True),
        StructField("cargo", IntegerType(), True),
        StructField("transceiver", StringType(), True),
    ]
)


def assign_zone_expr(zones: list[dict]):
    # shortcut: rectangular bounding boxes from config; replace with polygon UDF if harbor geometry requires it
    expr = F.lit("offshore")
    for z in reversed(zones):
        cond = (
            (F.col("latitude") >= z["lat_min"])
            & (F.col("latitude") <= z["lat_max"])
            & (F.col("longitude") >= z["lon_min"])
            & (F.col("longitude") <= z["lon_max"])
        )
        expr = F.when(cond, F.lit(z["zone_id"])).otherwise(expr)
    return expr


def with_event_ts(raw_df: DataFrame) -> DataFrame:
    return raw_df.withColumn("event_ts", F.to_timestamp("base_date_time", "yyyy-MM-dd HH:mm:ss"))


def filter_steps(cfg: dict) -> list[tuple]:
    """Ordered row filters as (name, group, keep_condition). Shared with the funnel job so both count the same rows.

    "error" = bad record, "out_of_scope" = valid record outside the study area or vessel types.
    """
    flt = cfg["filter"]
    return [
        ("missing_mmsi", "error", F.col("mmsi").isNotNull() & (F.length(F.trim("mmsi")) > 0)),
        ("bad_timestamp", "error", F.col("event_ts").isNotNull()),
        ("invalid_coords", "error", F.col("latitude").between(-90.0, 90.0) & F.col("longitude").between(-180.0, 180.0)),
        ("sog_out_of_range", "error", F.col("sog").isNull() | F.col("sog").between(0.0, flt["max_sog_knots"])),
        (
            "outside_bbox",
            "out_of_scope",
            F.col("latitude").between(flt["lat_min"], flt["lat_max"]) & F.col("longitude").between(flt["lon_min"], flt["lon_max"]),
        ),
        ("vessel_type_out_of_scope", "out_of_scope", F.col("vessel_type").between(flt["vessel_type_min"], flt["vessel_type_max"])),
    ]


def build_clean_points(raw_df: DataFrame, cfg: dict) -> DataFrame:
    df = with_event_ts(raw_df)
    for _, _, keep in filter_steps(cfg):
        df = df.filter(keep)
    # Keep one record per (mmsi, timestamp): the first in column order, NULLs last. dropDuplicates would keep an
    # arbitrary record when positions differ, so output could change between runs.
    w_dup = Window.partitionBy("mmsi", "base_date_time").orderBy(*[F.col(c).asc_nulls_last() for c in AIS_SCHEMA.fieldNames()])
    return (
        df.withColumn("_rn", F.row_number().over(w_dup))
        .filter(F.col("_rn") == 1)
        .drop("_rn")
        .withColumn("event_date", F.to_date("event_ts").cast("string"))
        .withColumn("zone_id", assign_zone_expr(cfg["zones"]))
    )


def build_stop_events(points: DataFrame, min_stop_minutes: float) -> DataFrame:
    """One event per run of consecutive low-speed points lasting at least min_stop_minutes within a segment.

    These are stops inferred from AIS speed only; they are not confirmed moorings or anchorings.
    Duration runs from the first to the last low-speed point of the run.
    """
    w_seg = Window.partitionBy("segment_id").orderBy("event_ts")
    change = F.when(F.col("prev_stopped").isNull() | (F.col("is_stopped") != F.col("prev_stopped")), 1).otherwise(0)
    return (
        points.withColumn("stop_change", change)
        .withColumn("stop_run", F.sum("stop_change").over(w_seg))
        .filter(F.col("is_stopped") == 1)
        .groupBy("mmsi", "segment_id", "stop_run")
        .agg(
            F.min("event_ts").alias("stop_start"),
            F.max("event_ts").alias("stop_end"),
            F.min_by("zone_id", "event_ts").alias("zone_id"),
            F.min_by("event_date", "event_ts").alias("event_date"),
            F.min_by("latitude", "event_ts").alias("latitude"),
            F.min_by("longitude", "event_ts").alias("longitude"),
            F.avg("sog").alias("sog"),
        )
        .withColumn("stop_minutes", (F.unix_timestamp("stop_end") - F.unix_timestamp("stop_start")) / 60.0)
        .filter(F.col("stop_minutes") >= min_stop_minutes)
        .select(
            "mmsi",
            "segment_id",
            F.lit("stop").alias("event_type"),
            "zone_id",
            F.col("stop_start").alias("event_time"),
            "event_date",
            "latitude",
            "longitude",
            "sog",
            "stop_start",
            "stop_end",
            "stop_minutes",
        )
    )


def build_trajectories_and_events(clean_df: DataFrame, cfg: dict) -> tuple[DataFrame, DataFrame]:
    traj_cfg = cfg["trajectory"]
    w = Window.partitionBy("mmsi").orderBy("event_ts")

    sequenced = (
        clean_df.withColumn("prev_ts", F.lag("event_ts").over(w))
        .withColumn("prev_zone", F.lag("zone_id").over(w))
        .withColumn(
            "gap_sec",
            F.when(F.col("prev_ts").isNotNull(), F.unix_timestamp("event_ts") - F.unix_timestamp("prev_ts")).otherwise(0),
        )
        .withColumn("is_new_seg", F.when((F.col("prev_ts").isNull()) | (F.col("gap_sec") > traj_cfg["gap_minutes"] * 60), 1).otherwise(0))
        .withColumn("segment_seq", F.sum("is_new_seg").over(w))
        .withColumn("segment_id", F.concat_ws("_", F.col("mmsi"), F.col("segment_seq")))
        .withColumn("is_stopped", F.when(F.col("sog").isNotNull() & (F.col("sog") <= traj_cfg["stop_sog_knots"]), 1).otherwise(0))
    )

    w_seg = Window.partitionBy("segment_id").orderBy("event_ts")
    with_next = sequenced.withColumn("next_zone", F.lead("zone_id").over(w_seg)).withColumn("prev_stopped", F.lag("is_stopped").over(w_seg))

    trajectories = (
        with_next.groupBy("mmsi", "segment_id")
        .agg(
            F.min("event_ts").alias("start_ts"),
            F.max("event_ts").alias("end_ts"),
            F.min("event_date").alias("event_date"),
            F.count("*").alias("point_count"),
            F.first("zone_id").alias("start_zone"),
            F.last("zone_id").alias("end_zone"),
            F.avg("sog").alias("avg_sog"),
            F.max("draft").alias("draft"),
            F.max("length").alias("length"),
            F.sum("is_stopped").alias("stopped_points"),
        )
        .withColumn("duration_minutes", (F.unix_timestamp("end_ts") - F.unix_timestamp("start_ts")) / 60.0)
        .withColumn(
            "next_zone_status",
            F.when(F.col("end_zone") == "offshore", F.lit("chua_xac_dinh")).otherwise(F.col("end_zone")),
        )
    )

    enter_events = with_next.filter(
        (F.col("is_new_seg") == 1) | (F.col("zone_id") != F.col("prev_zone"))
    ).select(
        F.col("mmsi"),
        F.col("segment_id"),
        F.lit("enter_zone").alias("event_type"),
        F.col("zone_id"),
        F.col("event_ts").alias("event_time"),
        F.col("event_date"),
        F.col("latitude"),
        F.col("longitude"),
        F.col("sog"),
    )

    leave_events = with_next.filter(
        F.col("next_zone").isNotNull() & (F.col("zone_id") != F.col("next_zone"))
    ).select(
        F.col("mmsi"),
        F.col("segment_id"),
        F.lit("leave_zone").alias("event_type"),
        F.col("zone_id"),
        F.col("event_ts").alias("event_time"),
        F.col("event_date"),
        F.col("latitude"),
        F.col("longitude"),
        F.col("sog"),
    )

    stop_events = build_stop_events(with_next, traj_cfg["min_stop_minutes"])

    # stop_start/stop_end/stop_minutes are NULL for enter_zone and leave_zone events.
    events = enter_events.unionByName(leave_events).unionByName(stop_events, allowMissingColumns=True)
    return trajectories, events


CHECK_COLUMNS = {
    "ais_clean": ["mmsi", "base_date_time", "latitude", "longitude"],
    "trajectories": ["segment_id", "start_ts", "end_ts", "point_count"],
    "events": ["mmsi", "segment_id", "event_type", "zone_id", "event_time"],
}


def output_check(spark: SparkSession, out_base: str) -> dict:
    """Row count plus an order-independent checksum (sum of xxhash64) for each written table."""
    result = {}
    for table, cols in CHECK_COLUMNS.items():
        df = spark.read.parquet(f"{out_base}/{table}")
        row = df.agg(F.count("*").alias("rows"), F.sum(F.xxhash64(*cols).cast("decimal(38,0)")).alias("h")).first()
        result[table] = {"rows": row["rows"], "checksum": str(row["h"]), "columns": cols}
    by_type = spark.read.parquet(f"{out_base}/events").groupBy("event_type").count().collect()
    result["events"]["by_type"] = {r["event_type"]: r["count"] for r in by_type}
    return result


def manifest_row_count(manifest: dict, hdfs_bytes: dict[str, int]) -> int:
    """Input rows from the verified raw manifest. A size mismatch means HDFS holds a different file, so stop."""
    files = {e["date"]: e for e in manifest["files"]}
    for day, size in hdfs_bytes.items():
        if day not in files or files[day]["csv_bytes"] != size:
            raise ValueError(f"{day}: HDFS file size {size} does not match the raw manifest")
    return sum(files[day]["data_rows"] for day in hdfs_bytes)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Spark AIS ETL and record benchmark metrics")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--subset", default="1d")
    parser.add_argument("--dates", nargs="+")
    parser.add_argument("--hdfs-input-dir", default=None)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--executors", type=int, default=1)
    parser.add_argument("--warmup", action="store_true")
    parser.add_argument("--output-subdir", default="latest")
    # Each variant adds to the previous one: manifest skips the CSV scan that only counts rows; compact also keeps
    # trajectories and events cached and writes one Parquet file per day instead of one per task and day.
    parser.add_argument("--variant", choices=["baseline", "manifest", "compact"], default="baseline")
    parser.add_argument("--manifest", default="data/simulation/quality/raw_manifest.json")
    parser.add_argument("--runs-dir", default="data/simulation/runs")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)

    dates = args.dates if args.dates else cfg["dataset"]["subsets"][args.subset]
    hdfs_base = cfg["hdfs"]["default_fs"].rstrip("/")
    raw_dir = (args.hdfs_input_dir or cfg["hdfs"]["raw_csv_dir"]).rstrip("/")
    input_paths = [f"{hdfs_base}{raw_dir}/date={d}/ais-{d}.csv" for d in dates]
    out_base = f"{hdfs_base}{cfg['hdfs']['parquet_dir']}/{args.output_subdir}"

    spark_cfg = cfg["spark"]
    t_init = time.perf_counter()
    spark = (
        SparkSession.builder.appName(f"AIS_ETL_{args.run_id}")
        .master(spark_cfg["master"])
        .config("spark.executor.instances", str(args.executors))
        .config("spark.executor.cores", str(spark_cfg["executor_cores"]))
        .config("spark.cores.max", str(args.executors * spark_cfg["executor_cores"]))
        .config("spark.executor.memory", spark_cfg["executor_memory"])
        .config("spark.sql.shuffle.partitions", str(spark_cfg["shuffle_partitions"]))
        .config("spark.eventLog.enabled", "true")
        .config("spark.eventLog.dir", f"{hdfs_base}{cfg['hdfs']['spark_events_dir']}")
        .getOrCreate()
    )

    sc = spark.sparkContext
    app_id = sc.applicationId

    spark_init_sec = round(time.perf_counter() - t_init, 3)
    steps_sec = {}

    @contextmanager
    def step(name: str):
        # The description lands in the event log, so each Spark stage can be traced back to its step.
        sc.setJobDescription(name)
        ts = time.perf_counter()
        yield
        steps_sec[name] = round(time.perf_counter() - ts, 3)

    # Steps wrap the existing actions only; no extra Spark action is added for timing.
    t0 = time.perf_counter()
    with step("count_input"):
        raw_df = spark.read.csv(input_paths, header=True, schema=AIS_SCHEMA)
        if args.variant == "baseline":
            input_rows = raw_df.count()
        else:
            hdfs_bytes = {}
            for day, path in zip(dates, input_paths):
                jpath = sc._jvm.org.apache.hadoop.fs.Path(path)
                hdfs_bytes[day] = jpath.getFileSystem(sc._jsc.hadoopConfiguration()).getFileStatus(jpath).getLen()
            with open(args.manifest, "r", encoding="utf-8") as fh:
                input_rows = manifest_row_count(json.load(fh), hdfs_bytes)

    with step("read_filter_dedup"):
        clean_df = build_clean_points(raw_df, cfg).cache()
        clean_rows = clean_df.count()

    with step("segment_events"):
        trajectories_df, events_df = build_trajectories_and_events(clean_df, cfg)
        if args.variant == "compact":
            trajectories_df, events_df = trajectories_df.cache(), events_df.cache()
        traj_rows = trajectories_df.count()
        event_rows = events_df.count()

    # Unless cached (compact), trajectories and events are computed again here from the cached clean points.
    with step("write_parquet"):
        for table, df in (("ais_clean", clean_df), ("trajectories", trajectories_df), ("events", events_df)):
            if args.variant == "compact":
                df = df.repartition("event_date")
            df.write.mode("overwrite").partitionBy("event_date").parquet(f"{out_base}/{table}")
    duration_sec = time.perf_counter() - t0
    sc.setJobDescription("output_check")
    executors_active = max(0, int(sc._jsc.sc().getExecutorMemoryStatus().size()) - 1)

    result = {
        "run_id": args.run_id,
        "warmup": args.warmup,
        "variant": args.variant,
        "app_id": app_id,
        "dates": dates,
        "executors_requested": args.executors,
        "executors_active": executors_active,
        "executor_cores": spark_cfg["executor_cores"],
        "executor_memory": spark_cfg["executor_memory"],
        "total_cores": args.executors * spark_cfg["executor_cores"],
        "host_info": spark_cfg["host_info"],
        "input_rows": input_rows,
        "clean_rows": clean_rows,
        "trajectory_rows": traj_rows,
        "event_rows": event_rows,
        "spark_init_sec": spark_init_sec,
        "steps_sec": steps_sec,
        "duration_sec": round(duration_sec, 3),
        "rows_per_sec": round(input_rows / duration_sec, 2) if duration_sec > 0 else 0.0,
        "output_path": out_base,
    }

    run_dir = os.path.join(args.runs_dir, args.run_id)
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    print(json.dumps(result, ensure_ascii=False))

    # Read back what was written, outside the timed window, so runs can be compared for identical output.
    tc = time.perf_counter()
    check = output_check(spark, out_base)
    check["check_sec"] = round(time.perf_counter() - tc, 3)
    with open(os.path.join(run_dir, "output_check.json"), "w", encoding="utf-8") as fh:
        json.dump(check, fh, indent=2, ensure_ascii=False)
    spark.stop()


if __name__ == "__main__":
    main()
