"""Draw the figures of the full report (data, Spark, resources, DuckDB, cargo ships, simulation) into one self-contained HTML file.

Each <figure id="..."> is pulled into the report by build_report.py. Titles state numbers computed here, not typed.
Run in the app image (needs duckdb) from the project root: python -m src.visualization.plot_report
"""

import csv
import html
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime

import duckdb

from src.visualization.plot_engines import CSS, JS, SUBSETS, vi
from src.visualization.server import api_simulation

RUNS, QUALITY, OUT = "data/simulation/runs", "data/simulation/quality", "docs/figures/full_report_ver1.html"
EXTRA_CSS = ".viz-root{color-scheme:light;--bg:#fff;--ink:#191919;--ink2:#666;--grid:#e6e6e6;--dot:#257de0;--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600}figure{margin:0 0 40px}.flow{display:flex;flex-wrap:wrap;gap:20px}.flow section{flex:0 1 auto}"
BLUE, ORANGE, GREEN, GRAY, INK = "var(--c1)", "var(--c2)", "var(--c3)", "#b9b9b9", "var(--ink)"
STEPS = [("count_input", "Đếm đầu vào", "var(--c1)"), ("read_filter_dedup", "Đọc, lọc, khử trùng", "var(--c2)"),
         ("segment_events", "Tách hành trình, sự kiện", "var(--c3)"), ("write_parquet", "Ghi Parquet", "var(--c4)")]
ZONES = {"baltimore_port": "Cảng Baltimore", "baltimore_channel": "Luồng Baltimore", "baltimore_anchorage": "Khu neo Baltimore",
         "virginia_port": "Cảng Virginia", "virginia_approach": "Cửa vào Virginia", "offshore": "Ngoài các vùng"}
med = statistics.median


def num(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def load(path: str):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def rows_of(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


# --- drawing -----------------------------------------------------------------------------------------------------

def text(x: float, y: float, s: str, anchor: str = "start", lab: bool = False, extra: str = "") -> str:
    return f'<text{" class=lab" if lab else ""} x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"{extra}>{html.escape(s)}</text>'


def tip(s: str) -> str:
    return f' tabindex="0" data-tip="{html.escape(s)}"'


def section(title: str, note: str, w: float, h: float, parts: list[str]) -> str:
    svg = f'<svg viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="{html.escape(title)}">{"".join(parts)}</svg>'
    return f'<section style="width:{w:.0f}px;max-width:100%"><h2>{html.escape(title)}</h2>' + (f"<p>{html.escape(note)}</p>" if note else "") + svg + "</section>"


def legend(items: list[tuple[str, str]]) -> str:
    return '<div class="legend">' + "".join(f'<span><i style="background:{c};height:10px;width:10px;border-radius:2px"></i>{html.escape(n)}</span>' for n, c in items) + "</div>"


class Axes:
    """Linear or log scales plus gridlines and tick labels."""

    def __init__(self, x: tuple, y: tuple, w=450, h=250, left=56, right=20, top=12, bottom=40, logx=False, logy=False):
        self.w, self.h, self.l, self.r, self.t, self.b, self.xr, self.yr, self.logx, self.logy = w, h, left, w - right, top, h - bottom, x, y, logx, logy
        self.out: list[str] = []

    @staticmethod
    def _pos(v, rng, log):
        a, b = rng
        return (math.log10(v) - math.log10(a)) / (math.log10(b) - math.log10(a)) if log else (v - a) / (b - a)

    def x(self, v):
        return self.l + self._pos(v, self.xr, self.logx) * (self.r - self.l)

    def y(self, v):
        return self.b - self._pos(v, self.yr, self.logy) * (self.b - self.t)

    def xticks(self, ticks, grid=False, title=""):
        for v, s in ticks:
            if grid:
                self.out.append(f'<line class="grid" x1="{self.x(v):.1f}" x2="{self.x(v):.1f}" y1="{self.t}" y2="{self.b}"/>')
            self.out.append(text(self.x(v), self.b + 17, s, "middle"))
        if title:
            self.out.append(text((self.l + self.r) / 2, self.b + 34, title, "middle"))

    def yticks(self, ticks, grid=True):
        for v, s in ticks:
            if grid:
                self.out.append(f'<line class="grid" x1="{self.l}" x2="{self.r}" y1="{self.y(v):.1f}" y2="{self.y(v):.1f}"/>')
            self.out.append(text(self.l - 8, self.y(v) + 4, s, "end"))

    def line(self, pts, color, width=2, dash=""):
        self.out.append(f'<polyline points="{" ".join(f"{self.x(a):.1f},{self.y(b):.1f}" for a, b in pts)}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"'
                        + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def dot(self, a, b, color, r=4, label=""):
        self.out.append(f'<circle cx="{self.x(a):.1f}" cy="{self.y(b):.1f}" r="{r}" fill="{color}" stroke="var(--bg)" stroke-width="1.2"/>')
        if label:
            self.out.append(f'<circle cx="{self.x(a):.1f}" cy="{self.y(b):.1f}" r="{max(r + 4, 9)}" fill="transparent"{tip(label)}/>')

    def done(self, title, note=""):
        return section(title, note, self.w, self.h, self.out)


def hbars(title, note, rows, left=170, w=450, right=90, log_from=None, row=26) -> str:
    """rows: (name, value, label, colour)."""
    top = max(r[1] for r in rows)
    span = w - left - right

    def width(v):
        return span * (math.log10(v / log_from) / math.log10(top / log_from) if log_from else v / top)

    out = []
    for i, (name, v, label, color) in enumerate(rows):
        y, bw = i * row + 4, max(width(v), 0) if v else 0
        out.append(text(left - 10, y + row / 2 + 3, name, "end", True))
        if bw:
            out.append(f'<rect x="{left}" y="{y}" width="{max(bw, 1):.1f}" height="{row - 7}" rx="3" fill="{color}"{tip(f"{name}: {label}")}/>')
        out.append(text(left + bw + 7, y + row / 2 + 3, label, "start", True))
    return section(title, note, w, row * len(rows) + 8, out)


def strip(title, note, groups, unit, left=130, w=450, logx=None, ticks=None, row=38, digits=1, color=BLUE) -> str:
    """One dot per measurement, a black line at the median."""
    hi = max(v for g in groups.values() for v in g)
    ax = Axes(logx or (0, hi * 1.08), (0, 1), w, row * len(groups) + 30, left, 76, 2, 26, logx=bool(logx))
    if ticks is None:
        step = next(s for s in (1, 2, 5, 10, 20, 50, 100) if hi * 1.08 / s <= 6)
        ticks = [(t * step, str(t * step)) for t in range(int(hi * 1.08 // step) + 1)]
    ax.xticks(ticks, grid=True)
    for i, (name, vals) in enumerate(groups.items()):
        y, m = 2 + row * (i + 0.5), med(vals)
        ax.out.append(text(left - 10, y + 4, name, "end", True))
        small = len(vals) > 20
        for k, v in enumerate(sorted(vals)):  # fixed vertical spread, only to keep dots apart
            ax.out.append(f'<circle cx="{ax.x(v):.1f}" cy="{y + ((k * 7) % 19 - 9 if small else 0):.1f}" r="{2.2 if small else 5}" fill="{color}" fill-opacity="{0.4 if small else 0.75}"/>')
        ax.out.append(f'<line x1="{ax.x(m):.1f}" x2="{ax.x(m):.1f}" y1="{y - 13}" y2="{y + 13}" stroke="{INK}" stroke-width="2"/>')
        ax.out.append(text(ax.r + 8, y + 4, f"{vi(m, digits)} {unit}", "start", True))
        ax.out.append(f'<rect x="{left}" y="{y - row / 2}" width="{ax.r - left}" height="{row}" fill="transparent"'
                      + tip(f"{name}: trung vị {vi(m, digits)} {unit}, từ {vi(min(vals), digits)} đến {vi(max(vals), digits)}, {len(vals)} giá trị") + "/>")
    return ax.done(title, note)


def stacked(title, note, rows, left=120, w=450, right=70, row=32) -> str:
    """rows: (name, {step: seconds}, total label)."""
    top, out = max(sum(d.values()) for _, d, _ in rows), []
    for i, (name, d, label) in enumerate(rows):
        x, y = float(left), i * row + 4
        out.append(text(left - 10, y + 16, name, "end", True))
        for key, step, color in STEPS:
            bw = d[key] / top * (w - left - right)
            out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(bw - 1.5, 0.5):.1f}" height="{row - 9}" rx="2" fill="{color}"{tip(f"{name}, {step}: {vi(d[key])} giây")}/>')
            x += bw
        out.append(text(x + 6, y + 16, label, "start", True))
    return section(title, note, w, row * len(rows) + 6, out)


def heat(title, note, names_y, names_x, values, left, cell_w, cell_h, show=False, what="", every=1, bottom=24, rotate=False, power=0.5) -> str:
    """One hue, light to dark. The default square root keeps small counts visible."""
    top = max(v for r in values for v in r) or 1
    out, right = [], 40 if rotate else 10
    for i, (name, r) in enumerate(zip(names_y, values)):
        out.append(text(left - 8, i * cell_h + cell_h / 2 + 8, name, "end"))
        for j, v in enumerate(r):
            op = (v / top) ** power
            out.append(f'<rect x="{left + j * cell_w:.1f}" y="{i * cell_h + 4:.1f}" width="{cell_w - 1:.1f}" height="{cell_h - 1:.1f}" '
                       + (f'fill="#1d5fae" fill-opacity="{op:.2f}"' if v else 'fill="#f1f1f1"') + f' data-tip="{html.escape(f"{name}, {names_x[j]}{what}: {num(v)}")}"/>')
            if show:
                out.append(text(left + (j + 0.5) * cell_w, i * cell_h + cell_h / 2 + 8, num(v), "middle", True, ' style="fill:#fff;pointer-events:none"' if op > 0.55 else ' style="pointer-events:none"'))
    base = len(names_y) * cell_h + 20
    for j, name in enumerate(names_x):
        if j % every == 0:
            x = left + (j + 0.5) * cell_w
            out.append(text(x, base, name, "end", False, f' transform="rotate(-28 {x:.1f} {base:.1f})"') if rotate else text(x, base, name, "middle"))
    return section(title, note, left + len(names_x) * cell_w + right, base + bottom - 14, out)


LABELS = {"baltimore_port": "Cảng", "baltimore_channel": "Luồng", "baltimore_anchorage": "Khu neo", "virginia_port": "Cảng Virginia", "virginia_approach": "Cửa vào Virginia"}


def area_map(title, note, box, layers, w, zones, stops=(), label_zones=True) -> str:
    """layers: (cells, cell size in degrees, colour, opacity, radius). No coastline: positions and configured zones only."""
    lon0, lon1, lat0, lat1 = box
    left, scale = 44, (w - 54) / (lon1 - lon0)
    h = (lat1 - lat0) * 1.27 * scale + 34  # at latitude 38 a degree of latitude is about 1.27 times a degree of longitude

    def px(lon):
        return left + (lon - lon0) * scale

    def py(lat):
        return 6 + (lat1 - lat) * 1.27 * scale

    out = [f'<rect x="{left}" y="6" width="{(lon1 - lon0) * scale:.1f}" height="{h - 34:.1f}" fill="#fafafa" stroke="var(--grid)"/>']
    for cells, size, color, opacity in layers:
        a = max(size * scale, 1.2)
        d = "".join(f"M{px(x):.1f} {py(y):.1f}h{a:.1f}v{a * 1.27:.1f}h-{a:.1f}z" for x, y in cells if lon0 <= x <= lon1 - size and lat0 + size <= y <= lat1)
        out.append(f'<path d="{d}" fill="{color}" fill-opacity="{opacity}"/>')
    for z in zones:
        if z["lon_max"] < lon0 or z["lon_min"] > lon1 or z["lat_max"] < lat0 or z["lat_min"] > lat1:
            continue
        x0, x1, y0, y1 = max(z["lon_min"], lon0), min(z["lon_max"], lon1), max(z["lat_min"], lat0), min(z["lat_max"], lat1)
        out.append(f'<rect x="{px(x0):.1f}" y="{py(y1):.1f}" width="{(x1 - x0) * scale:.1f}" height="{(y1 - y0) * 1.27 * scale:.1f}" fill="none" stroke="#555" stroke-dasharray="4 3"/>')
        if label_zones:
            out.append(text(px(x0) + 4, py(y1) + 14, LABELS[z["zone_id"]], "start", True, ' style="paint-order:stroke;stroke:#fff;stroke-width:3px"'))
    for lon, lat, label in stops:
        if lon0 <= lon <= lon1 and lat0 <= lat <= lat1:
            out.append(f'<circle cx="{px(lon):.1f}" cy="{py(lat):.1f}" r="4.5" fill="{ORANGE}" fill-opacity=".25" stroke="{ORANGE}" stroke-width="1.6"{tip(label)}/>')
    step = 0.5 if lat1 - lat0 > 1 else 0.1
    v = math.ceil(lat0 / step) * step
    while v <= lat1:
        out.append(text(left - 6, py(v) + 4, vi(v), "end"))
        v += step
    step = 0.5 if lon1 - lon0 > 1 else 0.2
    v = math.ceil(lon0 / step - 1e-9) * step
    while v <= lon1 - 0.05 * (lon1 - lon0):
        out.append(text(px(v), h - 10, vi(v).replace("-", "−"), "middle"))
        v += step
    return section(title, note, w, h, out)


# --- figures -----------------------------------------------------------------------------------------------------

def data_figures(cfg: dict, con) -> dict[str, list]:
    figs = {}
    files = load(f"{QUALITY}/raw_manifest.json")["files"]
    files = [f for f in files if f["date"].startswith("2024-01")]
    vals = [f["data_rows"] / 1e6 for f in files]
    ax = Axes((1, 31), (0, 8), w=900, h=230)
    ax.yticks([(v, str(v)) for v in (0, 2, 4, 6, 8)])
    ax.xticks([(d, str(d)) for d in range(1, 32, 2)], title="ngày trong tháng 01/2024")
    ax.line(list(enumerate(vals, 1)), BLUE)
    for i, f in enumerate(files, 1):
        ax.dot(i, vals[i - 1], BLUE, 3.5, f"{f['date']}: {num(f['data_rows'])} dòng, {vi(f['zst_bytes'] / 1e6)} MB nén")
    figs["rows_per_day"] = ["", ax.done(f"Mỗi ngày có từ {vi(min(vals), 2)} đến {vi(max(vals), 2)} triệu dòng", "Triệu dòng dữ liệu thô theo ngày.")]

    prof = load(f"{QUALITY}/raw_profile_31d.json")
    miss = sorted(((k, 100 * v / prof["rows"]) for k, v in prof["missing"].items()), key=lambda r: -r[1])
    figs["missing"] = ["", hbars(f"Cột khuyết nhiều nhất là {miss[0][0]} ({vi(miss[0][1])}%)", "Tỷ lệ dòng bị khuyết theo cột, trên toàn bộ dữ liệu thô 31 ngày.",
                                 [(k, v, f"{vi(v, 2)}%", BLUE) for k, v in miss], left=130, row=23)]

    f = load(f"{QUALITY}/filter_funnel_31d.json")
    names = {"missing_mmsi": "Thiếu MMSI", "bad_timestamp": "Thời gian lỗi", "invalid_coords": "Tọa độ không hợp lệ", "sog_out_of_range": "Tốc độ ngoài khoảng",
             "outside_bbox": "Ngoài khung nghiên cứu", "vessel_type_out_of_scope": "Không phải tàu hàng", "duplicate_mmsi_timestamp": "Trùng tàu và thời gian"}
    rows = [("Dòng thô", f["input_rows"], num(f["input_rows"]), BLUE)]
    rows += [(names[s["step"]], s["remaining"], f"{num(s['remaining'])} (bỏ {num(s['dropped'])})", BLUE if s["group"] == "error" else ORANGE) for s in f["steps"]]
    figs["funnel"] = [legend([("Bước loại dòng lỗi", BLUE), ("Bước loại dòng ngoài phạm vi", ORANGE)]),
                      hbars(f"Giữ lại {vi(f['kept_pct'], 2)}% số dòng, gần như toàn bộ phần bỏ là ngoài phạm vi", "Số dòng còn lại sau mỗi bước. Chiều dài thanh theo thang log, bắt đầu từ 100.000 dòng.",
                            rows, w=900, left=190, right=250, log_from=1e5)]

    cells = {}
    for size in (0.02, 0.005):
        got = con.execute(f"SELECT floor(longitude / {size}) * {size}, (floor(latitude / {size}) + 1) * {size}, count(*) FROM clean GROUP BY 1, 2").fetchall()
        cut = sorted(n for _, _, n in got)
        q = [cut[int(len(cut) * p)] for p in (0.5, 0.8, 0.95)]
        cells[size] = [([(x, y) for x, y, n in got if lo <= n < hi], size, "#1d5fae", o)
                       for lo, hi, o in ((0, q[0], 0.22), (q[0], q[1], 0.45), (q[1], q[2], 0.7), (q[2], 10**9, 1))]
    b = cfg["filter"]
    figs["density"] = [legend([("Nửa số ô ít điểm nhất", "#cbdaec"), ("Từ 50 đến 80%", "#9ab7d9"), ("Từ 80 đến 95%", "#618fc6"), ("5% số ô nhiều điểm nhất", "#1d5fae")]),
                       area_map("Toàn khung nghiên cứu", "Ô 0,02 độ.", (b["lon_min"], b["lon_max"], b["lat_min"], b["lat_max"]), cells[0.02], 230, cfg["zones"], label_zones=False),
                       area_map("Khu vực Baltimore", "Ô 0,005 độ.", (-76.70, -76.20, 38.75, 39.32), cells[0.005], 330, cfg["zones"]),
                       area_map("Khu vực Virginia", "Ô 0,005 độ.", (-76.45, -75.85, 36.75, 37.20), cells[0.005], 340, cfg["zones"])]

    cases = {"crosses_midnight": "đi qua nửa đêm", "signal_gap_over_60min": "mất tín hiệu trên 60 phút", "near_zone_boundary": "sát ranh giới vùng", "longest_stop": "lần dừng dài nhất"}
    panels = []
    for v in load(f"{QUALITY}/vessel_audit_31d.json")["vessels"]:
        assert all(v["matches"].values())
        grid = "SELECT DISTINCT floor(longitude / 0.01) * 0.01, (floor(latitude / 0.01) + 1) * 0.01 FROM {} WHERE mmsi = ?"
        raw, clean = (con.execute(grid.format(t), [v["mmsi"]]).fetchall() for t in (f"'{QUALITY}/vessel_points_raw_31d.parquet'", "clean"))
        stops = con.execute("SELECT longitude, latitude, stop_start, stop_minutes FROM events WHERE event_type = 'stop' AND mmsi = ?", [v["mmsi"]]).fetchall()
        panels.append(area_map(f"{v['mmsi']}: {cases[v['case']]}", f"{num(v['raw_points'])} điểm gốc, {num(v['recomputed']['clean_points'])} điểm sạch, {len(stops)} lần dừng.",
                               (-76.85, -75.50, 36.65, 39.55), [(raw, 0.01, "#b0b0b0", 1), (clean, 0.01, BLUE, 1)], 215, cfg["zones"],
                               [(x, y, f"Dừng {vi(m / 60)} giờ từ {t:%d/%m %H:%M}") for x, y, t, m in stops], label_zones=False))
    figs["audit"] = [legend([("Điểm gốc ngoài khung lọc", "#b0b0b0"), ("Điểm sạch", BLUE), ("Lần dừng từ 15 phút", ORANGE)]), *panels]

    gaps = load(f"{QUALITY}/feed_gaps_31d.json")
    days = list(gaps["raw_rows_per_hour"])
    figs["feed_gaps"] = ["", heat("Tệp gốc của NOAA gần như trống ở một số giờ", "Nghìn dòng thô trong khung nghiên cứu theo giờ UTC, mọi loại tàu, ở 5 ngày có khoảng trống trên 60 phút. Số 0 nghĩa là dưới 500 dòng.",
                                  [f"{d[8:]}/{d[5:7]}" for d in days], [str(h) for h in range(24)],
                                  [[round(n / 1000) for n in gaps["raw_rows_per_hour"][d]["study_area"]] for d in days], 56, 34, 30, show=True, what=" giờ, nghìn dòng")]
    return figs


def spark_figures(index: list[dict]) -> dict[str, list]:
    figs = {}
    meas = [r for r in index if r["warmup"] == "False"]
    scale = defaultdict(list)
    for r in meas:
        if r["engine"] == "spark" and not r["variant"]:
            scale[r["subset"], int(r["executors"])].append(r)
    assert len(scale) == 12 and all(len(g) >= 3 for g in scale.values())

    def col(sub, e, k):
        return [float(r[k]) for r in scale[sub, e]]

    panels = []
    for sub, n in SUBSETS:
        change = 100 * (med(col(sub, 3, "duration_sec")) / med(col(sub, 1, "duration_sec")) - 1)
        panels.append(strip(f"{n} ngày: 3 executor {'nhanh' if change < 0 else 'chậm'} hơn 1 executor {vi(abs(change), 0)}%", "",
                            {f"{e} executor": col(sub, e, "duration_sec") for e in (1, 2, 3)}, "s", row=34))
    figs["scaling"] = ["", *panels]

    colors = {"1d": "#9ec7f2", "3d": "#5fa3e8", "7d": "#257de0", "31d": "#0f3f78"}
    speed, eff = Axes((0.85, 3.15), (0.5, 3.1), right=100), Axes((0.85, 3.15), (0, 105), right=100)
    speed.yticks([(v, vi(v)) for v in (0.5, 1, 1.5, 2, 2.5, 3)])
    eff.yticks([(v, f"{v}%") for v in (0, 25, 50, 75, 100)])
    for a in (speed, eff):
        a.xticks([(e, str(e)) for e in (1, 2, 3)], title="số executor")
    speed.line([(1, 1), (3, 3)], "#999", 1.5, "5 4")
    speed.out.append(text(speed.x(3) + 10, speed.y(3) + 4, "lý tưởng"))
    nudge = {"1d": 9, "3d": -1, "7d": 8, "31d": -2}
    for sub, n in SUBSETS:
        s = [med(col(sub, 1, "duration_sec")) / med(col(sub, e, "duration_sec")) for e in (1, 2, 3)]
        speed.line([(e, s[e - 1]) for e in (1, 2, 3)], colors[sub])
        eff.line([(e, 100 * s[e - 1] / e) for e in (1, 2, 3)], colors[sub])
        for e in (1, 2, 3):
            speed.dot(e, s[e - 1], colors[sub], 4, f"{n} ngày, {e} executor: tăng tốc {vi(s[e - 1], 2)} lần")
            eff.dot(e, 100 * s[e - 1] / e, colors[sub], 4, f"{n} ngày, {e} executor: hiệu suất {vi(100 * s[e - 1] / e, 0)}%")
        speed.out.append(text(speed.x(3) + 10, speed.y(s[2]) + nudge[sub], f"{n} ngày: {vi(s[2], 2)}", "start", True))
    best = max(med(col(s, 1, "duration_sec")) / med(col(s, 3, "duration_sec")) for s, _ in SUBSETS)
    figs["speedup"] = [legend([(f"{n} ngày", colors[s]) for s, n in SUBSETS]), speed.done(f"Mức tăng tốc cao nhất với 3 executor là {vi(best, 2)} lần", "Thời gian của 1 executor chia cho thời gian đo được, theo trung vị."),
                       eff.done("Hiệu suất song song giảm ở mọi tập", "Mức tăng tốc chia cho số executor.")]

    panels = []
    for sub, n in SUBSETS:
        data = [(f"{e} executor", {k: med(col(sub, e, f"step_{k}")) for k, _, _ in STEPS}, f"{vi(med(col(sub, e, 'duration_sec')))} s") for e in (1, 2, 3)]
        panels.append(stacked(f"{n} ngày", "", data))
    figs["steps"] = [legend([(n, c) for _, n, c in STEPS]), *panels]

    share = {e: med(sum(s["executor_cpu_ms"] for s in load(f"{RUNS}/{r['run_id']}/eventlog.json")["stages"] if s.get("step") == "read_filter_dedup") / 1000 for r in scale["31d", e]) for e in (1, 2, 3)}
    cpu = {f"{e} executor": [sum(s["executor_cpu_ms"] for s in load(f"{RUNS}/{r['run_id']}/eventlog.json")["stages"] if s.get("step") == "read_filter_dedup") / 1000
                             for r in scale["31d", e]] for e in (1, 2, 3)}
    figs["cpu_cost"] = ["", strip(f"Cùng một việc nhưng 3 executor tốn CPU gấp {vi(share[3] / share[1], 2)} lần 1 executor",
                                  "Tổng giây CPU của mọi nhân ở bước đọc, lọc, khử trùng, tập 31 ngày. Mỗi chấm là một lượt đo.", cpu, "s", digits=0)]

    busy, disk = [], []
    for e in (1, 2, 3):
        vm = [r for r in rows_of(f"{RUNS}/31d_e{e}_r1/vm.csv") if all(r.values())]
        t = [datetime.fromisoformat(r["ts_utc"][:26].rstrip("Z")) for r in vm]
        sec = [(x - t[0]).total_seconds() for x in t]
        d = [{k: int(b[k]) - int(a[k]) for k in ("cpu_total", "cpu_idle", "cpu_iowait", "pgpgin_kb")} for a, b in zip(vm, vm[1:])]
        a1, a2 = Axes((0, 260), (0, 100), w=300, h=170, left=44), Axes((0, 260), (0, 1500), w=300, h=170, left=44)
        a1.yticks([(v, f"{v}%") for v in (0, 25, 50, 75, 100)])
        a2.yticks([(v, num(v)) for v in (0, 500, 1000, 1500)])
        for a in (a1, a2):
            a.xticks([(v, str(v)) for v in (0, 60, 120, 180, 240)], title="giây từ lúc bắt đầu lấy mẫu")
        a1.line([(s, 100 * (1 - (x["cpu_idle"] + x["cpu_iowait"]) / x["cpu_total"])) for s, x in zip(sec[1:], d)], BLUE, 1.6)
        a1.line([(s, 100 * x["cpu_iowait"] / x["cpu_total"]) for s, x in zip(sec[1:], d)], ORANGE, 1.6)
        rate = [(s, x["pgpgin_kb"] / 1024 / (s - p)) for p, s, x in zip(sec, sec[1:], d)]
        assert sec[-1] < 260 and max(v for _, v in rate) < 1500, (sec[-1], max(v for _, v in rate))
        a2.line(rate, BLUE, 1.6)
        wait = 100 * sum(x["cpu_iowait"] for x in d) / sum(x["cpu_total"] for x in d)
        busy.append(a1.done(f"{e} executor: CPU chờ đĩa {vi(wait)}% thời gian", "% CPU của máy ảo (12 luồng)."))
        disk.append(a2.done(f"{e} executor: đọc {vi(sum(x['pgpgin_kb'] for x in d) / 2**20)} GiB", "MiB mỗi giây đọc từ đĩa."))
    figs["vm_cpu"] = [legend([("CPU bận", BLUE), ("CPU chờ đĩa", ORANGE)]), *busy]
    figs["vm_disk"] = ["", *disk]

    log = load(f"{RUNS}/31d_e3_r1/eventlog.json")
    step_of = {s["stage_id"]: s.get("step") for s in log["stages"]}
    tasks = sorted((t for t in log["task_timeline"] if step_of[t["stage_id"]] in dict((k, 1) for k, _, _ in STEPS)), key=lambda t: t["launch_ms"])
    start, end = tasks[0]["launch_ms"], max(t["finish_ms"] for t in tasks)
    lanes = defaultdict(list)  # put each task in the first free core; finish times are written by the driver and may lag, so allow 200 ms
    placed = []
    for t in tasks:
        ends = lanes[t["executor_id"]]
        i = next((i for i, e in enumerate(ends) if e <= t["launch_ms"] + 200), len(ends))
        ends[i:i + 1] = [t["finish_ms"]]
        placed.append((t, i))
    ax = Axes((0, (end - start) / 1000), (0, 1), w=900, h=24 * sum(map(len, lanes.values())) + 60, left=90, bottom=40)
    ax.xticks([(v, str(v)) for v in range(0, int((end - start) / 1000) + 1, 20)], grid=True, title="giây từ task đầu tiên")
    offset, y0 = 0, {}
    for ex in sorted(lanes):
        y0[ex] = offset
        ax.out.append(text(82, 12 + offset + 12 * len(lanes[ex]), f"Executor {ex}", "end", True))
        offset += 23 * len(lanes[ex]) + 6
    for t, lane in placed:
        a, b2 = ax.x((t["launch_ms"] - start) / 1000), ax.x((t["finish_ms"] - start) / 1000)
        key = step_of[t["stage_id"]]
        name, color = next((n, c) for k, n, c in STEPS if k == key)
        ax.out.append(f'<rect x="{a:.1f}" y="{12 + y0[t["executor_id"]] + lane * 23}" width="{max(b2 - a - 0.4, 0.4):.1f}" height="21" fill="{color}" data-tip="{name}: {vi((t["finish_ms"] - t["launch_ms"]) / 1000, 2)} giây"/>')
    figs["timeline"] = [legend([(n, c) for _, n, c in STEPS]), ax.done(f"{num(len(tasks))} task của một lượt 31 ngày, 3 executor", "Mỗi hàng là một nhân, mỗi ô là một task. Lượt 31d_e3_r1.")]

    duck = {s: [r for r in meas if r["engine"] == "duckdb" and r["subset"] == s and r["source"] == "csv"] for s, _ in SUBSETS}
    data = []
    for label, grp in (("Spark, 3 executor", scale["31d", 3]), ("DuckDB, CSV", duck["31d"])):
        data.append((label, {k: med(float(r[f"step_{k}"]) for r in grp) for k, _, _ in STEPS}, f"{vi(med(float(r['duration_sec']) for r in grp))} s"))
    ratio = Axes((5e6, 3e8), (0, 16), logx=True, right=30)
    ratio.yticks([(v, f"{v} lần" if v else "0") for v in (0, 4, 8, 12, 16)])
    pts = [(int(scale[s, 3][0]["input_rows"]), med(col(s, 3, "duration_sec")) / med(float(r["duration_sec"]) for r in duck[s])) for s, _ in SUBSETS]
    ratio.xticks([(p[0], f"{vi(p[0] / 1e6)}") for p in pts], title="triệu dòng đầu vào (thang log)")
    ratio.line([(5e6, 1), (3e8, 1)], "#999", 1.5, "5 4")
    ratio.out.append(text(ratio.l + 6, ratio.y(1) - 5, "bằng nhau"))
    ratio.line(pts, BLUE)
    for (a, b3), (_, n) in zip(pts, SUBSETS):
        ratio.dot(a, b3, BLUE, 4, f"{n} ngày: Spark chậm hơn {vi(b3)} lần")
        ratio.out.append(text(ratio.x(a), ratio.y(b3) - 10, vi(b3), "middle", True))
    figs["duck_steps"] = [legend([(n, c) for _, n, c in STEPS]), stacked("31 ngày: DuckDB ghi và tách hành trình trong chưa đến 3 giây", "Trung vị từng bước, giây.", data, left=130),
                          ratio.done("Khoảng cách hẹp dần nhưng chưa về 1", "Thời gian của Spark 3 executor chia cho DuckDB đọc CSV.")]

    panels = []
    for sub, n in (("7d", 7), ("31d", 31)):
        groups = {name: [float(r["duration_sec"]) for r in meas if r["variant"] == v and r["subset"] == sub] for v, name in (("baseline", "Gốc"), ("manifest", "Bỏ bước đếm"), ("compact", "Bỏ đếm, ghi gọn"))}
        panels.append(strip(f"{n} ngày", "", groups, "s", row=34))
    figs["improve_runs"] = ["", *panels]
    return figs


def ship_figures(cfg: dict, con) -> dict[str, list]:
    figs = {}
    q = lambda sql, *p: con.execute(sql, list(p)).fetchall()
    ntotal = q("SELECT count(DISTINCT mmsi) FROM clean")[0][0]
    types = q("SELECT vessel_type, count(DISTINCT mmsi) FROM clean GROUP BY 1 ORDER BY 1")
    lens = [r[0] for r in q("SELECT max(length) FROM clean GROUP BY mmsi")]
    bins = [(a, sum(a <= v < a + 50 for v in lens)) for a in range(50, 400, 50)] + [(400, sum(v >= 400 for v in lens))]
    assert sum(n for _, n in bins) == ntotal == len(lens)
    figs["fleet"] = ["", hbars(f"Một nửa số tàu dài từ {num(med(lens))} m", f"Số tàu theo chiều dài khai báo, {ntotal} tàu.",
                               [(f"{a} đến dưới {a + 50} m" if a < 400 else "từ 400 m", n, str(n), BLUE) for a, n in bins], left=140),
                     hbars("Phần lớn tàu khai mã chung 70", "Số tàu theo mã loại tàu. Một tàu có thể khai nhiều mã.", [(f"Mã {t}", n, str(n), BLUE) for t, n in types], left=90)]

    daily = defaultdict(dict)
    for z, d, n in q("SELECT zone_id, day(event_date), count(DISTINCT mmsi) FROM clean GROUP BY 1, 2"):
        daily[z][d] = n
    panels = []
    for z, name in ZONES.items():
        v = [daily[z][d] for d in range(1, 32)]
        top = math.ceil(max(v) / 10) * 10
        ax = Axes((1, 31), (0, top), w=300, h=165, left=34, right=12)
        ax.yticks([(0, "0"), (top // 2, str(top // 2)), (top, str(top))])
        ax.xticks([(d, str(d)) for d in (1, 6, 11, 16, 21, 26, 31)], title="ngày")
        ax.line(list(enumerate(v, 1)), BLUE)
        for d, n in enumerate(v, 1):
            ax.out.append(f'<circle cx="{ax.x(d):.1f}" cy="{ax.y(n):.1f}" r="7" fill="transparent" data-tip="{name}, {d:02d}/01: {n} tàu"/>')
        panels.append(ax.done(f"{name}: {min(v)} đến {max(v)} tàu", ""))
    figs["daily"] = ["", *panels]

    grid = [[0] * 24 for _ in range(31)]
    for d, h, n in q("SELECT day(event_date), hour(event_ts), count(DISTINCT mmsi) FROM clean WHERE zone_id = 'baltimore_port' GROUP BY 1, 2"):
        grid[d - 1][h] = n
    flat = [n for r in grid for n in r]
    figs["port_heat"] = ["", heat(f"Cảng Baltimore thường có {num(med(flat))} tàu hàng mỗi giờ, cao nhất {max(flat)}", "Số tàu khác nhau theo ngày (hàng) và giờ UTC (cột). Ô nhạt bất thường trùng với lúc nguồn dữ liệu bị trống.",
                                  [f"{d:02d}/01" for d in range(1, 32)], [str(h) for h in range(24)], grid, 56, 34, 17, what=" giờ", power=1.5)]

    ticks = [(0.25, "15 phút"), (1, "1 giờ"), (6, "6 giờ"), (24, "1 ngày"), (168, "1 tuần")]
    stops = defaultdict(list)
    for z, m in q("SELECT zone_id, stop_minutes / 60 FROM events WHERE event_type = 'stop'"):
        stops[z].append(m)
    groups = {f"{ZONES[z]} ({len(stops[z])})": stops[z] for z in ZONES}
    figs["stops"] = ["", strip(f"{num(sum(map(len, stops.values())))} lần dừng, kéo dài từ 15 phút đến {num(max(map(max, stops.values())))} giờ", "Giờ dừng theo vùng lúc bắt đầu dừng, trục log. Số trong ngoặc là số lần dừng, vạch là trung vị.",
                               groups, "giờ", left=190, w=900, logx=(0.22, 320), ticks=ticks, row=44)]

    ev = {(z, t): n for z, t, n in q("SELECT zone_id, event_type, count(*) FROM events GROUP BY 1, 2")}
    figs["events"] = ["", *[hbars(f"{name}: {num(sum(n for (_, k), n in ev.items() if k == t))}", "", [(ZONES[z], ev[z, t], num(ev[z, t]), BLUE) for z in ZONES], left=130, w=300, right=50)
                            for t, name in (("enter_zone", "Vào vùng"), ("leave_zone", "Rời vùng"), ("stop", "Dừng từ 15 phút"))]]

    mv = {(a, b): n for a, b, n in q("SELECT start_zone, end_zone, count(*) FROM traj GROUP BY 1, 2")}
    total = sum(mv.values())
    dur = [r[0] for r in q("SELECT duration_minutes / 60 FROM traj")]
    edges = [(0, 1, "dưới 1 giờ"), (1, 6, "1 đến 6 giờ"), (6, 24, "6 đến 24 giờ"), (24, 72, "1 đến 3 ngày"), (72, 168, "3 đến 7 ngày"), (168, 1e9, "trên 7 ngày")]
    figs["moves"] = ["", heat(f"{vi(100 * mv['offshore', 'offshore'] / total, 0)}% hành trình bắt đầu và kết thúc ngoài các vùng", "Số hành trình theo vùng đầu (hàng) và vùng cuối (cột).", list(ZONES.values()), list(ZONES.values()),
                              [[mv.get((a, b), 0) for b in ZONES] for a in ZONES], 130, 66, 34, show=True, bottom=92, rotate=True),
                     hbars(f"Hành trình có thời lượng trung vị {vi(med(dur))} giờ", f"Số hành trình theo thời lượng, {total} hành trình.", [(n, sum(a <= v < b for v in dur), str(sum(a <= v < b for v in dur)), BLUE) for a, b, n in edges], left=100, w=350, right=45)]

    mmsi, day = "246554000", "2024-01-20"
    pts = q("SELECT longitude, latitude, hour(event_ts) + minute(event_ts) / 60.0 + second(event_ts) / 3600.0, sog, zone_id FROM clean WHERE mmsi = ? AND event_date = ?::DATE ORDER BY event_ts", mmsi, day)
    b = cfg["filter"]
    ax = Axes((0, 24), (0, 20), w=560, h=300)
    ax.yticks([(v, str(v)) for v in (0, 5, 10, 15, 20)])
    ax.xticks([(v, f"{v}:00") for v in range(0, 25, 4)], title="giờ UTC ngày 20/01/2024")
    ax.line([(p[2], p[3]) for p in pts if p[3] is not None], BLUE, 1.6)
    assert max(p[3] for p in pts if p[3] is not None) < 20
    figs["trip"] = ["", area_map(f"Tàu KRAFTCA, {num(len(pts))} điểm trong ngày", "Vị trí theo ô 0,005 độ, khung nét đứt là các vùng.", (b["lon_min"], b["lon_max"], b["lat_min"], b["lat_max"]),
                                 [({(math.floor(p[0] / 0.005) * 0.005, (math.floor(p[1] / 0.005) + 1) * 0.005) for p in pts}, 0.01, BLUE, 1)], 230, cfg["zones"], label_zones=False),
                    ax.done("Tốc độ theo giờ của cùng tàu", "Hải lý/giờ.")]

    caps, waits = (5, 10, 20, 30), range(40, 81, 2)
    sweep = {(c, w): {s["policy"]: s for s in api_simulation(c, float(w))["summary"]} for c in caps for w in waits}
    same = all(v["fcfs_divert"]["delayed_shipments"] == v["priority_overdue"]["delayed_shipments"] for v in sweep.values())
    assert same, "two diversion policies now differ: draw them separately"
    panels = []
    for key, title, note, top, step in (("delayed_shipments", "Số lô trễ nhảy bậc khi thời gian chờ vượt hạn 54 giờ", "Số lô hàng trễ theo thời gian chờ giả định.", 5000, 1000),
                                        ("total_overdue_hours", "Tổng giờ trễ tăng dần sau ngưỡng đó", "Tổng giờ vượt hạn của 40 tàu.", 1100, 200)):
        ax = Axes((40, 80), (0, top), right=112, left=50)
        ax.yticks([(v, num(v)) for v in range(0, top + 1, step)])
        ax.xticks([(v, str(v)) for v in range(40, 81, 8)], title="giờ chờ ở Baltimore (giả định)")
        for label, color, pick in [("Tất cả chờ", INK, lambda w: sweep[10, w]["all_wait"])] + [(f"Chuyển {c} tàu", col, lambda w, c=c: sweep[c, w]["fcfs_divert"]) for c, col in zip(caps, ("#9ec7f2", "#5fa3e8", "#257de0", "#0f3f78"))]:
            vals = [(w, pick(w)[key]) for w in waits]
            ax.line(vals, color)
            ax.out.append(text(ax.r + 6, ax.y(vals[-1][1]) + 4, label, "start", True))
        panels.append(ax.done(title, note))
    figs["simulation"] = ["", *panels]
    return figs


def march_figures(cfg: dict, con) -> dict[str, list]:
    mmsi = "636092898"
    pts = con.execute("SELECT longitude, latitude, epoch(event_ts) - epoch(TIMESTAMP '2024-03-26'), sog FROM read_parquet('data/interim/mar_sample_parquet/ais_clean/*/*.parquet', hive_partitioning = true) "
                      "WHERE CAST(mmsi AS VARCHAR) = ? ORDER BY event_ts", [mmsi]).fetchall()
    b = cfg["filter"]
    ax = Axes((0, 48), (0, 20), w=560, h=300)
    ax.yticks([(v, str(v)) for v in (0, 5, 10, 15, 20)])
    ax.xticks([(v, f"{v}") for v in range(0, 49, 8)], title="giờ kể từ 00:00 UTC ngày 26/03/2024")
    ax.line([(p[2] / 3600, p[3]) for p in pts if p[3] is not None], BLUE, 1.6)
    assert max(p[3] for p in pts if p[3] is not None) < 20
    return {"march": ["", area_map(f"Tàu {mmsi}, {num(len(pts))} điểm", "Vị trí trong hai ngày 26 và 27/03/2024.", (b["lon_min"], b["lon_max"], b["lat_min"], b["lat_max"]),
                                   [({(math.floor(p[0] / 0.005) * 0.005, (math.floor(p[1] / 0.005) + 1) * 0.005) for p in pts}, 0.01, BLUE, 1)], 230, cfg["zones"], label_zones=False),
                      ax.done("Tốc độ theo giờ của cùng tàu", "Hải lý/giờ.")]}


def main() -> None:
    cfg, con = load("configs/pipeline.json"), duckdb.connect()
    for name, table in (("clean", "ais_clean"), ("events", "events"), ("traj", "trajectories")):
        con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('data/interim/parquet_31d/{table}/*/*.parquet', hive_partitioning = true, union_by_name = true)")
    figs = {**data_figures(cfg, con), **spark_figures(rows_of(f"{RUNS}/index.csv")), **ship_figures(cfg, con), **march_figures(cfg, con)}
    body = "".join(f'<figure id="{k}">{v[0]}<div class="panels flow">{"".join(v[1:])}</div></figure>' for k, v in figs.items())
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f'<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Biểu đồ của báo cáo tổng hợp</title><style>{CSS}{EXTRA_CSS}</style></head>'
                 f'<body><div class="viz-root"><div class="wrap"><h1>Biểu đồ của báo cáo tổng hợp</h1>{body}</div><div id="tip" role="status"></div></div><script>{JS}</script></body></html>')
    print(f"Wrote {OUT}: {len(figs)} figures, {len(body) // 1024} KB")


if __name__ == "__main__":
    main()
