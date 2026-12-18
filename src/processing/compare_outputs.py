"""Check that DuckDB Parquet equals the Spark ETL output: same checksums, and no differing row in any column."""

import argparse
import glob
import json
import os

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType

from src.processing.ais_etl import CHECK_COLUMNS, output_check


def comparable(df, columns):
    # Averages may differ in the last bits because engines add in a different order, so doubles compare at 9 decimals.
    doubles = {f.name for f in df.schema.fields if isinstance(f.dataType, DoubleType)}
    return df.select(*[(F.round(c, 9) if c in doubles else F.col(c).cast("string")).alias(c) for c in columns])


def compare(spark: SparkSession, duck_dir: str, spark_dir: str) -> dict:
    mine, theirs = output_check(spark, duck_dir), output_check(spark, spark_dir)
    differing = {}
    for table in CHECK_COLUMNS:
        a, b = spark.read.parquet(f"{duck_dir}/{table}"), spark.read.parquet(f"{spark_dir}/{table}")
        if set(a.columns) != set(b.columns):
            differing[table] = f"columns differ: {sorted(set(a.columns) ^ set(b.columns))}"
            continue
        cols = sorted(b.columns)
        a, b = comparable(a, cols), comparable(b, cols)
        differing[table] = {"only_duckdb": a.exceptAll(b).count(), "only_spark": b.exceptAll(a).count()}
    mine["compared_with"] = spark_dir
    mine["checksums_match"] = all(mine[t]["checksum"] == theirs[t]["checksum"] for t in CHECK_COLUMNS)
    mine["differing_rows"] = differing
    mine["identical"] = mine["checksums_match"] and all(d == {"only_duckdb": 0, "only_spark": 0} for d in differing.values())
    return mine


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare every unchecked DuckDB run with the Spark output of its subset")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--runs-dir", default="data/simulation/runs")
    parser.add_argument("--spark-subdir", default="{subset}_e3", help="HDFS folder under parquet_dir")
    args = parser.parse_args()
    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    # inferTimestampNTZ off: DuckDB timestamps carry no zone and must hash like Spark's session-zone (UTC) ones.
    spark = (
        SparkSession.builder.appName("compare_outputs").config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.sql.parquet.inferTimestampNTZ.enabled", "false").getOrCreate()
    )
    ok = True
    for meta_path in sorted(glob.glob(os.path.join(args.runs_dir, "*", "meta.json"))):
        run_dir = os.path.dirname(meta_path)
        out_path = os.path.join(run_dir, "output_check.json")
        with open(meta_path, "r", encoding="utf-8-sig") as fh:
            meta = json.load(fh)
        if meta["engine"] != "duckdb" or os.path.exists(out_path):
            continue
        with open(os.path.join(run_dir, "metrics.json"), "r", encoding="utf-8") as fh:
            duck_dir = "file://" + json.load(fh)["output_path"]
        spark_dir = f"{cfg['hdfs']['default_fs'].rstrip('/')}{cfg['hdfs']['parquet_dir']}/{args.spark_subdir.format(subset=meta['subset'])}"
        result = compare(spark, duck_dir, spark_dir)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)
        ok = ok and result["identical"]
        print(f"COMPARE {meta['run_id']} identical={result['identical']} {result['differing_rows']}", flush=True)
    spark.stop()
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
