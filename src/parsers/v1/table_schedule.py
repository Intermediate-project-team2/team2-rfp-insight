"""일정표(간트)의 막대와 색칠 칸을 읽는다.

일정표는 글자 없이 막대나 칸 배경색으로 기간을 나타내서, 그대로 뽑으면 일정이 사라진다.
여기서는 막대를 찾고(bars_of), 칸마다 색칠됐는지 보고(colored_cells), 색칠 칸에 ■ 를 적고(write_marks),
한 칸에 여러 업무가 적힌 행을 막대 높이에 맞춰 나눈다(split_tasks).
"""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import drawings  # noqa: E402
from table_cell_text import BULLET, cell_text  # noqa: E402
from table_lines import dotted_lines, frame_lines, gradient_parts, is_bar_line, rules, time_axis  # noqa: E402


def bars_of(page):
    """일정표(간트) 막대: [(도형 번호, 사각형, 색)]. 두 가지로 그려져 있다.
    - 굵은 선 (002번 5·6쪽: 두께 5.64pt 회색 선, 080번 6쪽 파랑). 시간 축이 있는 쪽에서는 1.5pt 이상의 색 선도(017번 7쪽)
    - 칸보다 납작한 채움 사각형 (028번 8쪽 파랑, 056번 7쪽·095번 3쪽 검정). 칸 배경색은 위·아래 변이 표의 가로선과
      겹치지만 막대는 칸 가운데 떠 있어 겹치지 않는다. 시간 축이 있는 쪽에서는 한 변만 떠 있는 것도 막대다(013번 35쪽)."""
    if getattr(page, "_rfp_bars", None) is not None:
        return page._rfp_bars
    h, _ = rules(page)
    axis = bool(time_axis(page))

    def on_rule(y, r):
        return any(abs(k - y) <= 1.5 and s <= (r.x0 + r.x1) / 2 <= e for k, s, e in h)

    out = []
    grad = gradient_parts(page)
    for n, d in enumerate(drawings(page)):
        col = d.get("color") if d["type"] == "s" else d.get("fill")
        if not col or min(col) >= 0.97 or n in grad:
            continue
        col = tuple(round(v, 2) for v in col)
        if d["type"] == "s":
            if is_bar_line(d, axis) and n not in frame_lines(page):
                half = d["width"] / 2
                for it in d["items"]:
                    if it[0] == "l" and abs(it[1].y - it[2].y) < 1 and abs(it[1].x - it[2].x) >= 5:
                        x0, x1 = sorted((it[1].x, it[2].x))
                        out.append((n, pymupdf.Rect(x0, it[1].y - half, x1, it[1].y + half), col))
        elif d["items"] and all(it[0] == "re" for it in d["items"]):
            rs = [it[1] for it in d["items"]]
            if all(3 <= r.height <= 20 and r.width >= 5 and not on_rule(r.y0, r) and not on_rule(r.y1, r) for r in rs):
                out += [(n, r, col) for r in rs]
            elif axis and all(3 <= r.height <= 60 and r.width >= 5 and not (on_rule(r.y0, r) and on_rule(r.y1, r)) for r in rs):
                out += [(n, r, col) for r in rs]
    page._rfp_bars = out
    return out


def blank_floats(page, box):
    """일정표 안에 떠 있는 흰 네모(지운 막대 자국)의 도형 번호. 그 변이 칸 경계로 읽히면 빈 행이 하나 더 생긴다(038번 7쪽)."""
    h, _ = rules(page)
    box = pymupdf.Rect(box)
    out = set()
    for n, d in enumerate(drawings(page)):
        if d["type"] != "f" or not d.get("fill") or min(d["fill"]) < 0.97 or not all(it[0] == "re" for it in d["items"]):
            continue
        if all(3 <= it[1].height <= 60 and box.intersects(it[1]) and not any(
                abs(k - y) <= 1.5 and s <= (it[1].x0 + it[1].x1) / 2 <= e for k, s, e in h for y in (it[1].y0, it[1].y1))
               for it in d["items"]):
            out.add(n)
    return out


def bar_gaps(page):
    """일정표에서 막대 바로 아래(위)부터 그려진 세로선을 막대 건너편의 가로선까지 늘인다. 막대를 빼고 표를 찾으면 선의 끝이
    떠 있게 되어 '…'처럼 이웃한 작업 이름이 한 칸으로 합쳐진다(067번 4쪽)."""
    h, v = rules(page)
    v = v + [(a[0], a[1], b[1]) for a, b in dotted_lines(page) if a[0] == b[0]]
    out = []
    for x, s, e in v:
        for _, r, _ in bars_of(page):
            if not r.x0 - 1 <= x <= r.x1 + 1:
                continue
            ys = [k for k, a, b in h if a - 2 <= x <= b + 2]
            if abs(r.y1 - s) <= 2:
                up = max((k for k in ys if 0 <= r.y0 + 1 - k <= 9), default=None)
                if up is not None:
                    out.append(((x, up), (x, s)))
            elif abs(r.y0 - e) <= 2:
                down = min((k for k in ys if 0 <= k - r.y1 + 1 <= 9), default=None)
                if down is not None:
                    out.append(((x, e), (x, down)))
    return out


SHOT = 3    # 일정표 색을 잴 때 쪽을 그리는 배율


def seen_color(page, x0, x1, y0, y1, blank=True):
    """칸 자리에 눈에 보이는 색칠(막대·배경)의 색. 없으면 None.
    도형 목록만 보면 위에 덧칠한 흰 네모에 가려진 색까지 막대로 적게 되고(097번 11쪽 첫 행, 068번 8쪽 '…' 행이 열세 달 내내
    칠해진 것으로 적히던 것), 빗금 무늬는 도형으로 나오지 않는다(007번 8쪽 '…'). 그래서 쪽을 실제로 그려서 잰다.
    너비의 45%(글자 없는 칸은 28%) 이상이 칠해진 높이가 2pt 이상이면 칠해진 칸이다. 100개 문서에서 일부만 덮은 막대는 칸의 1/3 을
    차지하는 것(045번 4쪽 '…' 3월 하순)과 옆 막대가 17% 넘친 것(081번 49쪽)뿐이라 그 사이에서 가른다.
    빈 칸(blank)에서는 칸 안에서 시작해 끝나는 짧은 막대도 인정한다."""
    pix = getattr(page, "_rfp_pix", None)
    if pix is None:
        pix = page._rfp_pix = page.get_pixmap(matrix=pymupdf.Matrix(SHOT, SHOT), colorspace=pymupdf.csRGB, alpha=False)
    a, w = pix.samples_mv, pix.stride
    cx0, cx1 = max(0, round((x0 + 1.2) * SHOT)), min(pix.width, round((x1 - 1.2) * SHOT))
    cy0, cy1 = max(0, round((y0 + 1.2) * SHOT)), min(pix.height, round((y1 - 1.2) * SHOT))
    if cx1 - cx0 < 4 or cy1 - cy0 < 4:
        return None
    full = short = 0
    count = {}
    for y in range(cy0, cy1):
        o = y * w
        on = [min(a[o + 3 * x], a[o + 3 * x + 1], a[o + 3 * x + 2]) < 247 for x in range(cx0, cx1)]
        if sum(on) >= (0.28 if blank else 0.45) * len(on):
            full += 1
            for x in range(cx0, cx1, 2):
                k = (a[o + 3 * x], a[o + 3 * x + 1], a[o + 3 * x + 2])
                if min(k) < 247:
                    count[k] = count.get(k, 0) + 1
        elif blank:      # 칸 안에서 시작해 끝나는 막대(4pt 이상)
            run = best = 0
            for i, v in enumerate(on + [False]):
                if v:
                    run += 1
                    continue
                if run and i - run > 0 and i < len(on):
                    best = max(best, run)
                run = 0
            if best >= 4 * SHOT:
                short += 1
    if full >= 2 * SHOT:
        return tuple(round(v / 255, 2) for v in max(count, key=count.get))
    return (0.0, 0.0, 0.0) if short >= 2 * SHOT else None


def bar_in(fills, x0, x1, y0, y1, height):
    """자리(x0~x1, y0~y1)를 절반 가까이 덮는 막대의 (색, 사각형들). 없으면 None.
    반 칸짜리 조각 여러 개로 그린 막대는 합쳐서 잰다(057번 8쪽). height: 그 자리가 든 칸의 높이(훨씬 높은 것은 막대가 아니다)."""
    hit = {}
    for f, col in fills:
        if (f.height <= 2.5 * height and min(x1, f.x1) - max(x0, f.x0) > 0.5
                and min(y1, f.y1) - max(y0, f.y0) >= min(3, 0.5 * (y1 - y0))):
            hit.setdefault(col, []).append(f)
    for col, part in hit.items():
        got, end = 0.0, x0
        for f in sorted(part, key=lambda f: f.x0):
            a, b = max(f.x0, end), min(f.x1, x1)
            got += max(0.0, b - a)
            end = max(end, b)
        if got >= 0.45 * (x1 - x0):
            return col, part
    return None


def fill_rects(page):
    """쪽의 색칠 사각형과 막대: [(사각형, 색)], 작은 것부터"""
    grad = gradient_parts(page)
    fills = [(pymupdf.Rect(d["rect"]), tuple(round(v, 2) for v in d["fill"])) for n, d in enumerate(drawings(page))
             if d.get("fill") and min(d["fill"]) < 0.97 and d["rect"].width >= 3 and d["rect"].height >= 3 and n not in grad]
    fills += [(r, col) for _, r, col in bars_of(page)]
    fills.sort(key=lambda f: abs(f[0]))   # 칸 배경 위에 막대가 겹쳐 있으면 작은 쪽(막대)의 색을 쓴다
    return fills


def split_merged(unit, r, c, rs, cs, colored, split):
    """합쳐진 빈 칸 (r, c) 의 일부에만 막대가 있으면 막대가 있는 자리에 맞춰 나눈다. 결과는 colored, split 에 적는다.
    unit: 합치기 전의 작은 칸마다 (색, 막대들) 또는 None"""
    on = [[u is not None for u in row] for row in unit]
    if not any(map(any, on)):
        return
    row_step = rs if all(row == on[0] for row in on) else 1       # 모든 행이 같으면 행으로는 나누지 않는다
    col_step = cs if all(len(set(row)) == 1 for row in on) else 1
    parts = {(r + i, c + j): (row_step, col_step, "") for i in range(0, rs, row_step) for j in range(0, cs, col_step)}
    if len(parts) > 1:
        split[(r, c)] = parts
    for i, j in ((a - r, b - c) for a, b in parts):
        got = [unit[i + p][j + q] for p in range(row_step) for q in range(col_step) if unit[i + p][j + q]]
        if got:          # 합친 줄마다 막대가 따로 있다. 모두 넘겨야 업무 이름을 막대 높이대로 나눈다(086번 11쪽)
            colored[(r + i, c + j)] = got[0][0], [f for _, part in got for f in part]


def colored_cells(page, fills, cells, xs, ys, head):
    """칸마다 색칠됐는지 본다: ({(행,열): (색, 막대들)}, {합쳐진 칸: 나눈 칸들}). head: 머리글 줄의 아래 끝"""
    nr, nc = len(ys) - 1, len(xs) - 1
    colored, split = {}, {}
    for (r, c), (rs, cs, t) in list(cells.items()):
        rs, cs = min(rs, nr - r), min(cs, nc - c)
        height = ys[r + rs] - ys[r]
        if ys[r + rs] <= head + 2:
            continue

        def seen(x0, x1, y0, y1):
            col = seen_color(page, x0, x1, y0, y1, not t.strip())
            if col is None:
                return None
            got = bar_in(fills, x0, x1, y0, y1, height)
            if not got and t.strip():        # 글자가 겹쳐 찍혀 진해 보이는 칸 (035번 5쪽 '…')
                return None
            return col, got[1] if got else [pymupdf.Rect(x0, y0, x1, y1)]

        if t.strip() or rs * cs == 1:
            whole = seen(xs[c], xs[c + cs], ys[r], ys[r + rs])
            if whole:
                colored[(r, c)] = whole
            continue
        unit = [[seen(xs[c + j], xs[c + j + 1], ys[r + i], ys[r + i + 1]) for j in range(cs)] for i in range(rs)]
        split_merged(unit, r, c, rs, cs, colored, split)
    return colored, split


def write_marks(place, cells, colored, split):
    """색칠된 빈 칸에 ■ 를 적는다(place 를 고친다). 표시에 쓴 막대 [(열, 사각형)] 을 돌려준다."""
    # 제목·구역·합계 행은 맨 왼쪽의 '…'에도 같은 색이 칠해져 있다. 일정 막대가 아니므로 뺀다.
    # (분류명 열만 회색이고 막대는 검정인 일정표가 있어 색까지 같은지 본다: 056번 7쪽)
    shaded = {(r + i, col) for (r, c), (col, _) in colored.items() if c == 0 and cells[(r, c)][2].strip()
              for i in range(cells[(r, c)][0])}
    used = {k: part for k, (col, part) in colored.items() if (k[0], col) not in shaded}
    empty = [k for k in used if not cells[k][2].strip()]
    if len(empty) < 2:
        return []
    rows = {r for r, _ in empty}
    for k, parts in split.items():
        if any(q in used for q in parts):
            place.pop(k, None)
            place.update(parts)
    out = []
    for k, part in used.items():
        if k[0] in rows:
            rs, cs, t = cells[k]
            place[k] = (rs, cs, ("■ " + t.strip()).strip())
            out += [(k[1], f) for f in part]
    return out


def bar_heights(box, bars):
    """칸 box 의 높이 안에 있는 막대들의 높이. 3pt 안은 같은 줄로 묶는다."""
    ours = sorted({round((r.y0 + r.y1) / 2, 1) for _, r in bars if box[1] < (r.y0 + r.y1) / 2 < box[3]})
    mid = []                                  # 막대 높이(3pt 안은 같은 줄)
    for y in ours:
        if not mid or y - mid[-1][-1] > 3:
            mid.append([y])
        else:
            mid[-1].append(y)
    return [sum(m) / len(m) for m in mid]


def name_lines(box, chars):
    """칸 box 안의 글자를 줄로 묶는다: [[높이, 글자 높이, 글자들]]"""
    lines = []                                # 이름 줄 [높이, 글자 높이, 첫 글자들]
    for c in sorted((c for c in chars if box[0] <= (c[0] + c[2]) / 2 < box[2] and box[1] <= (c[1] + c[3]) / 2 < box[3]
                     and c[4].strip()), key=lambda c: ((c[1] + c[3]) / 2, c[0])):
        y = (c[1] + c[3]) / 2
        if lines and abs(y - lines[-1][0]) <= 3:
            lines[-1][2].append(c)
        else:
            lines.append([y, c[3] - c[1], [c]])
    return lines


def task_cuts(box, found, ys, bars, chars, left):
    """업무 이름이 여럿 적힌 칸 box 를 막대 높이에 맞춰 나눌 높이들. 나눌 수 없으면 빈 목록.
    left: 막대가 시작되는 열의 왼쪽"""
    mid = bar_heights(box, bars)
    if len(mid) < 2:
        return []
    names = {b: s for b, s in found if s.strip() and b[0] >= box[2] - 1 and b[2] <= left and box[1] - 1 <= b[1] and b[3] <= box[3] + 1}
    rows = [next((b for b in names if b[1] < y < b[3]), None) for y in mid]
    if None not in rows and len(set(rows)) == len(mid):
        return []                             # 오른쪽 열에 업무 이름이 행마다 적혀 있으면 이 칸은 분류명이다 (044번 9쪽 '…')
    lines = name_lines(box, chars)
    group = [min(range(len(mid)), key=lambda k: abs(mid[k] - y)) for y, _, _ in lines]
    if sorted(set(group)) != list(range(len(mid))) or group != sorted(group):
        return []
    new = []
    for a, b, la, lb in zip(group, group[1:], lines, lines[1:]):
        if a == b:
            continue
        head = "".join(c[4] for c in sorted(lb[2], key=lambda c: c[0])[:4])
        if not BULLET.match(head) and lb[0] - la[0] < 1.6 * lb[1]:
            return []                         # 한 이름이 두 줄로 넘어간 것일 수 있다
        lo, hi = la[0] + la[1] / 2, lb[0] - lb[1] / 2
        grid = [y for y in ys if min(lo, hi) - 3 <= y <= max(lo, hi) + 3]
        m = (lo + hi) / 2
        new.append(min(grid, key=lambda y: abs(y - m)) if grid else m)
    return new


def cut_cells(found, cuts, chars, left):
    """이름 칸과 그 오른쪽의 빈 칸을 높이 y 에서 둘로 나눈다. cuts: [(이름 칸, 나눌 높이)]"""
    for cell, y in cuts:
        out = []
        for box, t in found:
            if box[0] >= cell[0] - 1 and box[1] + 3 < y < box[3] - 3 and cell[1] - 1 <= box[1] and box[3] <= cell[3] + 1:
                parts = [(box[0], box[1], box[2], y), (box[0], y, box[2], box[3])]
                name = abs(box[0] - cell[0]) <= 1 and box[2] <= left
                if name or not t:
                    out += [(q, cell_text(chars, q) if name else "") for q in parts]
                    continue
            out.append((box, t))
        found = out
    return found


def split_tasks(found, xs, ys, bars, chars):
    """일정표에서 한 칸에 업무 이름이 여럿 적혀 있고 막대는 업무마다 다른 높이에 있으면, 막대 높이에 맞춰 행을 나눈다.
    (083번 53쪽 '…', 057번 8쪽 '…': 나누지 않으면
     어느 막대가 어느 업무인지 알 수 없다) 나눌 것이 없으면 None."""
    left = xs[min(c for c, _ in bars)] + 2        # 막대가 시작되는 열의 왼쪽
    cuts = [(box, y) for box, t in found if box[2] <= left and len(t.splitlines()) >= 2
            for y in task_cuts(box, found, ys, bars, chars, left)]      # (이름 칸, 나눌 높이)
    if not cuts:
        return None
    return cut_cells(found, cuts, chars, left)


def bar_rows(nr, place):
    """일정표에서 업무 하나가 '…'로 잘게 나뉘어 있으면(066번 7쪽) 막대 줄만 남긴다.
    그대로 두면 같은 업무가 빈 줄과 막대 줄로 두 번 적힌다. 이름 칸이 여러 줄에 걸쳐 있고 그 안에 막대 줄이 있을 때만 줄인다."""
    marked = {r + i for (r, _), (rs, _, t) in place.items() if t.startswith("■") for i in range(rs)}
    keep = []
    for r in range(nr):
        names = [(rs, r0) for (r0, _), (rs, _, t) in place.items() if r0 <= r < r0 + rs and t.strip()]
        rs, r0 = min(names, default=(1, r))
        if r in marked or rs == 1 or not marked & set(range(r0, r0 + rs)):
            keep.append(r)
    out = {}
    for (r, c), (rs, cs, t) in place.items():
        rows = [n for n, k in enumerate(keep) if r <= k < r + rs]
        if rows:
            out[(rows[0], c)] = (len(rows), cs, t)
    return len(keep), out
