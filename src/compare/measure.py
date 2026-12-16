"""글·표를 같은 규칙으로 정리해 재는 함수. HWP 쪽과 PDF 쪽에 똑같이 적용한다."""
import html
import re
from collections import Counter
from html.parser import HTMLParser

# 파서가 덧붙인 표시 문구 (원본 글이 아니므로 글자 비교에서 뺀다)
MARKS = re.compile(r"\[이미지(?::[^\]]*)?\]|\[(?:표 제목|각주|미주|메모|도식|서식|OCR|표 안의 표)\]|\[그림 속 글자\(OCR\)\]|\[수식:|<br\s*/?>")
FIG_OCR = "[그림 속 글자(OCR)]"


def norm(s):
    """한글·영문·숫자만 남김 (공백·기호·표 기호 차이를 무시)."""
    return "".join(re.findall(r"[가-힣A-Za-z0-9]", s))


def clean(s):
    return MARKS.sub(" ", html.unescape(s))


def once(grid):
    """병합 칸 때문에 반복된 값을 한 번만 남긴 칸 목록 (왼쪽·위와 같으면 제외)."""
    out = []
    for r, row in enumerate(grid):
        for c, v in enumerate(row):
            left = c > 0 and row[c - 1] == v
            up = r > 0 and c < len(grid[r - 1]) and grid[r - 1][c] == v
            if v and not left and not up:
                out.append(v)
    return out


def markdown_text(text):
    """PDF 결과의 쪽 글: 마크다운 표는 격자로 되돌려 병합 반복을 없애고, 나머지 줄은 그대로."""
    lines, grid = [], []

    def flush():
        lines.extend(once(grid))
        grid.clear()

    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("|") and s.endswith("|") and len(s) > 1:
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", s[1:-1])]
            if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                grid.append(cells)
        else:
            flush()
            lines.append(line)
    flush()
    return [clean(x) for x in lines]


def strip_figure_ocr(text):
    """쪽 글 끝에 덧붙인 그림 속 OCR 글을 뗀다."""
    return text.split(FIG_OCR)[0]


def char_diff(a, b):
    """글자 종류별 개수 차이: (a에만 더 있는 수, b에만 더 있는 수). 순서·위치는 보지 않는다."""
    x, y = Counter(norm(a)), Counter(norm(b))
    return sum((x - y).values()), sum((y - x).values())


def fragments(lines, size=20, least=10):
    """줄을 일정 길이 조각으로 나눔 (순서까지 그대로 있는지 확인용)."""
    for line in lines:
        s = norm(line)
        for k in range(0, len(s), size):
            piece = s[k:k + size]
            if len(piece) >= least:
                yield piece


def unfound(lines, other_text):
    """상대 결과에서 이어진 글로 찾지 못한 조각: (못 찾은 목록, 전체 조각 수)."""
    pieces = list(fragments(lines))
    target = norm(other_text)
    return [p for p in pieces if p not in target], len(pieces)


class _Tables(HTMLParser):
    """HTML 표 → 칸 목록. 안쪽 표는 별도 표로 나눈다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.done = [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.stack.append({"row": -1, "cells": [], "cur": None})
        elif not self.stack:
            return
        elif tag == "tr":
            self.stack[-1]["row"] += 1
        elif tag in ("td", "th"):
            t = self.stack[-1]
            t["cur"] = [t["row"], int(a.get("rowspan") or 1), int(a.get("colspan") or 1), []]
            t["cells"].append(t["cur"])
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag):
        if tag == "table" and self.stack:
            self.done.append(self.stack.pop()["cells"])
        elif tag in ("td", "th") and self.stack:
            self.stack[-1]["cur"] = None

    def handle_data(self, data):
        if self.stack and self.stack[-1]["cur"] is not None:
            self.stack[-1]["cur"][3].append(data)


def html_grids(source):
    """HTML 표 문자열 → 병합 칸을 펼친 격자 목록."""
    p = _Tables()
    p.feed(source)
    p.close()
    grids = []
    for cells in p.done:
        filled = {}
        for row, rs, cs, parts in cells:
            col = 0
            while (row, col) in filled:
                col += 1
            value = "".join(parts).strip()
            for r in range(row, row + rs):
                for c in range(col, col + cs):
                    filled[r, c] = value
        if filled:
            n_rows = max(r for r, _ in filled) + 1
            n_cols = max(c for _, c in filled) + 1
            grids.append([[filled.get((r, c), "") for c in range(n_cols)] for r in range(n_rows)])
    return grids


def shape(grid):
    return len(grid), max((len(r) for r in grid), default=0)


def collapse(grid):
    """병합 때문에 바로 앞 행·열과 완전히 같아진 행·열을 하나로 합친 격자 (격자 잘게 나눔 차이를 없앰)."""
    width = shape(grid)[1]
    rows = [tuple(norm(clean(v)) for v in row) + ("",) * (width - len(row)) for row in grid]
    for _ in range(2):  # 행을 합친 뒤 전치해 열도 합침
        rows = [r for k, r in enumerate(rows) if k == 0 or r != rows[k - 1]]
        rows = list(zip(*rows))
    return rows


def cell_set(grid):
    return {norm(clean(v)) for row in grid for v in row} - {""}


def row_keys(grid):
    """행마다 서로 다른 이웃 칸 값을 이은 열쇠. 값이 2개 이상인 행만."""
    keys = []
    for row in grid:
        vals = []
        for v in row:
            s = norm(clean(v))
            if s and (not vals or vals[-1] != s):
                vals.append(s)
        if len(vals) >= 2 and sum(map(len, vals)) >= 6:
            keys.append("\x1f".join(vals))
    return keys


def match_tables(hwp_grids, pdf_grids, threshold=0.8):
    """2행·2열 이상인 HWP 표를 칸 글 겹침으로 PDF 표와 1:1 대응. (HWP 번호, PDF 번호 또는 None) 목록."""
    pdf_sets = [cell_set(g) for g in pdf_grids]
    index = {}
    for j, s in enumerate(pdf_sets):
        for v in s:
            index.setdefault(v, set()).add(j)
    used, out = set(), []
    for i, g in enumerate(hwp_grids):
        if min(shape(g)) < 2:
            continue
        hs = cell_set(g)
        if len(hs) < 2:
            continue
        votes = Counter(j for v in hs for j in index.get(v, ()) if j not in used)
        best = None
        for j, common in votes.most_common(5):
            score = min(common / len(hs), common / len(pdf_sets[j]))
            if score >= threshold and (best is None or score > best[0]):
                best = (score, j)
        if best:
            used.add(best[1])
        out.append((i, best[1] if best else None))
    return out
