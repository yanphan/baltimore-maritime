"""Decompress raw AIS files into a local folder for the single-machine DuckDB runs, checking sizes against the manifest."""

import argparse
import json
import os

from src.ingestion.upload_hdfs import _extract_sampled_csv


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare decompressed CSV files for DuckDB")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--subset", default="31d")
    parser.add_argument("--csv-dir", default="/work/csv")
    parser.add_argument("--manifest", default="data/simulation/quality/raw_manifest.json")
    args = parser.parse_args()
    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(args.manifest, "r", encoding="utf-8") as fh:
        expected = {e["date"]: e["csv_bytes"] for e in json.load(fh)["files"]}
    os.makedirs(args.csv_dir, exist_ok=True)
    for day in cfg["dataset"]["subsets"][args.subset]:
        dst = os.path.join(args.csv_dir, f"ais-{day}.csv")
        if not (os.path.exists(dst) and os.path.getsize(dst) == expected[day]):
            _extract_sampled_csv(os.path.join(cfg["dataset"]["raw_dir"], f"ais-{day}.csv.zst"), dst, 1, cfg["filter"])
        if os.path.getsize(dst) != expected[day]:
            raise RuntimeError(f"{dst}: size differs from manifest")
        print(f"ready {dst}", flush=True)


if __name__ == "__main__":
    main()
