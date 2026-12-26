"""찾은 표를 고친다: 끊어진 조각을 잇고, 한 표로 읽힌 여러 표를 나누고, 표가 아닌 것을 가려낸다.

- 잇기: 테두리 없는 구역 이름 행 때문에 끊어진 조각(stack_tables)
- 나누기: 틈을 두고 따로 그린 표(split_gaps)
- 떼기: 표 위아래에 붙어 들어온 제목 띠(trim_bands)
- 가려내기: 조직도 상자나 글자 배경이 표로 읽힌 헛표(cuts_words), 한 줄짜리 표(is_single_row)
"""
import re
import sys
from pathlib import Path
from statistics import median
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import page_blocks  # noqa: E402
from table_cell_text import cell_text  # noqa: E402
from table_lines import edges, ruled, rules, walled  # noqa: E402


def cuts_words(page, tb):
    """표의 왼쪽·오른쪽 끝이 낱말 가운데를 지나는가. 조직도의 상자와 이음선 일부가 표로 묶인 것이다
    (065번 8쪽: '…'이 한 낱말이 둘로 잘리던 것). 칸에 들어간 글이 칸 밖으로 넘친 것은 해당하지 않는다."""
    x0, y0, x1, y1 = tb.bbox
    cells = [c for row in tb.rows for c in row.cells if c]
    if splits_words(page, tb.bbox, cells):
        return True
    if sum((c[2] - c[0]) * (c[3] - c[1]) for c in cells) >= 0.9 * (x1 - x0) * (y1 - y0):
        return False

    def within(c, box):
        return box[0] <= (c[0] + c[2]) / 2 <= box[2] and box[1] <= (c[1] + c[3]) / 2 <= box[3]

    for b in page_blocks(page):
        for ln in b:
            if not (ln["bbox"][0] < x0 < ln["bbox"][2] or ln["bbox"][0] < x1 < ln["bbox"][2]):
                continue
            run = []
            for c in ln["chars"] + [None]:
                if c is not None and c[4].strip() and (not run or c[0] - run[-1][2] <= 0.6 * (c[3] - c[1])):
                    run.append(c)
                    continue
                cut = [q for q in run if within(q, tb.bbox)]
                if 0 < len(cut) < len(run) and any(not any(within(q, box) for box in cells) for q in cut):
                    return True
                run = [c] if c is not None and c[4].strip() else []
    return False


def splits_words(page, bbox, cells):
    """선은 하나도 없고 글자 뒤의 배경 네모만 늘어서서 생긴 헛표인가: 칸 경계가 붙어 있는 두 글자 사이를 지난다
    (028번 40쪽: 흰 배경이 깔린 문장이 '…'라는 표가 되어 다음 문장 가운데로 끼어들던 것)."""
    x0, y0, x1, y1 = bbox
    h, v = rules(page)
    if (any(x0 - 2 <= k <= x1 + 2 and min(e, y1) - max(s, y0) >= 0.5 * (y1 - y0) for k, s, e in v)
            or any(y0 - 2 <= k <= y1 + 2 and min(e, x1) - max(s, x0) >= 0.5 * (x1 - x0) for k, s, e in h)):
        return False

    def cell(c):
        x, y = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        return next((k for k, q in enumerate(cells) if q[0] <= x < q[2] and q[1] <= y < q[3]), None)

    for b in page_blocks(page):
        for ln in b:
            for a, c in zip(ln["chars"], ln["chars"][1:]):
                if (a[4].isalnum() and c[4].isalnum() and abs(c[0] - a[2]) < 0.12 * (a[3] - a[1])
                        and cell(a) is not None and cell(c) is not None and cell(a) != cell(c)):
                    return True
    return False


class Stacked:
    """테두리 없는 구역 이름 행 때문에 끊어진 표 조각들을 위아래로 이은 표. names: 조각 사이의 [(자리, 글)]"""

    def __init__(self, parts, names):
        self.bbox = (min(t.bbox[0] for t in parts), parts[0].bbox[1], max(t.bbox[2] for t in parts), parts[-1].bbox[3])
        self.rows, self.data = list(parts[0].rows), list(parts[0].extract())
        for tb, (box, name) in zip(parts[1:], names):
            self.rows += [SimpleNamespace(cells=[box]), *tb.rows]
            self.data += [[name], *tb.extract()]

    def extract(self):
        return self.data


SECTION = re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\. ")


def stack_tables(tabs, chars):
    """세로로 이어지는 조각을 한 표로 잇는다. '…'는 '…'·'…' 행에 테두리가 없어 세 조각으로
    갈라지고, 한 줄짜리 조각은 버려져 표시 열의 ○ 표시가 어느 항목의 것인지 사라졌다(004번 30쪽 등 20여 문서).
    조건: 양옆 끝이 같고, 사이에 짧은 한 줄만 있으며, (가운데 놓인 글 + 세로선 5개 이상이 같은 자리) 또는 (로마 숫자 구역 이름 + 한쪽이 한 줄짜리)."""
    def lines(tb):
        cells = [c for row in tb.rows for c in row.cells if c]
        return edges([c[0] for c in cells] + [c[2] for c in cells]), len(edges([c[1] for c in cells] + [c[3] for c in cells])) - 1

    out = []
    for tb in sorted(tabs, key=lambda t: (t.bbox[1], t.bbox[0])):
        for run in out:
            up = run[0][-1]
            (x0, _, x1, y0), gap = up.bbox, tb.bbox[1] - up.bbox[3]
            if not 3 < gap <= 40 or abs(x0 - tb.bbox[0]) > 4 or abs(x1 - tb.bbox[2]) > 4:
                continue
            box = (x0, y0, x1, tb.bbox[1])
            name = cell_text(chars, box)
            sel = [c for c in chars if c[4].strip() and x0 <= (c[0] + c[2]) / 2 < x1 and y0 <= (c[1] + c[3]) / 2 < tb.bbox[1]]
            if not name or "\n" in name or len(name) > 30 or not re.match(r"[가-힣A-Za-zⅠ-Ⅻ]", name):
                continue
            (xa, ra), (xb, rb) = lines(up), lines(tb)
            same = sum(any(abs(a - b) <= 4 for b in xb) for a in xa)
            center = (min(c[0] for c in sel) + max(c[2] for c in sel)) / 2
            middle = abs(center - (x0 + x1) / 2) <= 0.04 * (x1 - x0)
            if (middle and same >= 5) or (SECTION.match(name) and gap <= 24.5 and same >= 3 and 1 in (ra, rb)):
                run[0].append(tb)
                run[1].append((box, name))
                break
        else:
            out.append(([tb], []))
    return [Stacked(parts, names) if names else parts[0] for parts, names in out]


class Trimmed:
    """표에서 위아래에 붙은 띠를 떼고 남은 행들"""

    def __init__(self, tb, lo, hi):
        self.rows, self.data = tb.rows[lo:hi], tb.extract()[lo:hi]
        cells = [c for row in self.rows for c in row.cells if c]
        self.bbox = (min(c[0] for c in cells), min(c[1] for c in cells), max(c[2] for c in cells), max(c[3] for c in cells))

    def extract(self):
        return self.data


def split_gaps(page, tb, chars):
    """틈을 두고 따로 그린 표들이 한 표로 읽힌 것을 나눈다. 표 가운데에 글도 세로선도 없는 행이 있으면 그 위와 아래는 다른 표다
    (092번 14~31쪽과 064번 16쪽: 요구사항 표 둘이 한 표로 붙어 있었다).
    '…' 제목 아래 틈을 두고 한 줄로 놓인 흐름(007번 153쪽)은 원본에서도 한 표라서, 아래쪽이 두 행 이상일 때만 나눈다."""
    rows = [[c for c in row.cells if c] for row in tb.rows]
    if len(rows) < 4 or not all(rows):
        return [tb]
    _, upright = ruled(page)
    x0, _, x1, y1 = tb.bbox
    tops = [min(c[1] for c in row) for row in rows] + [y1]
    text = [(c[1] + c[3]) / 2 for c in chars if c[4].strip() and x0 <= (c[0] + c[2]) / 2 <= x1]
    parts, lo = [], 0
    for i in range(1, len(rows) - 2):
        a, b = tops[i], tops[i + 1]
        if (b - a > 3 and not walled(upright, x0, x1, a, b) and not any(a <= y <= b for y in text)
                and not any(c[1] < a - 3 and c[3] > b + 3 for row in rows for c in row)
                and any(tops[lo] <= y <= a for y in text) and any(len(row) > 1 for row in rows[lo:i])
                and any(y >= b for y in text if y <= y1) and any(len(row) > 1 for row in rows[i + 1:])):
            parts.append((lo, i))
            lo = i + 1
    return [Trimmed(tb, a, b) for a, b in parts + [(lo, len(rows))]] if parts else [tb]


def trim_bands(page, tb, chars):
    """표의 위나 아래에 붙어 들어온 띠(제목 상자, 표지의 제목처럼 표가 아닌 글)를 뗀다. 뗀 글은 본문에 남는다.
    띠는 보이는 세로선이 하나도 없는 맨 위(맨 아래)의 행들이다. 그런 행은 대부분 정말로 표의 행이라(조직도, 처리 절차 서식, 표 안의 각주)
    다음 둘 중 하나일 때만 뗀다. 96개 문서의 89곳을 HWP 원본과 견주어 정했다(2026-12-17).
      ① 띠에 그어진 가로선이 표의 가로선보다 2pt 넘게 밖으로 나가 있다: 따로 그린 제목 상자다 (001번 9쪽 '…', 24쪽)
      ② 띠의 바깥쪽 변에 그어진 선이 없고, 띠의 글 칸이 표보다 좁거나(062번 2쪽 '목 차') 글이 표에서 줄 높이의 세 배 넘게 떨어져 있다(093번 1쪽)"""
    rows = [[c for c in row.cells if c] for row in tb.rows]
    if len(rows) < 2 or not all(rows):
        return tb
    if tb.bbox[3] - tb.bbox[1] >= 0.9 * page.rect.height and len(rows[-1]) == 1 and rows[-1][0][3] - rows[-1][0][1] >= 0.6 * page.rect.height:
        return Trimmed(tb, 0, len(rows) - 1)       # 여백까지 나가 쪽 전체를 두른 틀: 머리 칸만 표로 두고 본문은 글로 낸다 (026번 3~19쪽). 다른 표는 높이가 쪽의 88% 이하다
    flat, upright = ruled(page)
    x0, y0, x1, y1 = tb.bbox
    tops = [min(c[1] for c in row) for row in rows] + [y1]
    seen = [i for i in range(len(rows)) if walled(upright, x0, x1, tops[i], tops[i + 1])] or [len(rows) - 1]  # 세로선이 아예 없으면 맨 아래 행을 표로 본다
    first, last = seen[0], seen[-1] + 1
    inner = [c for row in rows[first:last] for c in row]
    left, right = min(c[0] for c in inner), max(c[2] for c in inner)
    wide = [(y, s, e) for y, s, e in flat if min(e, x1) - max(s, x0) >= 0.8 * (x1 - x0)]
    body = [(s, e) for y, s, e in wide if tops[first] - 1.5 <= y <= tops[last] + 1.5]

    def loose(lo, hi, outer, edge):
        """행 lo~hi 가 떼어 낼 띠인가. outer: 바깥쪽 변의 높이, edge: 표와 맞닿은 높이"""
        cells = [c for row in rows[lo:hi] for c in row]
        if lo == hi or any(c[1] < edge - 3 and c[3] > edge + 3 and not (c[0] <= left + 1 and c[2] >= right - 1) for c in cells):
            return False                                        # 표의 행까지 이어진 칸이 있다 (표 전체를 품은 틀은 괜찮다)
        a, b = sorted((outer, edge))
        if body and any(a - 2 <= y <= b + 2 and abs(y - edge) > 2
                        and (s < median(p for p, _ in body) - 2 or e > median(q for _, q in body) + 2) for y, s, e in wide):
            return True
        if any(abs(y - outer) <= 2 and min(e, x1) - max(s, x0) > 5 for y, s, e in flat):
            return False
        text = [c for c in chars if c[4].strip() and x0 <= (c[0] + c[2]) / 2 <= x1 and a <= (c[1] + c[3]) / 2 <= b]
        if not text:
            return False
        near = [c for c in cells if any(c[0] <= (t[0] + t[2]) / 2 <= c[2] and c[1] <= (t[1] + t[3]) / 2 <= c[3] for t in text)]
        narrow = near and min(c[0] for c in near) > x0 + 20 and max(c[2] for c in near) < x1 - 20
        return bool(narrow) or min(abs(edge - (t[3] if edge > outer else t[1])) for t in text) > 3 * max(t[3] - t[1] for t in text)

    lo = first if loose(0, first, tops[0], tops[first]) else 0
    hi = last if loose(last, len(rows), y1, tops[last]) else len(rows)
    return tb if (lo, hi) == (0, len(rows)) else Trimmed(tb, lo, hi)


HEADING_NO = re.compile(r"(?:\d{1,2}|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+|[IVX]+|[가-하]|붙임\s*\d*|\W+)[.)]?")


def is_single_row(page, tb, g):
    """한 줄짜리 표를 표로 남길 것인가. 쪽이 넘어가며 혼자 남은 행('…')이나 서식의 한 줄은 남기고,
    '…' 같은 제목 띠, 글 속의 강조 상자는 남기지 않는다(본문 글로 나온다).
    글이 든 칸이 넷 이상이면 번호로 시작해도 이어진 행이다 (025번 13쪽 '…')."""
    texts = [t.strip() for _, (_, _, t) in sorted(g[2].items()) if t.strip()]
    return (len(texts) >= 2 and tb.bbox[2] - tb.bbox[0] >= 0.5 * page.rect.width and any(len(t) >= 2 for t in texts[1:])
            and (len(texts) >= 4 or not HEADING_NO.fullmatch(texts[0]) and len(texts[0]) >= 2))


def spoken(g):
    """글이 든 칸의 수. 다른 칸 안에 겹쳐 놓인 칸의 글은 바깥 칸에도 들어 있으므로 세지 않는다(015번 2쪽 목차의 틀과 그 위의 '목 차' 상자)."""
    full = [(r, c, r + rs, c + cs) for (r, c), (rs, cs, t) in g[2].items() if t.strip()]
    return sum(not any(a != b and a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3] for a in full) for b in full)
