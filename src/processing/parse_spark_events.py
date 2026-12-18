"""Parse Spark event logs from HDFS /spark-events into stage and executor timeline JSON."""

import argparse
import glob
import json
import os
import urllib.request


def _webhdfs_list(base_url: str, hdfs_dir: str) -> list[str]:
    url = f"{base_url}/webhdfs/v1{hdfs_dir}?op=LISTSTATUS"
    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [f["pathSuffix"] for f in data.get("FileStatuses", {}).get("FileStatus", []) if f["type"] == "FILE"]


def _webhdfs_read_lines(base_url: str, hdfs_path: str) -> list[str]:
    url = f"{base_url}/webhdfs/v1{hdfs_path}?op=OPEN"
    with urllib.request.urlopen(url, timeout=120) as resp:
        return resp.read().decode("utf-8", errors="replace").splitlines()


def parse_event_log_lines(lines: list[str]) -> dict:
    stages = {}
    executor_tasks = {}
    timeline = []
    app_id = None

    for line in lines:
        if not line.strip():
            continue
        ev = json.loads(line)
        etype = ev.get("Event")
        if etype == "SparkListenerApplicationStart":
            app_id = ev.get("App ID")
        elif etype == "SparkListenerStageCompleted":
            info = ev.get("Stage Info", {})
            sid = info.get("Stage ID")
            acc = {a.get("Name"): a.get("Value") for a in info.get("Accumulables", [])}
            stages[sid] = {
                "stage_id": sid,
                "name": info.get("Stage Name"),
                "num_tasks": info.get("Number of Tasks"),
                "duration_ms": (info.get("Completion Time", 0) or 0) - (info.get("Submission Time", 0) or 0),
                "shuffle_read_bytes": acc.get("internal.metrics.shuffle.read.remoteBytesRead", 0)
                + acc.get("internal.metrics.shuffle.read.localBytesRead", 0),
                "shuffle_write_bytes": acc.get("internal.metrics.shuffle.write.bytesWritten", 0),
            }
        elif etype == "SparkListenerTaskEnd":
            tinfo = ev.get("Task Info", {})
            exec_id = str(tinfo.get("Executor ID", "unknown"))
            executor_tasks[exec_id] = executor_tasks.get(exec_id, 0) + 1
            timeline.append(
                {
                    "executor_id": exec_id,
                    "stage_id": ev.get("Stage ID"),
                    "task_id": tinfo.get("Task ID"),
                    "launch_ms": tinfo.get("Launch Time"),
                    "finish_ms": tinfo.get("Finish Time"),
                }
            )

    return {
        "app_id": app_id,
        "stages": list(stages.values()),
        "executor_task_counts": executor_tasks,
        "task_timeline": timeline,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse Spark event logs from HDFS")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--runs-dir", default="data/simulation/runs")
    args = parser.parse_args()

    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)

    webhdfs = cfg["hdfs"]["webhdfs_url"].rstrip("/")
    events_dir = cfg["hdfs"]["spark_events_dir"].rstrip("/")
    files = set(_webhdfs_list(webhdfs, events_dir))

    # Spark names each event log file after its app_id; match it to the run dir whose metrics.json holds that id.
    pending = {}
    for metrics_path in glob.glob(os.path.join(args.runs_dir, "*", "metrics.json")):
        run_dir = os.path.dirname(metrics_path)
        if os.path.exists(os.path.join(run_dir, "eventlog.json")):
            continue
        with open(metrics_path, "r", encoding="utf-8") as fh:
            pending[json.load(fh)["app_id"]] = run_dir

    parsed_index = []
    for app_id, run_dir in sorted(pending.items()):
        if app_id not in files:
            print(f"Event log not found (or still .inprogress) for {app_id}")
            continue
        lines = _webhdfs_read_lines(webhdfs, f"{events_dir}/{app_id}")
        summary = parse_event_log_lines(lines)
        fname = app_id
        out_path = os.path.join(run_dir, "eventlog.json")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
        parsed_index.append({"file": fname, "app_id": summary["app_id"], "stages": len(summary["stages"])})

    print(json.dumps({"parsed_logs": parsed_index}, indent=2))


if __name__ == "__main__":
    main()
