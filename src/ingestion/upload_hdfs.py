"""Decompress daily AIS .csv.zst files to a temporary directory and upload to HDFS via WebHDFS."""

import argparse
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
import zstandard as zstd


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _webhdfs_mkdirs(base_url: str, hdfs_path: str) -> None:
    url = f"{base_url}/webhdfs/v1{hdfs_path}?op=MKDIRS"
    req = urllib.request.Request(url, method="PUT")
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def _webhdfs_delete(base_url: str, hdfs_path: str) -> None:
    req = urllib.request.Request(f"{base_url}/webhdfs/v1{hdfs_path}?op=DELETE", method="DELETE")
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()


def _webhdfs_upload(base_url: str, local_path: str, hdfs_path: str) -> None:
    opener = urllib.request.build_opener(_NoRedirectHandler)
    init_url = f"{base_url}/webhdfs/v1{hdfs_path}?op=CREATE&overwrite=true"
    req = urllib.request.Request(init_url, method="PUT")
    try:
        opener.open(req, timeout=30)
        raise RuntimeError(f"Expected 307 redirect from WebHDFS for {hdfs_path}")
    except urllib.error.HTTPError as exc:
        if exc.code != 307:
            raise
        upload_url = exc.headers["Location"]

    file_size = os.path.getsize(local_path)
    with open(local_path, "rb") as fh:
        put_req = urllib.request.Request(
            upload_url,
            data=fh,
            method="PUT",
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Length": str(file_size),
            },
        )
        with urllib.request.urlopen(put_req, timeout=600) as resp:
            if resp.status not in (200, 201):
                raise RuntimeError(f"WebHDFS upload failed ({resp.status}) for {hdfs_path}")


def _extract_sampled_csv(src_zst: str, dst_csv: str, sample_every: int, flt: dict) -> None:
    dctx = zstd.ZstdDecompressor()
    if sample_every <= 1:
        with open(src_zst, "rb") as fin, open(dst_csv, "wb") as fout:
            dctx.copy_stream(fin, fout)
        return
    import io
    with open(src_zst, "rb") as fin, open(dst_csv, "w", encoding="utf-8", newline="") as fout:
        with dctx.stream_reader(fin) as reader:
            text = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
            header = text.readline()
            fout.write(header)
            cols = header.strip().split(",")
            lat_i, lon_i = cols.index("latitude"), cols.index("longitude")
            for idx, line in enumerate(text):
                parts = line.split(",")
                try:
                    lat, lon = float(parts[lat_i]), float(parts[lon_i])
                    in_bbox = flt["lat_min"] <= lat <= flt["lat_max"] and flt["lon_min"] <= lon <= flt["lon_max"]
                except (ValueError, IndexError):
                    in_bbox = False
                if in_bbox or (idx % sample_every == 0):
                    fout.write(line)


def upload_dates(cfg: dict, dates: list[str], hdfs_dir: str | None = None, sample_every: int = 1,
                 measure_only: bool = False) -> list[dict]:
    webhdfs = cfg["hdfs"]["webhdfs_url"].rstrip("/")
    raw_dir = cfg["dataset"]["raw_dir"]
    hdfs_raw = (hdfs_dir or cfg["hdfs"]["raw_csv_dir"]).rstrip("/")

    _webhdfs_mkdirs(webhdfs, hdfs_raw)
    _webhdfs_mkdirs(webhdfs, cfg["hdfs"]["spark_events_dir"])

    timings = []
    for day in dates:
        src_zst = os.path.join(raw_dir, f"ais-{day}.csv.zst")
        if not os.path.exists(src_zst):
            raise FileNotFoundError(f"Missing raw AIS file: {src_zst}")

        hdfs_target = f"{hdfs_raw}/date={day}/ais-{day}.csv"
        _webhdfs_mkdirs(webhdfs, f"{hdfs_raw}/date={day}")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_csv = os.path.join(tmpdir, f"ais-{day}.csv")
            t0 = time.perf_counter()
            _extract_sampled_csv(src_zst, tmp_csv, sample_every, cfg["filter"])
            t1 = time.perf_counter()
            _webhdfs_upload(webhdfs, tmp_csv, hdfs_target)
            t2 = time.perf_counter()
            if measure_only:
                _webhdfs_delete(webhdfs, hdfs_target)
            timings.append({"date": day, "csv_bytes": os.path.getsize(tmp_csv),
                            "decompress_sec": round(t1 - t0, 3), "hdfs_upload_sec": round(t2 - t1, 3)})
            print(f"Uploaded {src_zst} -> {hdfs_target} (decompress {t1 - t0:.1f}s, upload {t2 - t1:.1f}s)")
    return timings


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload decompressed AIS CSV files to HDFS")
    parser.add_argument("--config", default="configs/pipeline.json")
    parser.add_argument("--subset", default="7d")
    parser.add_argument("--dates", nargs="+", help="Explicit YYYY-MM-DD dates")
    parser.add_argument("--hdfs-dir", default=None)
    parser.add_argument("--sample-every", type=int, default=1)
    parser.add_argument("--timing-out", default=None, help="JSON path for per-day decompress/upload seconds")
    parser.add_argument("--measure-only", action="store_true", help="Delete each file after timing; requires --hdfs-dir")
    args = parser.parse_args()
    if args.measure_only and not args.hdfs_dir:
        parser.error("--measure-only deletes what it uploads, so give a scratch --hdfs-dir")

    with open(args.config, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)

    dates = args.dates if args.dates else cfg["dataset"]["subsets"][args.subset]
    timings = upload_dates(cfg, dates, hdfs_dir=args.hdfs_dir, sample_every=args.sample_every,
                           measure_only=args.measure_only)
    if args.timing_out:
        result = {"dates": dates, "sample_every": args.sample_every, "days": timings,
                  "decompress_sec": round(sum(t["decompress_sec"] for t in timings), 3),
                  "hdfs_upload_sec": round(sum(t["hdfs_upload_sec"] for t in timings), 3)}
        os.makedirs(os.path.dirname(args.timing_out), exist_ok=True)
        with open(args.timing_out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)


if __name__ == "__main__":
    main()
