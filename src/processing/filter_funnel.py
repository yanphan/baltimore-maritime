"""Count AIS rows dropped at each ETL filter step, and measure duplicate (mmsi, timestamp) records."""

import argparse
import json
import os

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from src.processing.ais_etl import AIS_SCHEMA, filter_steps, with_event_ts


def first_failed_step(cfg: dict):
    """Name of the first filter a row fails, or 'in_scope'. A NULL condition counts as failed, like DataFrame.filter."""
    expr = None
    for name, _, keep in filter_steps(cfg):
        failed = ~F.coalesce(keep, F.lit(False))
        expr = F.when(failed, name) if expr is None else expr.when(failed, name)
    return expr.otherwise("in_scope")


def duplicate_stats(in_scope) -> dict:
    """Records sharing mmsi and timestamp: how many, and how many disagree on position."""
    groups = in_scope.groupBy("mmsi", "base_date_time").agg(
        F.count("*").alias("n"),
        F.countDistinct("latitude", "longitude").alias("positions"),
        F.countDistinct(F.struct(*AIS_SCHEMA.fieldNames())).alias("distinct_rows"),
        (F.max("latitude") - F.min("latitude")).alias("dlat"),
        (F.max("longitude") - F.min("longitude")).alias("dlon"),
    )
    # Rough planar distance in metres, enough to size the conflict at Baltimore latitudes.
    dist = F.sqrt(F.pow(F.col("dlat") * 111320, 2) + F.pow(F.col("dlon") * 111320 * F.cos(F.radians(F.lit(38.1))), 2))
    row = groups.agg(
        F.count("*").alias("groups"),
        F.sum("n").alias("rows"),
        F.sum(F.col("n") - 1).alias("rows_removed"),
        F.sum((F.col("n") > 1).cast("int")).alias("dup_groups"),
        F.sum(((F.col("n") > 1) & (F.col("distinct_rows") == 1)).cast("int")).alias("identical_groups"),
        F.sum((F.col("positions") > 1).cast("int")).alias("position_conflict_groups"),
        F.max(F.when(F.col("positions") > 1, dist)).alias("max_conflict_m"),
        F.expr("percentile_approx(CASE WHEN positions > 1 THEN sqrt(pow(dlat*111320,2)+pow(dlon*111320*cos(radians(38.1)),2)) END, 0.5)").alias("median_conflict_m"),
    ).first()
    return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in row.asDict().items()}


def main() -> None:
    parser = argparse.ArgumentParser(description="AIS filter funnel and duplicate statistics")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--subset", default="1d")
    parser.add_argument("--manifest", default="data/simulation/quality/raw_manifest.json")
    parser.add_argument("--out-dir", default="data/simulation/quality")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    dates = cfg["dataset"]["subsets"][args.subset]
    base = cfg["hdfs"]["default_fs"].rstrip("/") + cfg["hdfs"]["raw_csv_dir"]
    paths = [f"{base}/date={d}/ais-{d}.csv" for d in dates]

    spark = (
        SparkSession.builder.appName(f"AIS_funnel_{args.subset}")
        .master(cfg["spark"]["master"])
        .config("spark.sql.shuffle.partitions", str(cfg["spark"]["shuffle_partitions"]))
        .config("spark.executor.memory", cfg["spark"]["executor_memory"])
        .getOrCreate()
    )
    tagged = with_event_ts(spark.read.csv(paths, header=True, schema=AIS_SCHEMA)).withColumn("_step", first_failed_step(cfg))

    counts = {r["_step"]: r["count"] for r in tagged.groupBy("_step").count().collect()}
    dup = duplicate_stats(tagged.filter(F.col("_step") == "in_scope"))

    remaining = input_rows = sum(counts.values())
    steps = []
    for name, group, _ in filter_steps(cfg):
        dropped = counts.get(name, 0)
        remaining -= dropped
        steps.append({"step": name, "group": group, "dropped": dropped, "remaining": remaining})
    remaining -= dup["rows_removed"]
    steps.append({"step": "duplicate_mmsi_timestamp", "group": "error", "dropped": dup["rows_removed"], "remaining": remaining})

    manifest_rows = None
    if os.path.exists(args.manifest):
        with open(args.manifest, "r", encoding="utf-8") as fh:
            by_date = {e["date"]: e["data_rows"] for e in json.load(fh)["files"]}
        if all(d in by_date for d in dates):
            manifest_rows = sum(by_date[d] for d in dates)

    result = {
        "subset": args.subset,
        "dates": dates,
        "input_rows": input_rows,
        "manifest_rows": manifest_rows,
        "manifest_matches_spark": None if manifest_rows is None else manifest_rows == input_rows,
        "steps": steps,
        "dropped_error": sum(s["dropped"] for s in steps if s["group"] == "error"),
        "dropped_out_of_scope": sum(s["dropped"] for s in steps if s["group"] == "out_of_scope"),
        "kept_rows": remaining,
        "kept_pct": round(100.0 * remaining / input_rows, 4) if input_rows else None,
        "duplicates": dup,
    }
    os.makedirs(args.out_dir, exist_ok=True)
    out = os.path.join(args.out_dir, f"filter_funnel_{args.subset}.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    print(json.dumps(result, ensure_ascii=False))
    spark.stop()


if __name__ == "__main__":
    main()
