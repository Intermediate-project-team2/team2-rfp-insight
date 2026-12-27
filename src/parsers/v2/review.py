"""버린 것과 남긴 것을 나란히 보여 주는 HTML(review.html)을 만든다. 사람이 결과를 확인할 때 본다."""
import html
import json

from .inner_table import heading
from .markdown import picture_text
from .text import text_of_block

STYLE = """<style>
.rv {font-size: 13px; line-height: 1.5} .rv > summary {font-size: 15px; font-weight: 600; padding: 6px 0; cursor: pointer}
.rv .two {display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; align-items: start}
.rv .side {border-top: 3px solid; padding-top: 6px; min-width: 0} .rv .gone {border-color: #d9534f} .rv .kept {border-color: #3c9d5d}
.rv .item {border-bottom: 1px solid rgba(128,128,128,.3); padding: 3px 0} .rv .item summary {cursor: pointer} .rv .why {opacity: .65}
.rv .body {max-height: 360px; overflow: auto; padding: 6px 10px; margin: 4px 0; background: rgba(128,128,128,.1)}
.rv table {border-collapse: collapse; margin: 6px 0; font-size: 12px} .rv td {border: 1px solid rgba(128,128,128,.5); padding: 2px 6px; text-align: left; vertical-align: top}
</style>"""


def pages_of(pages):
    return "~".join(map(str, pages)) + "쪽"


def blocks_html(blocks, limit):
    """펼쳤을 때 보이는 내용. limit 글자가 넘으면 뒤를 줄인다."""
    out, left = [], limit
    show = lambda text: html.escape(text).replace("\n", "<br>")
    for b in blocks:
        if left <= 0:
            out.append("<p>… (뒤는 줄임. 전체는 review.html에서)</p>")
            break
        left -= len(text_of_block(b)) + len(str(b.get("ocr") or ""))
        if b["type"] == "table":
            rows = [row for row in b["rows"] if any(row)]
            out.append((f"<p>{show(heading(b))}</p>" if heading(b) else "") + "<table>" + "".join("<tr>" + "".join(f"<td>{show(c)}</td>" for c in row) + "</tr>" for row in rows) + "</table>")
        else:
            out.append(f"<p>{show(b['text'] if b['type'] == 'text' else picture_text(b.get('ocr')))}</p>")
    return "".join(out)


def review_html(name, parts, limit=10**9, opened=False):
    """한 문서에서 버린 것(왼쪽)과 남긴 것(오른쪽)을 나란히 놓는다. 항목을 누르면 내용이 펼쳐진다."""
    def side(done, title, css):
        mine = sorted((p for p in parts if p["done"] == done), key=lambda p: p["pages"])
        items, plain = [], [p for p in mine if p["why"] == "표가 아닌 그림"]
        for p in mine:
            if p in plain:
                continue
            label = f"<b>{html.escape(p['name'])}</b> {html.escape(p['title'])} <span class='why'>· {pages_of(p['pages'])} · {html.escape(p['why'])}</span>"
            items.append(f"<details class='item'><summary>{label}</summary><div class='body'>{blocks_html(p['blocks'], limit)}</div></details>")
        if plain:
            where = ", ".join(map(str, sorted({p["pages"][0] for p in plain})))
            items.append(f"<div class='item'><b>본문 그림 {len(plain)}개</b> <span class='why'>· {where}쪽 · 표가 아니라서 글자를 읽지 않음</span></div>")
        return f"<div class='side {css}'><b>{title} {len(mine)}</b>{''.join(items) or '<p>없음</p>'}</div>", len(mine)

    gone, a = side("버림", "버린 것", "gone")
    kept, b = side("남김", "남긴 것 (본문은 모두 남음)", "kept")
    return (f"<details class='rv'{' open' if opened else ''}><summary>{html.escape(name)} <span class='why'>· 버린 것 {a} · 남긴 것 {b}</span></summary>"
            f"<div class='two'>{gone}{kept}</div></details>")


def load_review(out):
    """저장해 둔 문서별 '버린 것과 남긴 것'"""
    return {p.name.removesuffix(".json"): json.loads(p.read_text(encoding="utf-8")) for p in sorted((out / "review").glob("*.json"))}


def write_review(out):
    """저장해 둔 문서별 내용으로 review.html 을 쓴다."""
    body = "".join(review_html(name, parts) for name, parts in load_review(out).items())
    (out / "review.html").write_text('<!DOCTYPE html><meta charset="utf-8"><title>버린 것과 남긴 것</title>' + STYLE + body, encoding="utf-8")
