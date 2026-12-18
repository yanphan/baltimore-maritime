"""Build a manifest of the raw AIS .csv.zst files: sizes, data rows, hashes, and an MD5 check against NOAA."""

import argparse
import base64
import glob
import hashlib
import json
import os
import time
import urllib.request

import zstandard as zstd

NOAA_URL = "https://noaaocm.blob.core.windows.net/ais/csv2/csv{year}/{name}"
CHUNK = 1 << 22


def count_rows(stream) -> tuple[int, int, bool]:
    """Return (decompressed bytes, newline count, ends with newline) of a byte stream."""
    size, newlines, last = 0, 0, b""
    while chunk := stream.read(CHUNK):
        size += len(chunk)
        newlines += chunk.count(b"\n")
        last = chunk[-1:]
    return size, newlines, last == b"\n"


def data_rows(newlines: int, ends_with_newline: bool) -> int:
    """Rows excluding the header line; a last line without trailing newline still counts."""
    lines = newlines + (0 if ends_with_newline else 1)
    return max(lines - 1, 0)


def remote_md5(name: str) -> str | None:
    url = NOAA_URL.format(year=name[4:8], name=name)
    req = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(req, timeout=30) as resp:
        md5_b64 = resp.headers.get("Content-MD5")
    return base64.b64decode(md5_b64).hex() if md5_b64 else None


def describe_file(path: str, check_remote: bool) -> dict:
    name = os.path.basename(path)
    t0 = time.perf_counter()
    sha, md5 = hashlib.sha256(), hashlib.md5()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            sha.update(chunk)
            md5.update(chunk)
    t1 = time.perf_counter()
    with open(path, "rb") as fh, zstd.ZstdDecompressor().stream_reader(fh) as reader:
        csv_bytes, newlines, ends_nl = count_rows(reader)
    t2 = time.perf_counter()
    entry = {
        "file": name,
        "date": name[4:14],
        "source_url": NOAA_URL.format(year=name[4:8], name=name),
        "zst_bytes": os.path.getsize(path),
        "csv_bytes": csv_bytes,
        "data_rows": data_rows(newlines, ends_nl),
        "sha256": sha.hexdigest(),
        "md5": md5.hexdigest(),
        "remote_md5": None,
        "md5_matches_remote": None,
        "hash_sec": round(t1 - t0, 3),
        "decompress_count_sec": round(t2 - t1, 3),
    }
    if check_remote:
        entry["remote_md5"] = remote_md5(name)
        entry["md5_matches_remote"] = entry["remote_md5"] == entry["md5"] if entry["remote_md5"] else None
    return entry


def main() -> None:
    parser = argparse.ArgumentParser(description="Build manifest for raw AIS files")
    parser.add_argument("--raw-dir", default="data/raw")
    parser.add_argument("--out", default="data/simulation/quality/raw_manifest.json")
    parser.add_argument("--check-remote", action="store_true", help="Compare MD5 with NOAA Content-MD5 (HEAD request)")
    args = parser.parse_args()

    entries = []
    for path in sorted(glob.glob(os.path.join(args.raw_dir, "ais-*.csv.zst"))):
        entry = describe_file(path, args.check_remote)
        entries.append(entry)
        print(f"{entry['file']}: {entry['data_rows']:,} rows, md5 match={entry['md5_matches_remote']}")

    manifest = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "files": entries,
        "total_zst_bytes": sum(e["zst_bytes"] for e in entries),
        "total_csv_bytes": sum(e["csv_bytes"] for e in entries),
        "total_data_rows": sum(e["data_rows"] for e in entries),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
    print(f"Wrote {len(entries)} files to {args.out}")


if __name__ == "__main__":
    main()
