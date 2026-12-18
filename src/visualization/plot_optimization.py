"""Draw the figures of the optimisation report into one self-contained HTML file, from the saved runs only.

Run in the app image from the project root: python -m src.visualization.plot_optimization
"""

from src.visualization.plot_engines import CSS, JS, vi
from src.visualization.plot_report import BLUE, EXTRA_CSS, GREEN, INK, ORANGE, Axes, area_map, hbars, legend, load, num, rows_of, section, text, tip

ROOT, OUT = "data/simulation/optimization", "docs/figures/optimization_report_ver1.html"
MAIN, RANDOM, SENS = (f"{ROOT}/bridge_20240326_{n}_r1" for n in ("ga", "ga_random_start", "sensitivity"))
NAMES = {"all_wait": "Tất cả chờ", "fcfs_divert": "Chuyển theo thứ tự đến", "priority_g": "Ưu tiên theo g", "ga_best": "GA"}
COLORS = {"all_wait": INK, "fcfs_divert": ORANGE, "priority_g": GREEN, "ga_best": BLUE}
WAIT, AFTER, GRAY = "#d0d0d0", "#b9d6f5", "#b9b9b9"


def gantt(title: str, note: str, rows: list[dict]) -> str:
    """One line per vessel: waiting vessels in queue order, then diverted ones. Black tick = deadline."""
    left, w, row, end = 128, 600, 24, 110.0
    rows = sorted(rows, key=lambda r: (int(r["queue_position"] or 99), r["name"]))
    bottom = row * len(rows) + 6
    out = []

    def x(h: float) -> float:
        return left + h / end * (w - left - 8)

    for h in range(0, 101, 20):
        out += [f'<line class="grid" x1="{x(h):.1f}" x2="{x(h):.1f}" y1="4" y2="{bottom}"/>', text(x(h), bottom + 16, str(h), "middle")]
    out.append(text(x(50), bottom + 33, "giờ kể từ t = 0", "middle"))
    for i, r in enumerate(rows):
        y, f, d, late = i * row + 6, float(r["delivered_h"]), float(r["deadline_h"]), float(r["late_hours"])
        if r["queue_position"]:
            a, s, e = (float(r[k]) for k in ("arrive_baltimore_h", "enter_channel_h", "leave_channel_h"))
            parts, what = [(a, s, WAIT), (s, e, BLUE), (e, f, AFTER)], f"vào luồng giờ {vi(s)}"
        else:
            b = float(r["arrive_virginia_h"])
            parts, what = [(0, b, GREEN), (b, f, AFTER)], f"tới Virginia giờ {vi(b)}"
        out.append(text(left - 8, y + 12, r["name"], "end", True))
        out += [f'<rect x="{x(p):.1f}" y="{y}" width="{x(q) - x(p):.1f}" height="16" fill="{c}"/>' for p, q, c in parts]
        out.append(f'<line x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{y - 2}" y2="{y + 18}" stroke="{INK}" stroke-width="2"/>')
        out.append(text(max(x(f), x(d)) + 6, y + 12, f"trễ {vi(late)} giờ" if late else "đúng hạn", "start", True))
        hover = f"{r['name']}: {what}, giao giờ {vi(f)}, hạn giờ {vi(d)}, {r['shipments']} lô"
        out.append(f'<rect x="0" y="{y - 3}" width="{w}" height="{row}" fill="transparent"{tip(hover)}/>')
    return section(title, note, w, bottom + 40, out)


def convergence(title: str, rows: list[dict]) -> str:
    ax = Axes((0, 50), (500, 900), w=455, h=260)
    ax.yticks([(v, num(v)) for v in range(500, 901, 100)])
    ax.xticks([(v, str(v)) for v in range(0, 51, 10)], title="thế hệ (trong 1.000 thế hệ)")
    for seed in sorted({r["seed"] for r in rows}, key=int):
        ys = [float(r["best_late_shipments"]) for r in rows if r["seed"] == seed and int(r["generation"]) <= 50]
        assert max(ys) <= 900, "curve leaves the axis"
        ax.line([p for g, y in enumerate(ys) for p in ((g, ys[max(g - 1, 0)]), (g, y))], BLUE, 1.4)
    ax.out.append(text(ax.r, ax.y(549) + 18, "549 lô", "end", True))
    return ax.done(title, "Số lô trễ tốt nhất đã tìm được, mỗi đường là một seed. Trục tung bắt đầu từ 500.")


def main() -> None:
    cfg, inst, metrics = load("configs/pipeline.json"), load(f"{MAIN}/instance.json"), load(f"{MAIN}/metrics.json")
    exact, sched, sens = load(f"{SENS}/exact.json"), rows_of(f"{MAIN}/schedule.csv"), rows_of(f"{SENS}/sensitivity.csv")
    plan = {m: [r for r in sched if r["method"] == m] for m in NAMES}
    value = {**metrics["baselines"], "ga_best": metrics["ga_best"]}
    b, figs = cfg["filter"], {}

    diverted = {r["mmsi"] for r in plan["ga_best"] if not r["queue_position"]}
    ships = sorted(inst["vessels"], key=lambda v: -v["w"])
    figs["fleet"] = [legend([("GA chuyển sang Virginia", GREEN), ("GA để chờ ở Baltimore", GRAY), ("Vị trí tàu trên bản đồ", ORANGE)]),
                     area_map("Vị trí 15 tàu tại t = 0", "12 tàu nằm sát nhau trong khu neo. Khung nét đứt là các vùng.", (b["lon_min"], b["lon_max"], b["lat_min"], b["lat_max"]), [], 290, cfg["zones"],
                              [(a["lon"], a["lat"], a["name"]) for a in inst["ais"]], label_zones=False),
                     hbars("Số lô quy đổi theo kích thước tàu", "Chiều dài × chiều rộng × mớn nước, so với trung bình 15 tàu.",
                           [(v["name"], v["w"], num(v["w"]), GREEN if v["mmsi"] in diverted else GRAY) for v in ships], left=140, w=470)]
    figs["compare"] = ["", hbars("Số lô quy đổi giao trễ", f"Trên tổng số {num(metrics['total_shipments'])} lô.",
                                 [(n, value[m]["late_shipments"], num(value[m]["late_shipments"]), COLORS[m]) for m, n in NAMES.items()]),
                       hbars("Tổng số giờ trễ", "Cộng trên mọi tàu giao trễ.", [(n, value[m]["late_hours"], vi(value[m]["late_hours"]), COLORS[m]) for m, n in NAMES.items()])]
    rows = []
    for m, s in exact["baseline_choice_with_best_order"].items():
        for name, part, color in ((f"{NAMES[m]}, thứ tự gốc", "own_order", GRAY), ("thứ tự tốt nhất", "best_order", BLUE)):
            rows.append((name, s[part]["late_shipments"], num(s[part]["late_shipments"]), color))
    figs["split"] = ["", hbars("Giữ nguyên các tàu được chuyển, chỉ xếp lại hàng đợi", "Số lô giao trễ. Thứ tự tốt nhất lấy từ bộ giải chính xác.", rows, left=250, w=620)]
    figs["schedule"] = [legend([("Chờ ở Baltimore", WAIT), ("Qua luồng", BLUE), ("Chạy tới Virginia", GREEN), ("Làm hàng và đường bộ", AFTER), ("Hạn giao (vạch đen)", INK)]),
                        *(gantt(f"{NAMES[m]}: {num(value[m]['late_shipments'])} lô trễ", "Tàu chờ xếp theo thứ tự qua luồng, sau đó là tàu chuyển cảng.", plan[m]) for m in ("ga_best", "priority_g"))]
    figs["convergence"] = ["", convergence("Quần thể đầu có ba phương án cơ sở", rows_of(f"{MAIN}/convergence.csv")),
                           convergence("Quần thể đầu hoàn toàn ngẫu nhiên", rows_of(f"{RANDOM}/convergence.csv"))]
    panels = []
    for key, title, axis in (("baltimore_frame_capacity", "Năng lực luồng Baltimore", "số tàu qua luồng mỗi 6 giờ"),
                             ("virginia_frame_capacity", "Năng lực tiếp nhận của Virginia", "số tàu nhận mỗi 6 giờ"),
                             ("channel_open_shift_hours", "Thời điểm mở luồng", "số giờ sớm (−) hoặc muộn (+) so với gốc"),
                             ("deadline_after_arrival_hours", "Hạn giao", "giờ kể từ khi tới vùng chờ"),
                             ("port_hours_both", "Thời gian làm hàng ở cả hai cảng", "giờ")):
        data = [r for r in sens if r["parameter"] == key]
        xs = [float(r["value"]) for r in data]
        ax = Axes((min(xs), max(xs)), (0, 2000), w=430, h=240)
        ax.yticks([(v, num(v)) for v in range(0, 2001, 500)])
        ax.xticks([(v, f"{v:g}".replace("-", "−")) for v in xs], title=axis)
        for m in NAMES:
            col = f"{'ga' if m == 'ga_best' else m}_late_shipments"
            pts = [(v, float(r[col])) for v, r in zip(xs, data) if r[col]]  # empty = plan does not fit the horizon
            ax.line(pts, COLORS[m])
            for v, y in pts:
                ax.dot(v, y, COLORS[m], 3.5, f"{NAMES[m]}, giá trị {v:g}: {num(y)} lô")
        panels.append(ax.done(title, ""))
    figs["sensitivity"] = [legend([(n, COLORS[m]) for m, n in NAMES.items()]), *panels]

    body = "".join(f'<figure id="{k}">{v[0]}<div class="panels flow">{"".join(v[1:])}</div></figure>' for k, v in figs.items())
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f'<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Biểu đồ của báo cáo tối ưu</title><style>{CSS}{EXTRA_CSS}</style></head>'
                 f'<body><div class="viz-root"><div class="wrap"><h1>Biểu đồ của báo cáo tối ưu điều phối tàu</h1>{body}</div><div id="tip" role="status"></div></div><script>{JS}</script></body></html>')
    print(f"Wrote {OUT}: {len(figs)} figures")


if __name__ == "__main__":
    main()
