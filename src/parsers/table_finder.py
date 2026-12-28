"""PyMuPDF 의 표 찾기(page.find_tables)에 넘길 도형을 고른다.

find_tables 는 쪽에 그려진 도형(선, 채운 네모)의 변을 칸 경계로 읽는다. 그대로 넘기면 장식·글줄 배경·일정 막대가 칸을 쪼개고,
옆 테두리가 없는 표와 바깥 칸에 붙여 그린 안쪽 표는 잘못 읽힌다. 여기서는 표 선이 아닌 도형을 빼고(table_paths),
빠진 경계를 만들고(open_borders), 붙어 있는 안쪽 표를 떼어 낸다(stuck_tables, set_apart).
"""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import drawings, page_chars  # noqa: E402
from table_lines import covered, dotted_lines, edges, gradient_parts, is_ornament, ruled, rules  # noqa: E402


def open_borders(page):
    """양옆 테두리를 그리지 않은 표의 바깥 세로 경계를 만든다.
    경계가 없으면 맨 왼쪽(분류명)·맨 오른쪽 열이 칸으로 잡히지 않아, 합쳐진 분류명이 글자가 놓인 한 줄에만 붙는다
    (060번 55쪽 분류명이 7개 산출물 중 가운데 한 줄에만 붙던 것, 083번 49쪽 서버 사양).
    같은 x에서 시작(끝)하는 이웃한 두 가로선 사이를 안쪽 세로선(점선 포함: 079번 29쪽)이 가로지르면 표의 한 구간으로 본다."""
    h, v = rules(page)
    v = v + [(a[0], a[1], b[1]) for a, b in dotted_lines(page) if a[0] == b[0]]
    out = []
    for side in (0, 1):
        groups = []
        for y, x0, x1 in sorted(h, key=lambda t: t[1 + side]):
            if x1 - x0 < 40:
                continue
            x = (x0, x1)[side]
            if groups and x - groups[-1][0] <= 2.5:
                groups[-1][1].append((y, x0, x1))
            else:
                groups.append((x, [(y, x0, x1)]))
        for x, lines in groups:
            lines.sort()
            for (ya, a0, a1), (yb, b0, b1) in zip(lines, lines[1:]):
                if yb - ya < 6 or covered(v, x, ya, yb):
                    continue
                # 그 사이에 x 를 가로질러 더 바깥까지 뻗은 가로선이 있으면 x 는 바깥 경계가 아니다 (이어진 요구사항 표에서
                # 앞 표와 뒤 표의 '…' 구분선을 이어 '…'로 쪼개는 것을 막는다: 021번 13쪽)
                if any(ya + 1 < y < yb - 1 and s < x - 3 and e > x + 3 for y, s, e in h):
                    continue
                lo, hi = max(a0, b0), min(a1, b1)
                # 안쪽 세로선이 없어도 나머지 세 변이 그려져 있으면 칸이다 (083번 65쪽 '…' 행의 오른쪽).
                # 다만 바로 바깥에 다른 세로선이 있으면 칸 안의 표이므로, 맞은편 세로선이 이 표의 가로선들 범위를 벗어나면 바깥 표의 선이다:
                # 칸 안에 위아래로 놓인 별개의 표 두 개를 하나로 이으면 안 된다 (004번 12쪽, 013번 263쪽 배점표, 021번 20쪽)
                own = [t for t in v if t[1] >= lines[0][0] - 2 and t[2] <= lines[-1][0] + 2]
                outer = any(1 < (k - x if side else x - k) <= 20 and s <= ya + 2 and e >= yb - 2
                            and e - s < 0.8 * page.rect.height for k, s, e in v)
                if (any(lo + 8 < k < hi - 8 and s <= ya + 2 and e >= yb - 2 for k, s, e in v)
                        or covered(v if not outer else own, (hi, lo)[side], ya, yb)):
                    out.append(((x, ya), (x, yb)))
    return out


def clip_fill(d, h, v):
    """쪽이 넘어가는 칸의 배경색은 표 끝을 지나 여백까지 칠해져 있다. 그 변이 선으로 읽히면 쪽번호가 든 헛 행이 생기거나
    표를 둘러싼 바깥 틀과 이어진다(094번 57쪽, 027번 42~58쪽). 표의 마지막(첫) 가로선에서 자른다."""
    if d["type"] != "f" or not all(it[0] == "re" for it in d["items"]):
        return d
    items, cut = [], False
    for it in d["items"]:
        r = pymupdf.Rect(it[1])
        if r.width >= 15 and r.height >= 15:
            ys = [y for y, s, e in h if s <= r.x0 + 3 and e >= r.x1 - 3]
            near = [(s, e) for k, s, e in v if r.x0 - 3 <= k <= r.x1 + 3]
            for low in (True, False):
                edge = r.y1 if low else r.y0
                if not near or any(abs(y - edge) <= 2 for y in ys):
                    continue
                end = max(e for _, e in near) if low else min(s for s, _ in near)     # 세로선이 끝나는 높이
                y = min(ys, key=lambda y: abs(y - end), default=None)
                if y is None or abs(y - end) > 3 or not r.y0 + 3 < y < r.y1 - 3:
                    continue
                if low:
                    r.y1 = y
                else:
                    r.y0 = y
                cut = True
        items.append((it[0], r, *it[2:]))
    if not cut:
        return d
    box = pymupdf.Rect(items[0][1])
    for it in items[1:]:
        box |= it[1]
    return {**d, "items": items, "rect": box}


def text_backgrounds(page):
    """칸 안의 글줄 뒤에만 깔린 네모(문단 배경·형광펜)의 도형 번호. 칸 배경은 양옆이 칸 선과 맞닿지만 글줄 배경은 안쪽 여백만큼
    떨어져 있다. 이것이 칸 경계로 읽히면 머리글과 항목 이름이 빈 줄·글 줄로 갈라진다(013번 283쪽, 068번 32쪽).
    형광펜은 칸 안 어디에나 놓인다: 네 변이 모두 선으로 둘러싸인 칸 안쪽에 떠 있고 글자를 덮고 있으면 글 배경이다
    (007번 82쪽 '…'가 '9 | 4'로 갈라지던 것)."""
    h, v = rules(page)
    fills = [(n, it[1], d.get("fill")) for n, d in enumerate(drawings(page)) if d["type"] == "f" and len(d["items"]) == 1
             for it in d["items"] if it[0] == "re" and it[1].width >= 3 and it[1].height >= 3]
    out = set()
    chars = [c for c in page_chars(page) if c[4].strip()]

    def one_word(x, r):
        """세로 자리 x 의 양쪽 글자가 한 낱말처럼 붙어 있는가"""
        row = [c for c in chars if r.y0 <= (c[1] + c[3]) / 2 <= r.y1]
        a = max((c[2] for c in row if (c[0] + c[2]) / 2 <= x), default=None)
        b = min((c[0] for c in row if (c[0] + c[2]) / 2 > x), default=None)
        return a is not None and b is not None and b - a <= 0.4 * r.height

    runs = {}                  # 한 낱말을 글자마다 따로 칠한 형광펜은 이어서 한 네모로 본다
    for n, r, col in sorted(fills, key=lambda f: f[1].x0):
        part = runs.setdefault((round(r.y0, 1), round(r.y1, 1), col), [])
        if part and abs(part[-1][1].x1 - r.x0) <= 0.6 and one_word(r.x0, r):
            part[-1] = (part[-1][0] + [n], part[-1][1] | r, part[-1][2] + [r.x0, r.x1])
        else:
            part.append(([n], pymupdf.Rect(r), [r.x0, r.x1]))
    for (_, _, col), ns, r, ends in [(k, *run) for k, part in runs.items() for run in part]:
        if not 5 <= r.height <= 60 or r.width < (8 if len(ns) == 1 else 5):
            continue
        y = (r.y0 + r.y1) / 2
        xs = [k for k, s, e in v if s <= y <= e]
        around = [(q, c) for m, q, c in fills if m not in ns and q.x0 <= r.x0 + 0.1 and q.x1 >= r.x1 - 0.1
                  and q.y0 <= r.y0 + 0.1 and q.y1 >= r.y1 - 0.1]
        # 같은 색 네모 안에 든 같은 색 네모는 보이지 않는다. 그 변은 칸 경계가 아니다 (013번 268쪽 '…' 위의 빈 줄)
        if any(c == col and q.height >= r.height + 3 and q.width <= r.width + 6 for q, c in around):
            out.update(ns)
            continue
        xs += [x for q, _ in around for x in (q.x0, q.x1)]
        if any(abs(x - k) < 0.8 for x in xs for k in ends):
            continue
        if any(0.8 <= r.x0 - x <= 12 for x in xs) and any(0.8 <= x - r.x1 <= 12 for x in xs):
            out.update(ns)
            continue
        if r.height > 25:
            continue
        mid = (r.x0 + r.x1) / 2
        ks = [k for k, s, e in h if s <= mid <= e]
        left, right = max((x for x in xs if x <= r.x0), default=None), min((x for x in xs if x >= r.x1), default=None)
        up, down = max((k for k in ks if k <= y), default=None), min((k for k in ks if k >= y), default=None)
        if None in (left, right, up, down) or r.y0 - up < -1.5 or down - r.y1 < -1.5 or (
                abs(r.y0 - up) < 0.8 and abs(r.y1 - down) < 0.8) or down - up > 3 * r.height:
            continue
        if any(r.x0 <= (c[0] + c[2]) / 2 <= r.x1 and r.y0 <= (c[1] + c[3]) / 2 <= r.y1 for c in chars):
            out.update(ns)
    return out


def table_paths(page, skip=()):
    """표 찾기에 쓸 도형: 장식·글자 도형·글줄 배경과 skip(일정표 막대)을 빼고, 표 밖으로 넘친 배경색은 잘라 둔다."""
    h, v = rules(page)
    grad = gradient_parts(page) | text_backgrounds(page)
    return [clip_fill(d, h, v) for n, d in enumerate(drawings(page))
            if n not in skip and n not in grad and not is_ornament(d)]


def snap_distance(page):
    """세로선을 같은 선으로 보는 거리(pt). PyMuPDF 는 3pt 안쪽의 선을 이어 붙여 묶으므로, 2~3pt 간격의 선이 여럿이면
    서로 10pt 떨어진 선까지 한 선으로 뭉친다. 그러면 칸 안쪽 표의 왼쪽 변이 바깥 칸의 선과 합쳐져 첫 열이 떨어져 나간다
    (062번 96쪽 배점표의 '100%이상 / 30점'). 그런 쪽에서만 거리를 2pt 로 줄인다(look_for)."""
    xs = sorted({k for k, _, _ in rules(page)[1]})
    start = prev = None
    for x in xs:
        if prev is None or x - prev > 3:
            start = x
        elif x - start > 4:
            return 2
        prev = x
    return 3


def look_for(page, **options):
    """page.find_tables(). 거리를 줄였더니 나란한 두 선 사이가 빈 열로 갈라지면(038번 91쪽) 원래 거리로 다시 찾는다."""
    snap = snap_distance(page)
    found = page.find_tables(snap_x_tolerance=snap, **options)
    if snap < 3 and any(c[2] - c[0] < 3.5 for t in found.tables for c in t.cells if c):
        found = page.find_tables(snap_x_tolerance=3, **options)
    return found


def line_nets(page):
    """서로 닿아 있는 선들의 묶음: [((x0, y0, x1, y1), 가로선들, 세로선들)]. 1pt 안에서 만나는 가로선과 세로선을 닿은 것으로 본다."""
    flat, upright = ruled(page)
    root = list(range(len(flat) + len(upright)))

    def top(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for i, (y, s, e) in enumerate(flat):
        for j, (x, a, b) in enumerate(upright, len(flat)):
            if s - 1 <= x <= e + 1 and a - 1 <= y <= b + 1:
                root[top(i)] = top(j)
    nets = {}
    for i, line in enumerate(flat + upright):
        nets.setdefault(top(i), ([], []))[i >= len(flat)].append(line)
    return [((min([s for _, s, _ in h] + [x for x, _, _ in v]), min([y for y, _, _ in h] + [a for _, a, _ in v]),
              max([e for _, _, e in h] + [x for x, _, _ in v]), max([y for y, _, _ in h] + [b for _, _, b in v])), h, v)
            for h, v in nets.values()]


def stuck_tables(page, tabs):
    """바깥 칸의 선에 바짝 붙여 그린 안쪽 표인데 바깥 표와 한 표로 읽힌 것: [(안쪽 표의 영역, 네 변을 안으로 옮길 거리)].
    안쪽 표는 바깥 표의 선과 닿지 않는 자기 선 묶음으로 그려져 있다. 그 간격이 3pt 안쪽이면 find_tables 가 두 선을 하나로 보아,
    안쪽 표의 행이 바깥 표의 행이 되고 바깥 분류 이름이 행마다 되풀이된다. 한 칸에 안쪽 표가 둘이면 하나만 섞여 제목과 표의
    순서도 어긋난다 (045번 16쪽 '…'·'…')."""
    nets = line_nets(page)
    out = []
    for box, h, v in nets:
        if len(edges([y for y, _, _ in h])) < 3 or len(edges([x for x, _, _ in v])) < 2:
            continue
        x0, y0, x1, y1 = box
        others = [n for n in nets if n[0] is not box]
        if not any(len(oh) >= 2 and len(ov) >= 2 and a <= x0 + 1 and b <= y0 + 1 and c >= x1 - 1 and d >= y1 - 1
                   and not any(y0 + 1 < y < y1 - 1 and min(e, x1) - max(s, x0) > 3 for y, s, e in oh)
                   and not any(x0 + 1 < x < x1 - 1 and min(e, y1) - max(s, y0) > 3 for x, s, e in ov)
                   for (a, b, c, d), oh, ov in others):
            continue                                        # 다른 표의 한 칸 안에 들어 있지 않다
        cells = [[c for row in tb.rows for c in row.cells if c] for tb in tabs]
        mine = [[c for c in part if x0 - 4 <= c[0] and y0 - 4 <= c[1] and c[2] <= x1 + 4 and c[3] <= y1 + 4] for part in cells]
        if not any(len(a) >= 2 and len(a) < len(b) for a, b in zip(mine, cells)):
            continue                                        # 이미 따로 읽혔다
        ys = [[abs(y - k) for _, oh, _ in others for y, s, e in oh if min(e, x1) - max(s, x0) > 3] for k in (y0, y1)]
        xs = [[abs(x - k) for _, _, ov in others for x, s, e in ov if min(e, y1) - max(s, y0) > 3] for k in (x0, x1)]
        near = [min(part, default=99) for part in (xs[0], ys[0], xs[1], ys[1])]
        if min(near) < APART:
            out.append((box, [max(0, APART - d) for d in near]))
    return out


APART = 3.6      # 안쪽 표의 변을 바깥 선에서 이만큼 떼어 놓는다. find_tables 가 두 선을 하나로 보는 거리(3pt)보다 크게


def set_apart(page, stuck):
    """안쪽 표의 네 변을 안으로 조금 옮긴 도형 목록을 만든다. 원본 PDF 는 바꾸지 않는다."""
    def move(p, box, by):
        x, y = p
        x += by[0] if abs(x - box[0]) <= 1.5 else -by[2] if abs(x - box[2]) <= 1.5 else 0
        y += by[1] if abs(y - box[1]) <= 1.5 else -by[3] if abs(y - box[3]) <= 1.5 else 0
        return pymupdf.Point(x, y)

    def item(it):
        if it[0] not in ("l", "re"):
            return it
        r = pymupdf.Rect(it[1]) if it[0] == "re" else pymupdf.Rect(min(it[1].x, it[2].x), min(it[1].y, it[2].y), max(it[1].x, it[2].x), max(it[1].y, it[2].y))
        for box, by in stuck:
            if box[0] - 1.5 <= r.x0 and box[1] - 1.5 <= r.y0 and r.x1 <= box[2] + 1.5 and r.y1 <= box[3] + 1.5:
                if it[0] == "l":
                    return ("l", move(it[1], box, by), move(it[2], box, by))
                return ("re", pymupdf.Rect(move(r.tl, box, by), move(r.br, box, by)), *it[2:])
        return it

    out = []
    for d in drawings(page):
        items = [item(it) for it in d["items"]]
        if any(a is not b for a, b in zip(items, d["items"])):
            box = pymupdf.Rect(d["rect"])
            for (bx, by) in stuck:
                if bx[0] - 3 <= box.x0 and bx[1] - 3 <= box.y0 and box.x1 <= bx[2] + 3 and box.y1 <= bx[3] + 3:
                    box = pymupdf.Rect(move(box.tl, bx, by), move(box.br, bx, by))
                    break
            d = {**d, "items": items, "rect": box}
        out.append(d)
    return out
