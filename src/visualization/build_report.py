"""Turn docs/report/*_ver2.md, the full report and the optimisation report into standalone HTML pages with navigation, cards and inline charts (stdlib only).

Run from the project root: python -m src.visualization.build_report
shortcut: only the Markdown used in these reports (headings, paragraphs, tables, inline code, links, $math$), use a library if lists or nesting are needed.
"""

import base64
import glob
import html
import os
import re

from src.visualization.plot_engines import JS

CSS = """
:root{--bg:#fff;--ink:#191919;--ink2:#5f5f5f;--grid:#e6e6e6;--duck:#257de0;--s1:#f7a984;--s2:#f47230;--s3:#a3410f;--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600;--dot:#257de0}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;font:16px/1.65 system-ui,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg)}
.layout{display:grid;grid-template-columns:270px minmax(0,1fr)}nav{position:sticky;top:0;height:100vh;overflow:auto;padding:28px 20px;background:#f7f7f7;border-right:1px solid var(--grid);font-size:14px}
nav a{display:block;padding:6px 0;color:var(--ink2);text-decoration:none}nav a:hover{color:var(--ink);text-decoration:underline}nav hr{border:0;border-top:1px solid var(--grid);margin:14px 0}
main{padding:40px 48px 80px;max-width:1080px}h1{font-size:28px;line-height:1.3;margin:0 0 16px;max-width:30ch}h2{font-size:20px;margin:44px 0 10px}h3{font-size:16px;margin:26px 0 8px}p{margin:0 0 14px;max-width:75ch}a{color:#1660b0}
code{font:0.88em ui-monospace,Consolas,monospace;background:#f3f3f3;padding:1px 5px;border-radius:3px;overflow-wrap:anywhere}i.m{font-family:Cambria,Georgia,serif}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:22px 0}.cards div{border:1px solid var(--grid);border-radius:6px;padding:12px 14px}.cards span{display:block;font-size:13px;color:var(--ink2)}.cards em{font-style:normal;font-size:17px;line-height:1.35}
.scroll{overflow-x:auto;margin:0 0 18px}table{border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}th,td{padding:7px 12px;border-bottom:1px solid var(--grid);text-align:left;vertical-align:top}th{font-weight:600;border-bottom-color:#999}.r{text-align:right;white-space:nowrap}
.tag{padding:1px 8px;border-radius:10px;font-size:13px;white-space:nowrap}
figure{margin:8px 0 22px;border:1px solid var(--grid);border-radius:6px;padding:16px}figcaption{font-size:14px;color:var(--ink2);margin-top:10px}figure h2{font-size:14px;margin:0 0 2px}figure p{font-size:13px;color:var(--ink2);margin:0 0 8px}
.panels{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,400px),1fr));gap:20px}.flow{display:flex;flex-wrap:wrap}.flow section{flex:0 1 auto}figure img{width:100%;height:auto;display:block}svg{width:100%;height:auto;display:block}svg text{fill:var(--ink2);font-size:12px}svg text.lab{fill:var(--ink)}svg .grid{stroke:var(--grid)}
.legend{display:flex;flex-wrap:wrap;gap:2px 14px;font-size:13px;color:var(--ink2);margin-bottom:8px}.legend i{display:inline-block;width:14px;height:4px;margin-right:6px;vertical-align:middle}
#tip{position:fixed;pointer-events:none;background:#fff;border:1px solid #bbb;border-radius:4px;padding:6px 10px;font-size:13px;display:none}
@media(max-width:860px){.layout{grid-template-columns:minmax(0,1fr)}nav{position:static;height:auto;border-right:0;border-bottom:1px solid var(--grid)}main{padding:24px 18px 60px}}
@media print{nav{display:none}.layout{display:block}figure,table{break-inside:avoid}}
"""
# Soft label colours for the category columns of the tables.
TAGS = {"Định danh": "#e3eefb", "Thời gian": "#fdebd9", "Vị trí": "#def5ee", "Chuyển động": "#fcf0cf", "Phân loại": "#eeeafa", "Kích thước": "#ececec",
        "Lỗi": "#fbe1dc", "Ngoài phạm vi": "#ececec"}


def inline(text: str) -> str:
    """Escape, then code, math and links. Links to the other reports go to their HTML version."""
    parts = re.split(r"(`[^`]+`)", text)
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = f"<code>{html.escape(part[1:-1])}</code>"
            continue
        part = html.escape(part, quote=False)
        part = re.sub(r"\$([^$]+)\$", lambda m: '<i class="m">' + m[1].replace("\\max", "max").replace("-", "−") + "</i>", part)
        parts[i] = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<a href="{re.sub(r"(_ver2|_optimization_report_ver1)[.]md$", r"\1.html", m[2])}">{m[1]}</a>', part)
    return "".join(parts)


def table(lines: list[str], cards: bool) -> str:
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    head, align, body = rows[0], rows[1], rows[2:]
    assert all(len(r) == len(head) for r in rows), f"uneven table: {head}"
    if cards:
        return '<div class="cards">' + "".join(f"<div><span>{inline(a)}</span><em>{inline(b)}</em></div>" for a, b in body) + "</div>"
    cls = [' class="r"' if a.endswith(":") else "" for a in align]
    cell = lambda c: f'<span class="tag" style="background:{TAGS[c]}">{c}</span>' if c in TAGS else inline(c)
    return ('<div class="scroll"><table><thead><tr>' + "".join(f"<th{k}>{inline(h)}</th>" for h, k in zip(head, cls)) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td{k}>{cell(c)}</td>" for c, k in zip(r, cls)) + "</tr>" for r in body) + "</tbody></table></div>")


def chart(caption: str, path: str) -> str:
    """Copy the chart panels out of a figure page made by the plot_*.py scripts. "page.html#id" takes one <figure> of the page."""
    path, _, name = path.partition("#")
    with open(path, encoding="utf-8") as fh:
        page = fh.read()
    if name:
        found = re.search(rf'<figure id="{name}">(.*?)</figure>', page, re.S)
        assert found, f"no figure {name} in {path}"
        return f"<figure>{found[1]}<figcaption>{html.escape(caption)}</figcaption></figure>"
    legend = re.search(r'<div class="legend">.*?</div>(?=<div class="panels">)', page, re.S)
    panels = re.findall(r"<section>.*?</section>", page, re.S)
    assert panels, f"no chart panels in {path}"
    return f'<figure>{legend[0] if legend else ""}<div class="panels">{"".join(panels)}</div><figcaption>{html.escape(caption)}</figcaption></figure>'


def pipeline() -> str:
    boxes = [("Tệp AIS của NOAA", "31 tệp .csv.zst"), ("HDFS", "CSV theo ngày"), ("Spark ETL", "lọc, tách, suy ra"), ("Parquet", "3 bảng, chia theo ngày"), ("Dashboard", "DuckDB, FastAPI")]
    out = ['<figure><div class="scroll"><svg viewBox="0 0 960 190" style="min-width:720px" role="img" aria-label="Sơ đồ luồng dữ liệu">'
           '<defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="#777"/></marker></defs>']

    def box(x: int, y: int, title: str, note: str, fill: str) -> None:
        out.append(f'<rect x="{x}" y="{y}" width="156" height="62" rx="6" fill="{fill}"/><text class="lab" x="{x + 78}" y="{y + 27}" text-anchor="middle" style="font-size:14px">{title}</text>'
                   f'<text x="{x + 78}" y="{y + 46}" text-anchor="middle">{note}</text>')

    for i, (title, note) in enumerate(boxes):
        box(i * 200, 8, title, note, "#e3eefb")
        if i:
            out.append(f'<line x1="{i * 200 - 42}" x2="{i * 200 - 4}" y1="39" y2="39" stroke="#777" marker-end="url(#a)"/>')
    box(400, 120, "DuckDB ETL", "đối chứng máy đơn", "#f1f1f1")
    box(600, 120, "MongoDB, Cassandra", "đối chứng truy vấn", "#f1f1f1")
    out.append('<path d="M78 72V151H396" fill="none" stroke="#777" stroke-dasharray="4 3" marker-end="url(#a)"/><line x1="678" x2="678" y1="72" y2="116" stroke="#777" stroke-dasharray="4 3" marker-end="url(#a)"/>')
    out.append("</svg></div><figcaption>Luồng dữ liệu chính (nét liền) và các nhánh chỉ dùng để đối chứng (nét đứt).</figcaption></figure>")
    return "".join(out)


def convert(md: str, base: str, version: str) -> str:
    title, nav, body, cards = "", [], [], False
    for block in re.split(r"\n\s*\n", md.strip()):
        lines = block.split("\n")
        if lines[0] == "<!-- cards -->":
            cards, lines = True, lines[1:]
        if lines[0].startswith("# "):
            title = lines[0][2:]
            body.append(f"<h1>{inline(title)}</h1>")
        elif lines[0].startswith("## "):
            nav.append(f'<a href="#s{len(nav) + 1}">{inline(lines[0][3:])}</a>')
            body.append(f'<h2 id="s{len(nav)}">{inline(lines[0][3:])}</h2>')
        elif lines[0].startswith("### "):
            body.append(f"<h3>{inline(lines[0][4:])}</h3>")
        elif lines[0].startswith("|"):
            body.append(table(lines, cards))
            cards = False
        elif lines[0] == "<!-- pipeline -->":
            body.append(pipeline())
        elif m := re.fullmatch(r"\[Biểu đồ: ([^\]]+)\]\(([^)]+)\)", block):
            body.append(chart(m[1][0].upper() + m[1][1:], os.path.join(base, m[2])))
        elif m := re.fullmatch(r"!\[([^\]]+)\]\(([^)]+[.]png)\)", block):
            with open(os.path.join(base, m[2]), "rb") as fh:
                data = base64.b64encode(fh.read()).decode()
            body.append(f'<figure><img alt="{html.escape(m[1])}" src="data:image/png;base64,{data}"><figcaption>{html.escape(m[1])}</figcaption></figure>')
        else:
            assert not re.match(r"[-*#>]|```|\d+\. ", block), f"unsupported Markdown: {block[:60]}"
            body.append(f"<p>{inline(' '.join(lines))}</p>")
    return f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>{CSS}</style></head>
<body><div class="layout"><nav aria-label="Mục lục">{"".join(nav)}<hr>Phiên bản {version}, ngày 18/12/2026</nav><main>{"".join(body)}</main></div><div id="tip" role="status"></div><script>{JS}</script></body></html>
"""


def main() -> None:
    for path in sorted(glob.glob("docs/report/*_ver2.md") + glob.glob("docs/report/*_full_report_ver*.md") + glob.glob("docs/report/*_optimization_report_ver*.md")):
        with open(path, encoding="utf-8") as fh:
            page = convert(fh.read(), os.path.dirname(path), re.search(r"_ver(\d+)", path)[1])
        with open(path[:-3] + ".html", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(page)
        print(f"Wrote {path[:-3]}.html")


if __name__ == "__main__":
    main()
