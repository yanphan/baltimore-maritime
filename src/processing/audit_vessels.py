"""Audit a few real vessels: recompute segments, stops and zone changes in plain Python from raw AIS, compare with Spark output."""

import argparse
import json
import os
from datetime import datetime


def _sort_key(values) -> tuple:
    return tuple((v is None, v if v is not None else 0) for v in values)


def recompute(raw_rows: list[dict], cfg: dict) -> dict:
    """Independent re-implementation of the ETL for one vessel. raw_rows are dicts with AIS column names."""
    flt, traj = cfg["filter"], cfg["trajectory"]
    points = {}
    for r in sorted(raw_rows, key=lambda r: _sort_key(r.values())):
        lat, lon, sog, vt = r["latitude"], r["longitude"], r["sog"], r["vessel_type"]
        if lat is None or lon is None or vt is None or not r["base_date_time"]:
            continue
        if not (flt["lat_min"] <= lat <= flt["lat_max"] and flt["lon_min"] <= lon <= flt["lon_max"]):
            continue
        if not flt["vessel_type_min"] <= vt <= flt["vessel_type_max"]:
            continue
        if sog is not None and not 0.0 <= sog <= flt["max_sog_knots"]:
            continue
        points.setdefault(r["base_date_time"], r)

    segments, stops, zone_changes = [], [], 0
    prev_ts = prev_zone = None
    run_start = run_end = None

    def close_run():
        if run_start is not None and (run_end - run_start).total_seconds() / 60 >= traj["min_stop_minutes"]:
            stops.append({"start": str(run_start), "minutes": round((run_end - run_start).total_seconds() / 60, 3)})

    for key in sorted(points):
        p = points[key]
        ts = datetime.strptime(key, "%Y-%m-%d %H:%M:%S")
        zone = next(
            (z["zone_id"] for z in cfg["zones"]
             if z["lat_min"] <= p["latitude"] <= z["lat_max"] and z["lon_min"] <= p["longitude"] <= z["lon_max"]),
            "offshore",
        )
        new_segment = prev_ts is None or (ts - prev_ts).total_seconds() > traj["gap_minutes"] * 60
        if new_segment:
            close_run()
            run_start = run_end = None
            segments.append({"start": str(ts), "end": str(ts), "points": 0})
        elif zone != prev_zone:
            zone_changes += 1
        segments[-1]["end"] = str(ts)
        segments[-1]["points"] += 1
        if p["sog"] is not None and p["sog"] <= traj["stop_sog_knots"]:
            run_start = run_start or ts
            run_end = ts
        else:
            close_run()
            run_start = run_end = None
        prev_ts, prev_zone = ts, zone
    close_run()
    return {"clean_points": len(points), "segments": segments, "stops": stops, "zone_changes": zone_changes}


def main() -> None:
    from pyspark.sql import SparkSession, Window
    from pyspark.sql import functions as F

    from src.processing.ais_etl import AIS_SCHEMA

    parser = argparse.ArgumentParser(description="Audit selected vessels against raw AIS")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--subset", default="31d")
    parser.add_argument("--output-subdir", required=True, help="HDFS folder under parquet_dir written by ais_etl.py")
    parser.add_argument("--out-dir", default="data/simulation/quality")
    args = parser.parse_args()
    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)

    fs = cfg["hdfs"]["default_fs"].rstrip("/")
    out = f"{fs}{cfg['hdfs']['parquet_dir']}/{args.output_subdir}"
    spark = (
        SparkSession.builder.appName("AIS_audit_vessels").master(cfg["spark"]["master"])
        .config("spark.executor.memory", cfg["spark"]["executor_memory"])
        .config("spark.sql.shuffle.partitions", str(cfg["spark"]["shuffle_partitions"])).getOrCreate()
    )
    clean = spark.read.parquet(f"{out}/ais_clean")
    traj = spark.read.parquet(f"{out}/trajectories").cache()
    events = spark.read.parquet(f"{out}/events").cache()

    # One vessel per situation that is easy to get wrong, always the same choice for the same data.
    edge = F.lit(False)
    for z in cfg["zones"]:
        near_lat = F.least(F.abs(F.col("latitude") - z["lat_min"]), F.abs(F.col("latitude") - z["lat_max"])) < 0.002
        near_lon = F.least(F.abs(F.col("longitude") - z["lon_min"]), F.abs(F.col("longitude") - z["lon_max"])) < 0.002
        edge = edge | (near_lat & F.col("longitude").between(z["lon_min"], z["lon_max"])) | (near_lon & F.col("latitude").between(z["lat_min"], z["lat_max"]))
    w = Window.partitionBy("mmsi").orderBy("start_ts")
    candidates = {
        "crosses_midnight": traj.filter((F.to_date("start_ts") != F.to_date("end_ts")) & (F.col("point_count") >= 200)).orderBy(F.desc("avg_sog"), "mmsi"),
        "signal_gap_over_60min": traj.withColumn("prev_points", F.lag("point_count").over(w)).filter(F.col("prev_points").isNotNull()).orderBy(F.desc(F.least("prev_points", "point_count")), "mmsi"),
        "near_zone_boundary": clean.filter(edge).groupBy("mmsi").count().orderBy(F.desc("count"), "mmsi"),
        "longest_stop": events.filter("event_type = 'stop'").orderBy(F.desc("stop_minutes"), "mmsi"),
    }
    picked = {}
    for case, df in candidates.items():
        for r in df.select("mmsi").limit(200).collect():
            if r["mmsi"] not in picked.values():
                picked[case] = r["mmsi"]
                break

    dates = cfg["dataset"]["subsets"][args.subset]
    paths = [f"{fs}{cfg['hdfs']['raw_csv_dir']}/date={d}/ais-{d}.csv" for d in dates]
    raw = spark.read.csv(paths, header=True, schema=AIS_SCHEMA).filter(F.col("mmsi").isin(list(picked.values())))
    raw_by_mmsi = {}
    for r in raw.collect():
        raw_by_mmsi.setdefault(r["mmsi"], []).append(r.asDict())

    report = {"subset": args.subset, "spark_output": out, "vessels": []}
    for case, mmsi in picked.items():
        rows = raw_by_mmsi.get(mmsi, [])
        mine = recompute(rows, cfg)
        ev = events.filter(F.col("mmsi") == mmsi)
        spark_side = {
            "clean_points": clean.filter(F.col("mmsi") == mmsi).count(),
            "segments": [{"start": str(r["start_ts"]), "end": str(r["end_ts"]), "points": r["point_count"]}
                         for r in traj.filter(F.col("mmsi") == mmsi).orderBy("start_ts").collect()],
            "stops": [{"start": str(r["stop_start"]), "minutes": round(r["stop_minutes"], 3)}
                      for r in ev.filter("event_type = 'stop'").orderBy("stop_start").collect()],
            "zone_changes": ev.filter("event_type = 'leave_zone'").count(),
        }
        report["vessels"].append({
            "case": case,
            "mmsi": mmsi,
            "raw_points": len(rows),
            "matches": {k: mine[k] == spark_side[k] for k in mine},
            "recomputed": mine,
            "spark": spark_side,
        })
    report["all_match"] = all(all(v["matches"].values()) for v in report["vessels"])

    os.makedirs(args.out_dir, exist_ok=True)
    path = os.path.join(args.out_dir, f"vessel_audit_{args.subset}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    for v in report["vessels"]:
        s = v["spark"]
        print(f"AUDIT {v['case']} mmsi={v['mmsi']} raw={v['raw_points']} clean={s['clean_points']} segments={len(s['segments'])} stops={len(s['stops'])} zone_changes={s['zone_changes']} matches={v['matches']}")
    print(f"AUDIT all_match={report['all_match']} -> {path}")
    spark.stop()


if __name__ == "__main__":
    main()
