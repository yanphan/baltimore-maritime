"""Draw DuckDB versus Spark run time by input rows (log-log) from runs/index.csv into one self-contained HTML file."""

import argparse
import csv
import html
import json
import math
import os
import statistics

SUBSETS = [("1d", 1), ("3d", 3), ("7d", 7), ("31d", 31)]
W, H, L, R, T, B = 560, 400, 52, 128, 16, 48
Y_TICKS = [1, 2, 5, 10, 20, 50, 100, 200, 500]

CSS = """
.viz-root{color-scheme:light;--bg:#fff;--ink:#191919;--ink2:#666;--grid:#e6e6e6;--duck:#257de0;--s1:#f7a984;--s2:#f47230;--s3:#a3410f}
@media (prefers-color-scheme:dark){.viz-root{color-scheme:dark;--bg:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#333;--duck:#338ced;--s1:#8f4420;--s2:#e76624;--s3:#f9b998}}
body{margin:0}.viz-root{background:var(--bg);color:var(--ink);font:14px/1.5 system-ui,sans-serif;padding:24px;box-sizing:border-box;min-height:100vh}
.wrap{max-width:1180px;margin:auto}h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:0 0 4px}p{color:var(--ink2);margin:0 0 12px;max-width:80ch}
.panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:24px;margin:20px 0}svg{width:100%;height:auto;display:block}
text{fill:var(--ink2);font-size:12px}text.lab{fill:var(--ink)}.grid{stroke:var(--grid)}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;color:var(--ink2);font-size:13px;min-height:42px}.legend i{display:inline-block;width:14px;height:3px;margin-right:6px;vertical-align:middle}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:5px 12px;text-align:right;border-bottom:1px solid var(--grid)}th:first-child,td:first-child{text-align:left}
#tip{position:fixed;pointer-events:none;background:var(--bg);color:var(--ink);border:1px solid var(--grid);border-radius:4px;padding:6px 10px;font-size:13px;display:none}
"""
JS = """
const tip=document.getElementById('tip');
document.querySelectorAll('[data-tip]').forEach(e=>{
 const show=(x,y)=>{tip.textContent=e.dataset.tip;tip.style.display='block';tip.style.left=Math.min(x+12,innerWidth-tip.offsetWidth-8)+'px';tip.style.top=(y+12)+'px'};
 e.addEventListener('pointermove',v=>show(v.clientX,v.clientY));
 e.addEventListener('focus',()=>{const b=e.getBoundingClientRect();show(b.right,b.top)});
 for(const n of ['pointerleave','blur'])e.addEventListener(n,()=>tip.style.display='none')});
"""


def vi(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def panel(title: str, note: str, series: list[dict], rows: dict[str, int]) -> str:
    lx = [math.log10(v) for v in rows.values()]
    x0, x1 = min(lx) - 0.08, max(lx) + 0.08
    ly0, ly1 = 0.0, math.log10(500)

    def px(n: float) -> float:
        return L + (math.log10(n) - x0) / (x1 - x0) * (W - L - R)

    def py(s: float) -> float:
        return H - B - (math.log10(s) - ly0) / (ly1 - ly0) * (H - T - B)

    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{html.escape(title)}">']
    for t in Y_TICKS:
        out.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{py(t):.1f}" y2="{py(t):.1f}"/><text x="{L - 8}" y="{py(t) + 4:.1f}" text-anchor="end">{t}</text>')
    for sub, days in SUBSETS:
        out.append(f'<text x="{px(rows[sub]):.1f}" y="{H - B + 18}" text-anchor="middle">{vi(rows[sub] / 1e6)}</text>'
                   f'<text x="{px(rows[sub]):.1f}" y="{H - B + 34}" text-anchor="middle">{days} ngày</text>')
    for s in series:
        med = {sub: statistics.median(v) for sub, v in s["runs"].items()}
        pts = " ".join(f"{px(rows[k]):.1f},{py(v):.1f}" for k, v in med.items())
        out.append(f'<polyline points="{pts}" fill="none" stroke="var({s["color"]})" stroke-width="2"/>')
        for sub, values in s["runs"].items():
            for v in values:
                out.append(f'<circle cx="{px(rows[sub]):.1f}" cy="{py(v):.1f}" r="4" fill="var({s["color"]})" stroke="var(--bg)" stroke-width="1.5"/>')
            tip = f'{s["name"]}, {sub}: trung vị {vi(med[sub])} giây, các lượt ' + "; ".join(vi(v) for v in sorted(values))
            out.append(f'<circle cx="{px(rows[sub]):.1f}" cy="{py(med[sub]):.1f}" r="12" fill="transparent" tabindex="0" data-tip="{html.escape(tip)}"/>')
        if s.get("label"):
            out.append(f'<text class="lab" x="{W - R + 8}" y="{py(med["31d"]) + s.get("dy", 4):.1f}">{html.escape(s["label"])}</text>')
    out.append("</svg>")
    legend = "".join(f'<span><i style="background:var({s["color"]})"></i>{html.escape(s["name"])}</span>' for s in series)
    return f'<section><h2>{html.escape(title)}</h2><p>{html.escape(note)}</p><div class="legend">{legend}</div>{"".join(out)}</section>'


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot DuckDB versus Spark")
    parser.add_argument("--runs-dir", default="data/simulation/runs")
    parser.add_argument("--out", default="docs/figures/duckdb_vs_spark_ver1.html")
    args = parser.parse_args()
    with open(os.path.join(args.runs_dir, "index.csv"), encoding="utf-8", newline="") as fh:
        runs = [r for r in csv.DictReader(fh) if r["warmup"] == "False" and not r["variant"]]
    with open(os.path.join(args.runs_dir, "ingest_31d.json"), encoding="utf-8") as fh:
        ingest_days = json.load(fh)["days"]

    def times(**want) -> dict[str, list[float]]:
        got = {s: [float(r["duration_sec"]) for r in runs if r["subset"] == s and all(r[k] == v for k, v in want.items())] for s, _ in SUBSETS}
        assert all(got.values()), f"missing runs for {want}"
        return got

    rows = {s: int(next(r["input_rows"] for r in runs if r["subset"] == s)) for s, _ in SUBSETS}
    ingest = {s: sum(d["decompress_sec"] + d["hdfs_upload_sec"] for d in ingest_days[:n]) for s, n in SUBSETS}
    spark = {e: times(engine="spark", executors=e) for e in "123"}
    duck_csv, duck_zst = times(engine="duckdb", source="csv"), times(engine="duckdb", source="zst")
    full = {s: [v + ingest[s] for v in spark["3"][s]] for s, _ in SUBSETS}
    med = lambda d, s: statistics.median(d[s])

    etl = panel(
        "Riêng phần ETL: DuckDB nhanh hơn ở cả bốn kích thước", "Dữ liệu CSV đã giải nén sẵn. Mỗi chấm là một lượt đo, đường nối các trung vị.",
        [{"name": "Spark 1 executor", "color": "--s1", "runs": spark["1"], "label": f"Spark 1: {vi(med(spark['1'], '31d'))} s", "dy": -4},
         {"name": "Spark 2 executor", "color": "--s2", "runs": spark["2"], "label": f"Spark 2: {vi(med(spark['2'], '31d'))} s", "dy": 1},
         {"name": "Spark 3 executor", "color": "--s3", "runs": spark["3"], "label": f"Spark 3: {vi(med(spark['3'], '31d'))} s", "dy": 17},
         {"name": "DuckDB, 6 luồng", "color": "--duck", "runs": duck_csv, "label": f"DuckDB: {vi(med(duck_csv, '31d'))} s"}], rows)
    whole = panel(
        "Toàn quy trình từ tệp nén: nạp HDFS làm Spark chậm thêm", "Spark gồm giải nén, nạp HDFS (đo một lượt) và ETL. DuckDB đọc thẳng tệp .csv.zst.",
        [{"name": "Spark 3 executor, cả giải nén và nạp HDFS", "color": "--s3", "runs": full, "label": f"Spark 3: {vi(med(full, '31d'))} s"},
         {"name": "DuckDB, 6 luồng, đọc tệp nén", "color": "--duck", "runs": duck_zst, "label": f"DuckDB: {vi(med(duck_zst, '31d'))} s"}], rows)
    body = "".join(
        f"<tr><td>{n} ngày</td><td>{vi(rows[s] / 1e6)}</td>" + "".join(f"<td>{vi(med(d, s))}</td>" for d in (spark["1"], spark["2"], spark["3"], duck_csv))
        + f"<td>{vi(med(spark['3'], s) / med(duck_csv, s))}</td><td>{vi(med(full, s))}</td><td>{vi(med(duck_zst, s))}</td><td>{vi(med(full, s) / med(duck_zst, s))}</td></tr>"
        for s, n in SUBSETS)
    head = "".join(f"<th>{h}</th>" for h in ("Tập", "Triệu dòng", "Spark 1", "Spark 2", "Spark 3", "DuckDB CSV", "Spark 3 / DuckDB", "Spark 3 toàn quy trình", "DuckDB tệp nén", "Spark 3 / DuckDB"))
    page = f"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DuckDB và Spark theo số dòng đầu vào</title><style>{CSS}</style></head>
<body><div class="viz-root"><div class="wrap"><h1>Đến 222 triệu dòng, DuckDB trên một máy vẫn nhanh hơn Spark</h1>
<p>Thời gian chạy (giây) theo số dòng đầu vào (triệu dòng), hai trục log. Cùng một laptop; DuckDB và Spark 3 executor cùng dùng 6 nhân. DuckDB chạy trong container giới hạn 4,5 GiB RAM với memory_limit=3GB; Spark có 3 × 1.536 MiB bộ nhớ heap cho executor, chưa tính driver và HDFS. Đầu ra hai bên giống nhau ở mọi lượt.</p>
<div class="panels">{etl}{whole}</div><h2>Trung vị ba lượt đo (giây)</h2><div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div></div><div id="tip" role="status"></div></div><script>{JS}</script></body></html>"""
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
