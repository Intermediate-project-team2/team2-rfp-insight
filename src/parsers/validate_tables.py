"""HTML 표 검증 (원본 PDF 대조). 파싱을 다시 할 때마다 돌린다.

사용: python -I -X utf8 src/parsers/validate_tables.py <프로젝트 루트> [PDF 폴더]
검사:
  1) 격자: 칸이 서로 겹치는지(오류), 칸이 비는 자리가 있는지(정보), 격자 크기가 n_rows/n_cols와 맞는지
  2) 글자: 표 영역(bbox) 안 PDF 글자 중 HTML에 없는 비율(누락), HTML에만 있는 비율(지어냄)
     PDF 글자는 파서와 같은 방법(glyphs.py)으로 읽는다. 칸 안에 든 표는 따로 저장되므로 바깥 표와 견줄 때 그 글을 더한다
출력: parsed/표검증.csv (기준을 넘은 표), parsed/표검증.md (요약)
기준(프로젝트 내부 기준): 누락 5% 초과 또는 지어냄 5% 초과 또는 칸 겹침 → 검토 대상
주의: 글자 개수 비교이므로 글의 순서·칸 위치가 맞는지는 알 수 없다.
"""
import collections
import csv
import html as H
import json
import re
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import glyphs  # noqa: E402

NESTED = "[표 안의 표]"
MISS_MAX = 0.05
EXTRA_MAX = 0.05


def N(s):
    return re.sub(r"[^가-힣A-Za-z0-9]", "", s)


class Grid(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self.cur = []
            self.rows.append(self.cur)
        if tag in ("td", "th") and self.cur is not None:
            self.cur.append((int(a.get("rowspan", 1)), int(a.get("colspan", 1))))


def grid_check(html):
    g = Grid()
    g.feed(html)
    busy, over = set(), 0
    for r, row in enumerate(g.rows):
        c = 0
        for rs, cs in row:
            while (r, c) in busy:
                c += 1
            for i in range(rs):
                for j in range(cs):
                    if (r + i, c + j) in busy:
                        over += 1
                    busy.add((r + i, c + j))
            c += cs
    mr = max((r for r, _ in busy), default=-1) + 1
    mc = max((c for _, c in busy), default=-1) + 1
    return over, len(busy), mr, mc


def letters(t):
    return collections.Counter(N(H.unescape(re.sub(r"<[^>]+>", "", t["html"].replace(NESTED, "").replace("<br>", "")))))


def inside(a, b):
    """표 a 가 표 b 의 칸 안에 든 표인지"""
    size = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    both = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return size(a) < 0.98 * size(b) and both >= 0.8 * size(a)


def main(root, folder=None):
    sys.stdout.reconfigure(encoding="utf-8")
    root = Path(root)
    pdfs = {unicodedata.normalize("NFC", p.stem): p for p in (Path(folder) if folder else root / "PDF").glob("*.pdf")}
    flagged, n, holes, overlap, no_text = [], 0, 0, 0, 0
    miss_sum = 0.0
    pages = {}
    with open(root / "parsed" / "tables.jsonl", encoding="utf-8") as f:
        for line in f:
            t = json.loads(line)
            pages.setdefault(t["doc"], {}).setdefault(t["page"], []).append(t)
    for doc, by_page in pages.items():
        pdf = pymupdf.open(stream=pdfs[unicodedata.normalize("NFC", doc)].read_bytes(), filetype="pdf")
        for no, tables in by_page.items():
            chars = glyphs.page_chars(pdf[no - 1])
            for t in tables:
                n += 1
                over, area, mr, mc = grid_check(t["html"])
                overlap += bool(over)
                holes += area < t["n_rows"] * t["n_cols"]
                x0, y0, x1, y1 = t["bbox"]
                pc = collections.Counter(N("".join(c[4] for c in chars if x0 - 1.5 <= (c[0] + c[2]) / 2 <= x1 + 1.5
                                                   and y0 - 1.5 <= (c[1] + c[3]) / 2 <= y1 + 1.5)))
                own = letters(t)
                hc = sum((letters(u) for u in tables if u is not t and inside(u["bbox"], t["bbox"])), own)
                tot = sum(pc.values())
                if tot == 0:
                    no_text += 1
                    miss = extra = 0.0
                else:
                    miss = sum((pc - hc).values()) / tot
                    extra = sum((own - pc).values()) / max(1, sum(own.values()))
                miss_sum += miss
                why = []
                if over:
                    why.append("칸 겹침")
                if (mr, mc) != (t["n_rows"], t["n_cols"]):
                    why.append(f"격자 크기 {t['n_rows']}×{t['n_cols']} 와 HTML {mr}×{mc} 가 다름")
                if miss > MISS_MAX:
                    why.append(f"PDF 글자 누락 {miss:.0%}")
                if extra > EXTRA_MAX:
                    why.append(f"HTML에만 있는 글자 {extra:.0%}")
                if why:
                    flagged.append((t["table_id"], t["doc"], t["page"], "; ".join(why)))
        pdf.close()
    with open(root / "parsed" / "표검증.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["table_id", "문서", "쪽", "사유"])
        w.writerows(flagged)
    lines = ["# 표 검증 (원본 PDF 대조)", "",
             f"- 표 {n:,}개 / 검토 대상 **{len(flagged):,}개** (`parsed/표검증.csv`)",
             f"- 평균 PDF 글자 누락률 {miss_sum / max(n, 1):.2%}",
             f"- 칸이 겹치는 표 {overlap}개 / 빈 자리가 있는 표 {holes}개(빈 자리 자체는 오류가 아님. 글자 누락 여부는 위 기준으로 판단)",
             f"- PDF에 글자가 없는 영역의 표(그림·스캔) {no_text}개",
             "", f"기준: 누락 {MISS_MAX:.0%} 초과, HTML에만 있는 글자 {EXTRA_MAX:.0%} 초과, 칸 겹침, 격자 크기 불일치.",
             "한계: 글자 개수 비교라 칸 위치·글 순서가 맞는지는 확인하지 못함."]
    (root / "parsed" / "표검증.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:3])
