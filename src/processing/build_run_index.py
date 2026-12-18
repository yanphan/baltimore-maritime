"""Rebuild data/simulation/runs/index.csv from every run folder (meta, metrics, output check, resources, event log)."""

import argparse
import csv
import glob
import json
import os
from collections import defaultdict

UNITS = {"B": 1, "KB": 1e3, "MB": 1e6, "GB": 1e9, "KIB": 2**10, "MIB": 2**20, "GIB": 2**30, "TIB": 2**40}

COLUMNS = [
    "run_id", "engine", "subset", "executors", "warmup", "seq_in_batch", "started_at", "ended_at", "exit_code",
    "git_commit", "git_dirty", "config_sha256", "app_id", "input_rows", "clean_rows", "trajectory_rows",
    "event_rows", "duration_sec", "rows_per_sec", "clean_checksum", "events_checksum", "resource_samples",
    "peak_mem_gib", "peak_cpu_perc", "has_eventlog", "has_stdout",
]


def parse_size(text: str) -> float:
    """'1.5GiB' or '1.5GiB / 2GiB' -> bytes of the first value."""
    value = text.split("/")[0].strip()
    num = value.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
    return float(num) * UNITS[value[len(num):].upper()]


PIPELINE_CONTAINERS = ("ais_spark", "ais_namenode", "ais_datanode")


def resource_peaks(path: str, prefixes: tuple = PIPELINE_CONTAINERS) -> tuple[int, float | None, float | None]:
    """Sum the pipeline containers per sample time, then take the maximum over time."""
    if not os.path.exists(path):
        return 0, None, None
    mem, cpu = defaultdict(float), defaultdict(float)
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if not (row["container"] or "").startswith(prefixes):
                continue
            try:
                m, c = parse_size(row["mem_usage"]), float(row["cpu_perc"].rstrip("%"))
            except (ValueError, KeyError, AttributeError):
                continue  # last line may be cut off when the sampler job is stopped mid-write
            mem[row["ts_utc"]] += m
            cpu[row["ts_utc"]] += c
    if not mem:
        return 0, None, None
    return len(mem), round(max(mem.values()) / 2**30, 3), round(max(cpu.values()), 1)


def _load(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def build_row(run_dir: str) -> dict:
    meta = _load(os.path.join(run_dir, "meta.json"))
    metrics = _load(os.path.join(run_dir, "metrics.json"))
    check = _load(os.path.join(run_dir, "output_check.json"))
    samples, peak_mem, peak_cpu = resource_peaks(os.path.join(run_dir, "resources.csv"))
    row = {k: meta.get(k) for k in COLUMNS}
    row.update({k: metrics.get(k) for k in COLUMNS if k in metrics})
    row["run_id"] = os.path.basename(run_dir)
    row["clean_checksum"] = check.get("ais_clean", {}).get("checksum")
    row["events_checksum"] = check.get("events", {}).get("checksum")
    row["resource_samples"] = samples
    row["peak_mem_gib"] = peak_mem
    row["peak_cpu_perc"] = peak_cpu
    row["has_eventlog"] = os.path.exists(os.path.join(run_dir, "eventlog.json"))
    row["has_stdout"] = os.path.exists(os.path.join(run_dir, "stdout.log"))
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the run index CSV")
    parser.add_argument("--runs-dir", default="data/simulation/runs")
    args = parser.parse_args()

    run_dirs = sorted(d for d in glob.glob(os.path.join(args.runs_dir, "*")) if os.path.isdir(d))
    rows = sorted((build_row(d) for d in run_dirs), key=lambda r: (r["started_at"] or "", r["run_id"]))
    out = os.path.join(args.runs_dir, "index.csv")
    with open(out, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        # None is written as an empty cell: not measured, never zero.
        writer.writerows(rows)
    print(f"Wrote {len(rows)} runs to {out}")


if __name__ == "__main__":
    main()
