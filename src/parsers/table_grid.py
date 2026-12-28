"""쪽의 표를 찾아 격자로 만든다. 표 복원의 중심이며 밖에서는 page_tables(page) 를 부른다.

격자: (행 수, 열 수, {(행, 열): (세로로 합친 칸 수, 가로로 합친 칸 수, 글)}, 글 목록)

page_tables, find_tables, look_twice, is_schedule, table_grid, fill_grid, mark_fills 는 서로를 부른다.
표를 찾으려면 일정표인지 알아야 하고(막대 선을 칸 경계에서 빼고, 색칠된 빈 칸에 ■ 를 적으려고),
머리글 없이 앞쪽에서 이어진 일정표인지 알려면 앞쪽의 표를 먼저 찾아야 한다. 그래서 이 일곱 함수는 한 파일에 둔다.
"""
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import drawings, fixed_points, page_chars  # noqa: E402
from table_cell_text import cell_text, misplaced, number_first, odd_lines  # noqa: E402
from table_finder import look_for, open_borders, set_apart, stuck_tables, table_paths  # noqa: E402
from table_lines import axis_in, dotted_lines, edges, idx, inside, snap, time_axis  # noqa: E402
from table_repair import cuts_words, is_single_row, split_gaps, spoken, stack_tables, trim_bands  # noqa: E402
from table_schedule import (  # noqa: E402
    bar_gaps, bar_rows, bars_of, blank_floats, colored_cells, fill_rects, split_tasks, write_marks,
)


def is_sparse(boxes, texts, bbox, ncol):
    """표가 아니라 그림·구성도의 선이 얽힌 것인가. 열이 8개 이상이고 글이 든 칸이 25% 미만일 때만 따진다.
    실제 칸이 영역을 빈틈없이(95% 이상) 채우면 '…'이므로 남긴다
    (글이 적다는 이유만으로 빈 서식 표와 일정표 50여 개를 버리던 것, 028번 8쪽·095번 3쪽 추진일정 포함)."""
    if ncol < 8 or sum(1 for t in texts if t) / max(len(texts), 1) >= 0.25:
        return False
    area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
    return area < 0.95 * (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])


def table_bbox(page, tb):
    """표 영역: 격자로 옮긴 칸들이 차지한 자리(table_grid 가 적어 둔다).
    조직도는 큰 틀 안에 상자가 떠 있어 맨 위 상자가 격자에 들지 않는다. 틀 전체를 표 영역으로 보면 그 상자의 글은 표에도 본문에도 남지 않을 수
    있다: 같은 말('…')이 다른 칸에 있으면 표에 있는 글로 보고 본문에서 뺐다(008번 59쪽 등 조직도 6쪽, 2026-12-17).
    PyMuPDF 가 '…'로 분류한 것은 붙이지 않는다: 표본 59건을 보니 대부분 표 위의 제목 줄이라
    표에 섞였다(2026-12-16). 그 글은 본문에 그대로 남는다."""
    return pymupdf.Rect(getattr(tb, "_rfp_area", None) or tb.bbox)


def is_schedule(page, box, wide=True):
    """일정표인가: 시간 축이 있거나, 앞쪽에서 머리글 없이 이어진 일정표의 뒷부분이다(004번 6쪽).
    색칠된 빈 칸은 일정표에서만 뜻이 있다. 서식의 음영(015번 66쪽 합계 행, 021번 37쪽 소계 행)에 ■ 를 적으면 없는 표시를 지어내는 것이 된다."""
    if axis_in(page, box) is not None:
        return True
    if not wide or not page.number or box[1] > 0.2 * page.rect.height:
        return False
    prev = page.parent[page.number - 1]
    if not time_axis(prev):
        return False
    last = max((t.bbox for t, _ in page_tables(prev)), key=lambda b: b[3], default=None)
    return (last is not None and last[3] > 0.6 * prev.rect.height and abs(last[0] - box[0]) <= 5 and abs(last[2] - box[2]) <= 5
            and is_schedule(prev, last))


def find_tables(page):
    """쪽의 표를 찾는다. 바깥 칸의 선에 붙어 한 표로 읽힌 안쪽 표가 있으면 그 선을 조금 떼어 놓고 다시 찾는다.
    떼어 놓아도 나뉘지 않거나, 안쪽이 상자가 흩어진 조직도라 일부만 표로 잡히면(081번 3쪽 양옆의 상자 두 개) 처음 것을 쓴다."""
    tabs = look_twice(page)
    stuck = stuck_tables(page, tabs) if len(tabs) else []
    if not stuck:
        return tabs
    before = page._rfp_drawings, page._rfp_cells
    caches = ("_rfp_rules", "_rfp_bars", "_rfp_frames", "_rfp_gradient")
    page._rfp_drawings = set_apart(page, stuck)
    for k in caches:
        setattr(page, k, None)
    again = look_twice(page)
    if not stuck_tables(page, again) and any(inside(box, t.bbox) and inside(t.bbox, box) for box, _ in stuck for t in again):
        return again
    page._rfp_drawings, page._rfp_cells = before
    for k in caches:
        setattr(page, k, None)
    return tabs


def look_twice(page):
    """page.find_tables() 와 같되, (1) 일정표 안의 막대 선이 칸 경계로 읽혀 행이 둘로 쪼개지는 것을 막고
    (2) 점선으로 그린 칸 경계와 (3) 그리지 않은 바깥 세로 경계를 넣어 칸이 뭉치거나 어긋나는 것을 막는다."""
    paths = table_paths(page)
    found = look_for(page, paths=paths)
    tabs = found.tables
    page._rfp_cells = found.cells
    lines = dotted_lines(page) + open_borders(page)
    barred = False
    bars = bars_of(page)
    skip = set()
    for t in tabs:
        own = {n for n, r, _ in bars if pymupdf.Rect(t.bbox).intersects(r)}
        if len(own) >= 2 and t.col_count >= 4 and is_schedule(page, t.bbox, t.col_count >= 6):
            skip |= own | blank_floats(page, t.bbox)
    if skip:
        paths, barred = table_paths(page, skip), True
        lines = lines + bar_gaps(page)
    if lines or barred:
        found = look_for(page, paths=paths, add_lines=lines or None)
        tabs = found.tables
        page._rfp_cells = found.cells
    return tabs


NESTED = "[표 안의 표]"   # 바깥 표의 칸에서 안쪽 표가 있던 자리. 안쪽 표는 바로 뒤에 따로 나온다


def page_tables(page):
    """쪽의 표를 모두 격자로 만든다: [(표, 격자)].
    칸 안에 또 다른 표가 있으면 바깥 칸에서는 안쪽 표의 글을 빼고 자리 표시만 남긴다
    (001번 9쪽: 안쪽 표의 글이 바깥 칸에 뭉치고 안쪽 표로도 한 번 더 나오던 것).
    글이 든 칸이 하나뿐이면 표가 아니라 글을 둘러싼 상자다. 본문 글로 적는다 (024번 69쪽 '…')."""
    if getattr(page, "_rfp_tables", None) is not None:
        return page._rfp_tables
    page._rfp_tables = []
    tabs = find_tables(page)
    boxes = [tuple(c) for c in getattr(page, "_rfp_cells", None) or []]
    page._rfp_loose = boxes
    if not tabs:
        return []
    chars = page_chars(page)
    tabs = [trim_bands(page, part, chars) for tb in stack_tables(tabs, chars) for part in split_gaps(page, tb, chars)]
    used = {tuple(c) for tb in tabs for row in tb.rows for c in row.cells if c}
    boxes = [b for b in dict.fromkeys(boxes) if b not in used]

    def grid(tb, inner=()):
        area = abs(pymupdf.Rect(tb.bbox))
        return table_grid(page, tb, chars, inner,
                          [b for b in boxes if inside(b, tb.bbox) and abs(pymupdf.Rect(b)) < 0.5 * area])

    good = [(tb, g) for tb, g in ((tb, grid(tb)) for tb in tabs) if g is not None and spoken(g) >= 2 and not cuts_words(page, tb)]
    good = [(tb, g) for tb, g in good if g[0] >= 2 or (is_single_row(page, tb, g) and not any(
        inside(tb.bbox, t.bbox) for t, _ in good if t is not tb))]
    out = []
    kept = {id(tb) for tb, _ in good}
    dropped = [tuple(c) for tb in tabs if id(tb) not in kept for row in tb.rows for c in row.cells if c]
    boxes = list(dict.fromkeys(boxes + dropped))
    for tb, g in good:
        outer = pymupdf.Rect(tb.bbox)
        inner = [pymupdf.Rect(t.bbox) for t, _ in good
                 if t is not tb and inside(t.bbox, outer) and abs(pymupdf.Rect(t.bbox)) < 0.98 * abs(outer)]
        out.append((tb, grid(tb, inner) if inner or dropped else g))
    page._rfp_tables = out
    used = {tuple(c) for tb, _ in out for row in tb.rows for c in row.cells if c}
    page._rfp_loose = [c for c in dict.fromkeys(boxes + [tuple(c) for tb in tabs for row in tb.rows for c in row.cells if c])
                       if c not in used and not any(inside(c, table_bbox(page, tb)) for tb, _ in out)]
    return out


def loose_cards(page):
    """표에 들지 않은 상자들: [사각형]. 위아래로 맞붙은 상자(제목 + 목록)는 하나로 묶는다."""
    page_tables(page)
    return pile(getattr(page, "_rfp_loose", None) or [])


def pile(boxes):
    """위아래로 맞붙은 같은 너비의 상자를 하나로 묶는다."""
    cards = []
    for b in sorted(boxes, key=lambda b: (b[1], b[0])):
        up = next((c for c in cards if abs(c[0] - b[0]) <= 3 and abs(c[2] - b[2]) <= 3 and abs(c[3] - b[1]) <= 3), None)
        if up is not None:
            up[3] = b[3]
        elif b[2] - b[0] >= 15 and b[3] - b[1] >= 8:
            cards.append(list(b))
    return [tuple(c) for c in cards]


def abreast(chars, box, loose):
    """칸 안에 나란히 놓인 상자들. 양쪽 다 글이 두 줄 이상일 때만 돌려준다: 가로로 이어 읽으면 두 상자의 글이 섞인다
    (029번 23쪽 ①~⑥ | ⑦~⑪, 021번 17쪽 '…' | '…')."""
    area = abs(pymupdf.Rect(box))
    cards = pile([b for b in loose if inside(b, box, 0.95) and abs(pymupdf.Rect(b)) < 0.9 * area])
    rows = {b: cell_text(chars, b).count("\n") + 1 for b in cards}
    out = [b for b in cards if rows[b] >= 2 and any(
        d is not b and rows[d] >= 2 and (d[2] <= b[0] + 2 or b[2] <= d[0] + 2)
        and min(b[3], d[3]) - max(b[1], d[1]) >= 0.5 * min(b[3] - b[1], d[3] - d[1]) for d in cards)]
    return out


def mark_fills(page, tb, xs, ys, place):
    """일정표(간트)의 색칠 칸은 글자가 없어 사라지므로 ■ 로 적는다. 표시에 쓴 막대 [(열, 사각형)] 을 돌려준다.
    시간 축이 있는 표에서 '…'이 2개 이상일 때만. 글자가 있는 색칠 칸은 같은 행에 빈 색칠 칸이 있을 때만 표시.
    합쳐진 빈 칸의 일부에만 막대가 있으면 그 칸을 나눠 막대가 있는 자리에만 적는다(086번 11쪽)."""
    nr, nc = len(ys) - 1, len(xs) - 1
    if nc < 4 or not is_schedule(page, tb.bbox, nc >= 6):
        return []
    head = axis_in(page, tb.bbox) or 0        # 머리글 줄의 빈 칸은 막대가 아니다
    fills = fill_rects(page)
    occ = {(r + i, c + j) for (r, c), (rs, cs, _) in place.items() for i in range(rs) for j in range(cs)}
    cells = dict(place)
    cells.update({(r, c): (1, 1, "") for r in range(nr) for c in range(nc) if (r, c) not in occ})
    colored, split = colored_cells(page, fills, cells, xs, ys, head)
    for k, parts in split.items():
        del cells[k]
        cells.update(parts)
    return write_marks(place, cells, colored, split)


def overlays(page, tb, chars):
    """표 위에 덧놓은 글상자들: 색을 채운 네모가 칸 셋 이상에 걸쳐 있고, 네 변이 표의 선과 맞지 않으며, 그 안의 낱말이 세로선에 잘린다.
    그 글은 표의 것이 아니므로 칸에 넣지 않고 본문에 한 번 적는다 (026번 43쪽 '…')."""
    out = []
    cells = [c for row in tb.rows for c in row.cells if c]
    for d in drawings(page):
        r = d["rect"]
        corner = {(round(p[0]), round(p[1])) for i in d["items"] if i[0] == "l" for p in i[1:3]}      # 비스듬한 무늬의 조각은 뺀다
        if (not d.get("fill") or r.width < 60 or r.height < 10 or not pymupdf.Rect(tb.bbox).intersects(r) or not pymupdf.Rect(page.rect).contains(r)
                or len(d["items"]) > 5 or corner and corner != {(round(x), round(y)) for x in (r.x0, r.x1) for y in (r.y0, r.y1)}):
            continue
        under = [c for c in cells if min(c[2], r.x1) - max(c[0], r.x0) > 3 and min(c[3], r.y1) - max(c[1], r.y0) > 3]
        edge = {v for c in cells if c[3] <= r.y0 + 3 or c[1] >= r.y1 - 3 for v in (c[0], c[2])}      # 글상자가 없는 행의 세로선
        if len({round(c[0]) for c in under}) < 3 or not edge or any(abs(e - r.x0) <= 3 or abs(e - r.x1) <= 3 for e in edge):
            continue
        if any(astride(chars, x, r.y0, r.y1) for x in sorted({c[0] for c in under}) if r.x0 < x < r.x1):
            out.append(tuple(r))
    return out


def cell_texts(tb, chars, data, fixed, over, inner, loose):
    """칸마다 글을 정한다: [(칸 좌표, 글)]. data: PyMuPDF 가 읽은 칸의 글, fixed: 글자를 고친 자리, over: 덧놓은 글상자"""
    found = []   # (칸 좌표, 글)
    for i, row in enumerate(tb.rows):
        ys = [(box[1], box[3]) for box in row.cells if box is not None]
        band = [c for c in chars if ys and min(ys)[0] <= (c[1] + c[3]) / 2 < max(y for _, y in ys)]      # 이 행의 글자
        for j, box in enumerate(row.cells):
            if box is not None:
                own = [r for r in inner if inside(r, box)]
                own = [r for r in own if not any(q is not r and abs(q) > abs(r) and inside(r, q) for q in own)]     # 안쪽 표 속의 표는 그 표의 칸에 표시한다
                near = abreast(band, box, [b for b in loose if not any(inside(b, r) for r in inner)])
                if own or near:
                    t = cell_text(band, box, [(r.y0, NESTED) for r in own], near)
                elif any(pymupdf.Rect(box).intersects(r) for r in over) or any(
                        box[0] <= x < box[2] and box[1] <= y < box[3] for x, y in fixed) or (
                        "\n" in (data[i][j] or "").strip() and odd_lines(band, box)) or (   # 기호·수식을 고친 칸, 첨자나 두 단이 있는 칸
                        misplaced(band, box, data[i][j] or "")):
                    t = cell_text(band, box)
                else:
                    t = (data[i][j] or "").strip()
                found.append((box, number_first(band, box, t)))
    return found


def drop_frames(found, over):
    """칸이 아닌 것을 뺀다: 글상자의 변 때문에 잘게 나뉜 빈 칸, 다른 칸을 품은 바깥 틀, 안쪽 칸과 글이 같은 바깥 칸."""
    # 덧놓은 글상자의 변도 선으로 잡혀 빈 칸이 잘게 나뉜다. 글 없는 그 칸들은 뺀다
    found = [(box, t) for box, t in found if t or not any(min(box[3], r[3]) - max(box[1], r[1]) > 3 for r in over)]
    # 같은 표의 다른 칸을 둘 이상 품은 '…'은 칸이 아니라 바깥 틀이다. 두면 안쪽 칸의 글이 한 번 더 적히고 칸이 겹친다
    # (094번 57쪽, 079번 96쪽). 빼고 남는 자리의 글은 아래의 빈 자리 보충이 행마다 채운다
    def holds(a, b):
        return a[0] - 1 <= b[0] and a[1] - 1 <= b[1] and b[2] <= a[2] + 1 and b[3] <= a[3] + 1

    # 안쪽 칸 하나와 글이 똑같은 바깥 칸도 마찬가지다: 조직도에서 부서 상자와 그 둘레의 빈 자리를 합친 네모(008번 5쪽 '…')
    def echo(a, t):
        return t.strip() and any(b is not a and holds(a, b) and not holds(b, a) and "".join(s.split()) == "".join(t.split()) for b, s in found)

    return [(box, t) for box, t in found if sum(holds(box, b) for b, _ in found if b is not box) < 2 and not echo(box, t)]


def shrink_to_boxes(found, loose, chars):
    """부서 상자가 빈 자리에 떠 있으면 둘레의 빈 자리까지 한 칸이 된다. 여러 행에 걸친 칸에 상자가 하나 있고 글이 모두 그 안에 있으면
    상자만 칸으로 본다 (068번 7쪽 '…', 081번 3쪽 '…')"""
    def own_box(a, t):
        rows = {round(y) for b, _ in found for y in (b[1], b[3]) if a[1] + 3 < y < a[3] - 3}
        near = [b for b in loose if inside(b, a, 0.95) and abs(pymupdf.Rect(b)) < 0.5 * abs(pymupdf.Rect(a))] if t.strip() and len(rows) >= 2 else []
        return next((b for b in near if "".join(cell_text(chars, b).split()) == "".join(t.split())), a)

    return [(own_box(box, t), t) for box, t in found]


def table_grid(page, tb, chars, inner=(), loose=()):
    """표 1개의 격자: (행 수, 열 수, {(행,열):(세로칸,가로칸,글)}, 글 목록). 표가 아니면 None.
    inner: 이 표의 칸 안에 들어 있는 다른 표의 영역. 그 안의 글자는 안쪽 표에만 적는다.
    loose: 이 표의 영역 안에 있지만 어느 표에도 들지 않은 상자(조직도의 부서 상자 등)."""
    data = tb.extract()
    fixed = fixed_points(page)
    over = overlays(page, tb, chars)
    if over:
        chars = [c for c in chars if not any(r[0] <= (c[0] + c[2]) / 2 <= r[2] and r[1] <= (c[1] + c[3]) / 2 <= r[3] for r in over)]
    if inner:
        chars = [c for c in chars if not any(r.x0 <= (c[0] + c[2]) / 2 <= r.x1 and r.y0 <= (c[1] + c[3]) / 2 <= r.y1
                                             for r in inner)]
    found = cell_texts(tb, chars, data, fixed, over, inner, loose)
    found = shrink_to_boxes(drop_frames(found, over), loose, chars)
    if not found:
        return None
    rest = [r for r in inner if not any(inside(r, box) for box, _ in found)]          # 아직 자리를 표시하지 못한 안쪽 표
    rest = [r for r in rest if not any(q is not r and abs(q) > abs(r) and inside(r, q) for q in inner)]
    grid = fill_grid(page, tb, chars, found, loose, rest)
    if grid is None:
        return None
    nr, nc, place, texts, bars, xs, ys = grid
    if bars:
        split = split_tasks(found, xs, ys, bars, chars)
        if split:
            nr, nc, place, texts, _, _, _ = fill_grid(page, tb, chars, split, loose, rest) or grid
        nr, place = bar_rows(nr, place)
    tb._rfp_area = tuple(a if abs(a - b) <= 3 else b for a, b in zip(tb.bbox, (xs[0], ys[0], xs[-1], ys[-1])))
    return nr, nc, place, texts


def astride(chars, x, y0, y1):
    """세로 경계 x 를 가로지르는 낱말(빈칸 없이 이어진 글자들)의 글자들. 추진 체계도의 선 위에 적힌 '…'가
    '자'와 '체공고'로 잘리던 것(034번 7쪽)"""
    lines, out = [], []
    for c in sorted((c for c in chars if c[4].strip() and y0 <= (c[1] + c[3]) / 2 < y1 and abs(c[0] - x) < 200), key=lambda c: c[1] + c[3]):
        if lines and (c[1] + c[3]) / 2 - lines[-1][0] <= 2:
            lines[-1][1].append(c)
        else:
            lines.append([(c[1] + c[3]) / 2, [c]])
    for _, ln in lines:
        run = []
        for c in sorted(ln, key=lambda c: c[0]) + [None]:
            if c and run and c[0] - run[-1][2] <= 0.15 * (c[3] - c[1]):
                run.append(c)
                continue
            out += run if len({(q[0] + q[2]) / 2 < x for q in run}) == 2 else []
            run = [c]
    return out


def fill_grid(page, tb, chars, found, loose=(), inner_tables=()):
    """칸 목록 [(좌표, 글)] 을 행·열 격자에 놓는다: (행 수, 열 수, 자리, 글 목록, 일정표 막대, 열 경계, 행 경계).
    inner_tables: 칸으로 잡히지 않은 자리에 놓인 안쪽 표. 그 자리를 글로 채울 때 자리 표시를 넣는다(056번 47쪽, 043번 74쪽)."""
    xs = snap(edges([b[0] for b, _ in found] + [b[2] for b, _ in found]), [(b[0], b[2]) for b, _ in found], 6)
    ys = snap(edges([b[1] for b, _ in found] + [b[3] for b, _ in found]), [(b[1], b[3]) for b, _ in found], 8)
    nr, nc = len(ys) - 1, len(xs) - 1
    if nr < 1 or nc < 2:
        return None
    place = {}
    texts = []
    for box, t in found:
        r0, r1 = idx(ys, box[1]), idx(ys, box[3])
        c0, c1 = idx(xs, box[0]), idx(xs, box[2])
        if r1 <= r0 or c1 <= c0:
            continue
        texts.append(t)
        place[(r0, c0)] = (r1 - r0, c1 - c0, t)
    # find_tables 가 빈 칸(None)으로 돌려준 자리: 선이 없어 칸으로 인식되지 못한 영역이다.
    # 그 영역에 PDF 글자가 있으면 직사각형으로 묶어 칸을 보충한다 (글자 누락 방지).
    occ = set()
    for (r0, c0), (rs, cs, _t) in place.items():
        for rr in range(r0, r0 + rs):
            for cc in range(c0, c0 + cs):
                occ.add((rr, cc))
    inner = [c for x in (xs[0], xs[-1]) for c in astride(chars, x, ys[0], ys[-1])]      # 표 가장자리를 가로지르는 낱말은 표 밖의 글이다
    chars = [c for c in chars if c not in inner] if inner else chars
    for r in range(nr):
        for c in range(nc):
            if (r, c) in occ:
                continue
            c1 = c + 1
            while c1 < nc and (r, c1) not in occ:
                c1 += 1
            r1 = r + 1   # 라벨과 값이 행마다 짝이 맞도록 세로로는 합치지 않는다
            for rr in range(r, r1):
                for cc in range(c, c1):
                    occ.add((rr, cc))
            hole = (xs[c], ys[r], xs[c1], ys[r1])
            t = cell_text(chars, hole, [(q.y0, NESTED) for q in inner_tables if inside(q, hole)], loose)
            if t:
                place[(r, c)] = (r1 - r, c1 - c, t)
                texts.append(t)
    marks = mark_fills(page, tb, xs, ys, place)
    if marks:
        texts = [v[2] for v in place.values()]
    elif is_sparse([b for b, _ in found], texts, tb.bbox, nc):
        return None
    return nr, nc, place, texts, marks, xs, ys
