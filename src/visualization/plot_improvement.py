"""Draw the Spark ETL before and after the improvements, split by step, into one self-contained HTML file.

Run from the project root: python -m src.visualization.plot_improvement
"""

import csv
import html
import os
import statistics

from src.visualization.plot_engines import CSS, JS, vi

INDEX, OUT = "data/simulation/runs/index.csv", "docs/figures/spark_improvement_ver1.html"
STEPS = [("step_count_input", "Đếm đầu vào", "--c1"), ("step_read_filter_dedup", "Đọc, lọc, khử trùng", "--c2"),
         ("step_segment_events", "Tách hành trình, sự kiện", "--c3"), ("step_write_parquet", "Ghi Parquet", "--c4")]
VARIANTS = [("baseline", "Gốc"), ("manifest", "Bỏ bước đếm"), ("compact", "Bỏ bước đếm, ghi gọn")]
EXTRA_CSS = """
.viz-root{--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600}
@media (prefers-color-scheme:dark){.viz-root{--c1:#338ced;--c2:#e76624;--c3:#00a888;--c4:#d28e05}}
.legend i{height:10px;width:10px;border-radius:2px}
"""
W, L, R, ROW = 560, 150, 100, 46


def main() -> None:
    with open(INDEX, encoding="utf-8", newline="") as fh:
        runs = [r for r in csv.DictReader(fh) if r["variant"] and r["warmup"] == "False"]
    panels, body = [], []
    for sub, days in (("7d", 7), ("31d", 31)):
        groups = {v: [r for r in runs if r["subset"] == sub and r["variant"] == v] for v, _ in VARIANTS}
        assert all(len(g) >= 3 for g in groups.values()), f"need at least 3 runs per variant for {sub}"
        med = {v: {k: statistics.median(float(r[k]) for r in g) for k in ["duration_sec"] + [s[0] for s in STEPS]} for v, g in groups.items()}
        scale = (W - L - R) / max(sum(m[k] for k, _, _ in STEPS) for m in med.values())
        out = [f'<svg viewBox="0 0 {W} {ROW * 3 + 8}" role="img" aria-label="Thời gian theo bước, {days} ngày">']
        for i, (v, name) in enumerate(VARIANTS):
            x, y = float(L), i * ROW + 8
            out.append(f'<text class="lab" x="{L - 10}" y="{y + 19}" text-anchor="end">{name}</text>')
            for k, step, color in STEPS:
                w = med[v][k] * scale
                out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(w - 2, 1):.1f}" height="28" rx="2" fill="var({color})" tabindex="0" '
                           f'data-tip="{html.escape(f"{name}, {step}: {vi(med[v][k])} giây")}"/>')
                x += w
            times = [float(r["duration_sec"]) for r in groups[v]]
            out.append(f'<text class="lab" x="{x + 6:.1f}" y="{y + 19}">{vi(med[v]["duration_sec"])} s</text>')
            saved = 100 * (1 - med[v]["duration_sec"] / med["baseline"]["duration_sec"])
            body.append(f"<tr><td>{days} ngày, {name.lower()}</td>" + "".join(f"<td>{vi(med[v][k])}</td>" for k, _, _ in STEPS)
                        + f'<td>{vi(med[v]["duration_sec"])}</td><td>{vi(min(times))} đến {vi(max(times))}</td><td>{len(times)}</td><td>{vi(saved, 0)}%</td></tr>')
        out.append("</svg>")
        gain = med["baseline"]["duration_sec"] - med["compact"]["duration_sec"]
        panels.append(f'<section><h2>{days} ngày: nhanh hơn {vi(gain)} giây</h2>{"".join(out)}</section>')
    legend = "".join(f'<span><i style="background:var({c})"></i>{n}</span>' for _, n, c in STEPS)
    head = "".join(f"<th>{h}</th>" for h in ["Phiên bản", *[n for _, n, _ in STEPS], "Tổng", "Khoảng đo", "Số lượt", "Giảm"])
    page = f"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Spark trước và sau cải tiến</title><style>{CSS}{EXTRA_CSS}</style></head>
<body><div class="viz-root"><div class="wrap"><h1>Bỏ lượt đếm và ghi ít tệp hơn giúp Spark nhanh hơn 19 đến 28%</h1>
<p>Thời gian ETL theo bước (giây), Spark 3 executor, các phiên bản chạy xen kẽ. Số là trung vị từng bước nên tổng các bước có thể lệch nhẹ so với trung vị tổng. Mỗi khung có thang đo riêng.</p>
<div class="legend">{legend}</div><div class="panels">{"".join(panels)}</div>
<h2>Số liệu (giây)</h2><div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div></div><div id="tip" role="status"></div></div><script>{JS}</script></body></html>"""
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
