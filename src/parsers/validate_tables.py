"""HTML 표 검증 (원본 PDF 대조). 파싱을 다시 할 때마다 돌린다.

사용: python -I -X utf8 src/parsers/validate_tables.py <프로젝트 루트>
검사:
  1) 격자: 칸이 서로 겹치는지(오류), 칸이 비는 자리가 있는지(정보), 격자 크기가 n_rows/n_cols와 맞는지
  2) 글자: 표 영역(bbox) 안 PDF 글자 중 HTML에 없는 비율(누락), HTML에만 있는 비율(지어냄)
출력: parsed/표검증.csv (기준을 넘은 표), parsed/표검증.md (요약)
기준(프로젝트 내부 기준): 누락 5% 초과 또는 지어냄 5% 초과 또는 칸 겹침 → 검토 대상
주의: 글자 개수 비교이므로 글의 순서·칸 위치가 맞는지는 알 수 없다.
"""
import collections
import csv
import glob
import html as H
import json
import os
import re
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

import pymupdf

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


def main(root):
    root = Path(root)
    pdfs = {unicodedata.normalize("NFC", os.path.basename(p)[:-4]): p for p in glob.glob(str(root / "PDF" / "*.pdf"))}
    flagged, n, holes, overlap, no_text = [], 0, 0, 0, 0
    miss_sum = 0.0
    opened = {}
    with open(root / "parsed" / "tables.jsonl", encoding="utf-8") as f:
        for line in f:
            t = json.loads(line)
            n += 1
            over, area, mr, mc = grid_check(t["html"])
            if over:
                overlap += 1
            if area < t["n_rows"] * t["n_cols"]:
                holes += 1
            p = pdfs[t["doc"]]
            if p not in opened:
                for k in list(opened):
                    opened[k].close()
                    del opened[k]
                opened[p] = pymupdf.open(p)
            pg = opened[p][t["page"] - 1]
            x0, y0, x1, y1 = t["bbox"]
            words = pg.get_text("words", clip=pymupdf.Rect(x0 - 1.5, y0 - 1.5, x1 + 1.5, y1 + 1.5))
            pc = collections.Counter(N("".join(w[4] for w in words)))
            hc = collections.Counter(N(H.unescape(re.sub(r"<[^>]+>", "", t["html"].replace("<br>", "")))))
            tot = sum(pc.values())
            if tot == 0:
                no_text += 1
                miss = extra = 0.0
            else:
                miss = (tot - sum(min(v, hc[k]) for k, v in pc.items())) / tot
                extra = (sum(hc.values()) - sum(min(v, pc[k]) for k, v in hc.items())) / max(1, sum(hc.values()))
            miss_sum += miss
            why = []
            if over:
                why.append("칸 겹침")
            if miss > MISS_MAX:
                why.append(f"PDF 글자 누락 {miss:.0%}")
            if extra > EXTRA_MAX:
                why.append(f"HTML에만 있는 글자 {extra:.0%}")
            if why:
                flagged.append((t["table_id"], t["doc"], t["page"], "; ".join(why)))
    with open(root / "parsed" / "표검증.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["table_id", "문서", "쪽", "사유"])
        w.writerows(flagged)
    lines = ["# 표 검증 (원본 PDF 대조)", "",
             f"- 표 {n:,}개 / 검토 대상 **{len(flagged):,}개** (`parsed/표검증.csv`)",
             f"- 평균 PDF 글자 누락률 {miss_sum / max(n, 1):.2%}",
             f"- 칸이 겹치는 표 {overlap}개 / 빈 자리가 있는 표 {holes}개(빈 자리 자체는 오류가 아님. 글자 누락 여부는 위 기준으로 판단)",
             f"- PDF에 글자가 없는 영역의 표(그림·스캔) {no_text}개",
             "", f"기준: 누락 {MISS_MAX:.0%} 초과, HTML에만 있는 글자 {EXTRA_MAX:.0%} 초과, 칸 겹침.",
             "한계: 글자 개수 비교라 칸 위치·글 순서가 맞는지는 확인하지 못함."]
    (root / "parsed" / "표검증.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1])
