"""Draw query latency, load time and size on disk for Parquet, MongoDB and Cassandra into one self-contained HTML file.

Run from the project root: python -m src.visualization.plot_nosql
"""

import glob
import html
import json
import math
import os
import random
import statistics

from src.modeling.query_workload import percentile
from src.visualization.plot_engines import CSS, JS, vi

OUT = "docs/figures/nosql_vs_parquet_ver1.html"
ENGINES = [("mongodb", "MongoDB"), ("cassandra", "Cassandra"), ("parquet_duckdb", "Parquet, DuckDB"), ("parquet_spark", "Parquet, Spark")]
EXTRA_CSS = ".viz-root{--dot:#257de0}@media (prefers-color-scheme:dark){.viz-root{--dot:#338ced}}"
W, L, R, ROW = 560, 120, 80, 56


def load_runs() -> dict[str, list[dict]]:
    runs = {}
    for engine, _ in ENGINES:
        runs[engine] = []
        for path in sorted(glob.glob(f"data/simulation/runs/31d_nosql_{engine}_r*/metrics.json")):
            with open(path, encoding="utf-8") as fh:
                runs[engine].append(json.load(fh))
        assert len(runs[engine]) >= 3, f"need at least 3 runs for {engine}"
    for q in ("q1", "q2"):  # refuse to compare engines that did not return the same rows
        assert len({tuple(m[q]["row_hashes"]) for ms in runs.values() for m in ms}) == 1, f"{q} results differ between runs"
    return runs


def strip(title: str, note: str, q: str, runs: dict) -> str:
    every = [v for ms in runs.values() for m in ms for v in m[q]["latency_ms"]]
    lo, hi = math.log10(min(every)) - 0.05, math.log10(max(every)) + 0.05
    h = ROW * len(ENGINES) + 28

    def px(v: float) -> float:
        return L + (math.log10(v) - lo) / (hi - lo) * (W - L - R)

    out = [f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="{html.escape(title)}">']
    for t in (0.1, 1, 10, 100, 1000, 10000):
        if lo <= math.log10(t) <= hi:
            out.append(f'<line class="grid" x1="{px(t):.1f}" x2="{px(t):.1f}" y1="0" y2="{h - 24}"/><text x="{px(t):.1f}" y="{h - 8}" text-anchor="middle">{t:g} ms</text>'.replace("0.1 ms", "0,1 ms"))
    rng = random.Random(0)  # vertical jitter only, to keep the dots apart
    for i, (engine, name) in enumerate(ENGINES):
        y, lat = i * ROW + ROW / 2, [v for m in runs[engine] for v in m[q]["latency_ms"]]
        med, p95 = statistics.median(lat), percentile(lat, 95)
        out.append(f'<text class="lab" x="{L - 10}" y="{y + 4}" text-anchor="end">{name}</text>')
        out += [f'<circle cx="{px(v):.1f}" cy="{y + rng.uniform(-15, 15):.1f}" r="2.5" fill="var(--dot)" fill-opacity=".35"/>' for v in lat]
        out.append(f'<line x1="{px(med):.1f}" x2="{px(med):.1f}" y1="{y - 21}" y2="{y + 21}" stroke="var(--ink)" stroke-width="2"/>')
        out.append(f'<text class="lab" x="{W - R + 8}" y="{y + 4}">{vi(med)} ms</text>')
        out.append(f'<rect x="{L}" y="{y - ROW / 2}" width="{W - L - R}" height="{ROW}" fill="transparent" tabindex="0" '
                   f'data-tip="{html.escape(f"{name}: trung vị {vi(med)} ms, P95 {vi(p95)} ms, {len(lat)} lần đo")}"/>')
    return f'<section><h2>{html.escape(title)}</h2><p>{html.escape(note)}</p>{"".join(out)}</svg></section>'


def bars(title: str, note: str, values: list[tuple[str, float, str, str]]) -> str:
    top, row = max(v for _, v, _, _ in values), 40
    out = [f'<svg viewBox="0 0 {W} {row * len(values)}" role="img" aria-label="{html.escape(title)}">']
    for i, (name, v, label, tip) in enumerate(values):
        y = i * row + 8
        w = v / top * (W - L - R - 40)
        out.append(f'<text class="lab" x="{L - 10}" y="{y + 16}" text-anchor="end">{name}</text>')
        if v:
            out.append(f'<rect x="{L}" y="{y}" width="{w:.1f}" height="24" rx="3" fill="var(--dot)" tabindex="0" data-tip="{html.escape(tip)}"/>')
        out.append(f'<text class="lab" x="{L + w + 8:.1f}" y="{y + 16}">{label}</text>')
    return f'<section><h2>{html.escape(title)}</h2><p>{html.escape(note)}</p>{"".join(out)}</svg></section>'


def main() -> None:
    runs = load_runs()
    size = lambda m: (m["data_bytes"] + m["index_bytes"]) / 1e6
    load = {e: statistics.median(m["load_sec"] for m in runs[e]) for e in ("mongodb", "cassandra")}
    disk = {e: statistics.median(size(m) for m in runs[e]) for e in ("mongodb", "cassandra", "parquet_duckdb")}
    load_rows = [(n, load.get(e, 0.0), f"{vi(load[e])} s" if e in load else "không cần nạp",
                  f"{n}: các lượt " + "; ".join(vi(m["load_sec"]) for m in runs[e]) + " giây" if e in load else "") for e, n in ENGINES[:2]] + [("Parquet", 0.0, "không cần nạp", "")]
    disk_rows = [(n, disk[e], f"{vi(disk[e])} MB", f"{n}: {vi(disk[e])} MB") for e, n in (*ENGINES[:2], ("parquet_duckdb", "Parquet"))]
    body = ""
    for e, name in ENGINES:
        cells = [vi(load[e]) if e in load else "không cần", vi(disk[e if e in disk else "parquet_duckdb"])]
        for q in ("q1", "q2"):
            lat = [v for m in runs[e] for v in m[q]["latency_ms"]]
            cells += [vi(statistics.median(lat)), vi(percentile(lat, 95))]
        body += f"<tr><td>{name}</td>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    head = "".join(f"<th>{h}</th>" for h in ("Cách lưu và đọc", "Nạp (s)", "Dung lượng (MB)", "Q1 trung vị (ms)", "Q1 P95 (ms)", "Q2 trung vị (ms)", "Q2 P95 (ms)"))
    n_runs, n_q = len(runs["mongodb"]), len(runs["mongodb"][0]["q1"]["latency_ms"])
    page = f"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NoSQL và Parquet trên cùng hai truy vấn</title><style>{CSS}{EXTRA_CSS}</style></head>
<body><div class="viz-root"><div class="wrap"><h1>Parquet đọc bằng DuckDB chỉ chậm hơn NoSQL khoảng 1 ms và không cần nạp</h1>
<p>Dữ liệu 31 ngày: 1.291.343 điểm và 7.903 sự kiện. Mỗi loại có {n_q} truy vấn khác nhau, đo {n_runs} lượt, chạy lần lượt từng truy vấn sau khi làm nóng. Mọi cách đọc trả về cùng các dòng kết quả.</p>
<div class="panels">{strip("Q1: hành trình một tàu trong một ngày", "Mỗi chấm là một truy vấn, vạch là trung vị. Trục log.", "q1", runs)}{strip("Q2: sự kiện của một khu vực trong một ngày", "Mỗi chấm là một truy vấn, vạch là trung vị. Trục log.", "q2", runs)}
{bars("Thời gian nạp", "Chỉ tính thời gian ghi từ một tiến trình Python, trung vị các lượt.", load_rows)}{bars("Dung lượng trên đĩa", "Gồm chỉ mục. Parquet giữ đủ các cột, hai cơ sở dữ liệu chỉ giữ cột cần truy vấn.", disk_rows)}</div>
<h2>Số liệu</h2><div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div></div><div id="tip" role="status"></div></div><script>{JS}</script></body></html>"""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
