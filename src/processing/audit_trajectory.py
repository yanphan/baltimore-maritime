"""Audit one real vessel trajectory by comparing raw AIS points against Spark clean points and events."""

import argparse
import csv
import io
import json
import os
import pyarrow.parquet as pq
import zstandard as zstd


def audit_vessel(raw_zst_path: str, clean_parquet_dir: str, events_parquet_dir: str, mmsi: str | None = None) -> dict:
    events_tbl = pq.read_table(events_parquet_dir).to_pandas()
    if mmsi is None:
        if events_tbl.empty:
            raise ValueError("Events Parquet is empty; cannot pick a vessel.")
        mmsi = str(events_tbl["mmsi"].value_counts().index[0])

    clean_tbl = pq.read_table(clean_parquet_dir, filters=[("mmsi", "=", mmsi)]).to_pandas()
    vessel_events = events_tbl[events_tbl["mmsi"] == mmsi].sort_values("event_time")

    raw_points = []
    dctx = zstd.ZstdDecompressor()
    with open(raw_zst_path, "rb") as fin:
        with dctx.stream_reader(fin) as reader:
            text = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
            for row in csv.DictReader(text):
                if row["mmsi"] == mmsi:
                    raw_points.append(
                        {
                            "base_date_time": row["base_date_time"],
                            "latitude": float(row["latitude"]),
                            "longitude": float(row["longitude"]),
                            "sog": float(row["sog"]) if row["sog"] else None,
                        }
                    )

    return {
        "mmsi": mmsi,
        "raw_point_count": len(raw_points),
        "clean_point_count": len(clean_tbl),
        "event_count": len(vessel_events),
        "raw_points": raw_points[:200],
        "clean_points": clean_tbl[["base_date_time", "latitude", "longitude", "sog", "zone_id"]]
        .sort_values("base_date_time")
        .to_dict(orient="records"),
        "events": vessel_events[["segment_id", "event_type", "zone_id", "event_time"]]
        .assign(event_time=lambda d: d["event_time"].astype(str))
        .to_dict(orient="records"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit one real vessel trajectory")
    parser.add_argument("--raw-zst", default="data/raw/ais-2024-01-01.csv.zst")
    parser.add_argument("--clean-parquet", default="data/interim/parquet_export/ais_clean")
    parser.add_argument("--events-parquet", default="data/interim/parquet_export/events")
    parser.add_argument("--mmsi", default=None)
    parser.add_argument("--out", default="data/simulation/trajectory_audit.json")
    args = parser.parse_args()

    report = audit_vessel(args.raw_zst, args.clean_parquet, args.events_parquet, args.mmsi)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    print(f"Audited MMSI {report['mmsi']}: raw={report['raw_point_count']}, clean={report['clean_point_count']}, events={report['event_count']}")


if __name__ == "__main__":
    main()
