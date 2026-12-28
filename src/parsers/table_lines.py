"""쪽에 그려진 선을 읽는다: 가로선·세로선, 점선 칸 경계, 일정표의 시간 축. 좌표 도우미도 여기 둔다.

표 찾기(table_finder.py), 표 다듬기(table_repair.py), 일정표(table_schedule.py), 격자(table_grid.py)가 모두 이 선을 쓴다.
굵은 색 선은 표 선이 아니라 일정 막대일 수 있어, 선을 읽을 때 시간 축과 막대 판정(is_bar_line, frame_lines)이 함께 필요하다.
"""
import bisect
import re
import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import drawings, page_chars  # noqa: E402

TOL = 2.0   # 가장자리 좌표를 같은 선으로 보는 허용 오차(pt)


def edges(vals):
    """가까운 좌표를 하나로 묶어 정렬된 선 목록을 만든다."""
    out = []
    for v in sorted(vals):
        if not out or v - out[-1] > TOL:
            out.append(v)
    return out


def idx(lines, v):
    return min(range(len(lines)), key=lambda i: abs(lines[i] - v))


def snap(lines, spans, limit):
    """limit 보다 좁은 열(행)인데 그 안에만 놓인 칸이 하나도 없으면, 조금 어긋나게 그린 같은 선으로 보고 합친다.
    그대로 두면 표시 열의 ○ 가 옆 열에도 걸치고(066번 86쪽), 이름과 값이 서로 다른 행으로 갈라진다."""
    out, i = list(lines), 0
    while i + 1 < len(out):
        if out[i + 1] - out[i] < limit and not any(idx(out, a) == i and idx(out, b) == i + 1 for a, b in spans):
            out[i:i + 2] = [(out[i] + out[i + 1]) / 2]
        else:
            i += 1
    return out


TIME = re.compile(r"[MNDWT](?:[+\-]?\d{1,3}(?:\.\d)?)?(?:월|개월|일|주)?|\+\d{1,2}(?:\.\d)?(?:월|개월|주)?"
                  r"|\d{1,2}(?:M|W|Q|월|개월|주|주차|차월|개월차|분기|차)|\d{1,3}일|['‘’`]?\d{2}\.\d{1,2}월?|\d/4(?:분기)?|[상중하]순", re.I)
COUNT = re.compile(r"(\d{1,2})(?:[~∼〜\-](\d{1,2}))?")       # 5, 6~7, 8~9, 10 …


def axis_cells(page):
    """글줄을 칸 세로선에서 나눈 조각들: [(높이, [(왼쪽, 오른쪽, 아래, 빈칸을 뺀 글)])]. 낱말로는 칸을 알 수 없는 머리글이 있다:
    '1월2월3월…'은 칸 사이가 좁아 한 낱말로, 'M 1'은 두 낱말로 나온다(022번 9쪽, 035번 5쪽, 019번 6쪽)."""
    cuts = []
    for d in drawings(page):
        for it in d["items"]:
            if it[0] == "l" and d["type"] != "f" and abs(it[1].x - it[2].x) < 0.5:
                cuts.append(((it[1].x + it[2].x) / 2, *sorted((it[1].y, it[2].y))))
            elif it[0] == "re":
                cuts += [(it[1].x0, it[1].y0, it[1].y1), (it[1].x1, it[1].y0, it[1].y1)]
    if len(cuts) < 4:
        return []
    lines = []
    for c in sorted((c for c in page_chars(page) if c[4].strip()), key=lambda c: (c[1] + c[3]) / 2):
        y = (c[1] + c[3]) / 2
        if lines and y - lines[-1][0] <= 3:
            lines[-1][1].append(c)
        else:
            lines.append((y, [c]))
    out = []
    for y, cs in lines:
        xs = sorted({round(x, 1) for x, s, e in cuts if s - 1 <= y <= e + 1})
        parts, at = [], None
        for c in sorted(cs):
            k = bisect.bisect(xs, (c[0] + c[2]) / 2)
            if k != at:
                parts.append([c[0], c[2], c[3], c[4]])
                at = k
            else:
                p = parts[-1]
                parts[-1] = [p[0], max(p[1], c[2]), max(p[2], c[3]), p[3] + c[4]]
        out.append((y, parts))
    return out


def time_axis(page):
    """시간 축이 적힌 줄: [(높이, 왼쪽, 오른쪽, 아래)]. 'M, M+1, M+2 …', '1월 2월 …', '1주 2주 …'처럼 시점이 셋 이상 나란하거나
    1씩 늘어나는 숫자가 넷 이상 나란한 줄. 일정표의 머리글이다."""
    if getattr(page, "_rfp_axis", None) is not None:
        return page._rfp_axis
    lines = []
    for w in sorted(page.get_text("words"), key=lambda w: (w[1] + w[3]) / 2):
        y = (w[1] + w[3]) / 2
        if lines and y - lines[-1][0] <= 3:
            lines[-1][1].append((w[0], w[2], w[3], w[4]))
        else:
            lines.append((y, [(w[0], w[2], w[3], w[4])]))
    out = []
    for y, ws in lines + axis_cells(page):
        ws = sorted(ws)
        hit = [w for w in ws if TIME.fullmatch(w[3])]
        names = {w[3] for w in hit}
        dated = {t for t in names if len(t) > 1}      # 낱글자 M·T·N 만으로는 시점이 아니다 (089번 69쪽 'H O S T N A M E')
        if (len(names) < 3 or len(dated) < 2) and not (len(names) == 2 and all(re.fullmatch(r"[MDW]\+\d{1,2}", t) for t in names)):
            nums = [(w, COUNT.fullmatch(w[3])) for w in ws if re.fullmatch(r"[0-9~∼〜\-]+", w[3])]
            nums = [(w, int(m.group(1)), int(m.group(2) or m.group(1))) for w, m in nums if m]
            steps = sum(b[1] - a[2] == 1 for a, b in zip(nums, nums[1:]))
            hit = [w for w, _, _ in nums] if len(nums) >= 4 and steps >= 0.7 * (len(nums) - 1) else []
        if hit:
            out.append((y, hit[0][0], hit[-1][1], max(w[2] for w in hit)))
    page._rfp_axis = out
    return out


def axis_in(page, box):
    """표 안(또는 바로 위)의 시간 축 가운데 가장 아래 것의 아랫변. 없으면 None."""
    return max((b for y, a, e, b in time_axis(page) if box[1] - 25 <= y <= box[3] and a >= box[0] - 3 and e <= box[2] + 3),
               default=None)


def is_bar_line(d, axis):
    """선으로 그린 일정 막대인가: 색이 있는 굵은 선(3~14pt), 시간 축이 있는 쪽에서는 1.5pt 이상의 뚜렷한 색 선."""
    col, w = d.get("color"), d.get("width") or 0
    if d["type"] != "s" or not col:
        return False
    return (3 <= w <= 14 and max(col) > 0.3) or (axis and 1.5 <= w <= 14 and max(col) - min(col) >= 0.3)


def frame_lines(page):
    """굵은 색 선 가운데 일정 막대가 아니라 칸에 두른 테두리인 것의 도형 번호. 막대는 항목 이름이 적힌 왼쪽 열까지 뻗지 않으므로,
    표의 왼쪽 끝에서 시작하는 선은 테두리다 (074번 8쪽: 세 행을 묶은 파란 테두리를 막대로 보아 두 행이 합쳐지고
    'M ~ M+3' 전체에 ■ 가 찍히던 것)."""
    if getattr(page, "_rfp_frames", None) is not None:
        return page._rfp_frames
    axis, thin, thick = time_axis(page), [], []
    for n, d in enumerate(drawings(page) if axis else ()):
        flat = [sorted((it[1].x, it[2].x)) + [it[1].y] for it in d["items"] if it[0] == "l" and abs(it[1].y - it[2].y) < 0.5]
        if d["type"] == "s" and flat:
            (thick if is_bar_line(d, True) else thin).append((n, flat))
    out = set()
    for n, flat in thick:
        for x0, x1, y in flat:
            left = min((a for _, rows in thin for a, b, _ in rows if abs(b - x1) <= 3 and b - a > 100), default=None)
            if left is not None and abs(left - x0) <= 2 and any(k < y and a - x0 >= 50 for k, a, _, _ in axis):
                out.add(n)
    page._rfp_frames = out
    return out


def dotted_lines(page):
    """점선 칸 경계: 아주 짧은 선 조각 수천 개로 그려져 find_tables 가 선으로 보지 못한다.
    한 줄로 늘어선 조각(8개 이상, 25pt 이상)을 선 하나로 만든다.
    (003번 79쪽 보안 점검표: 9행으로 뭉쳐 'O' 표시와 항목의 짝이 사라지던 것 → 40행,
     068번 40쪽: 점선으로만 그린 '…' 표가 통째로 사라지고 금액이 다음 행의 업체와 붙던 것)"""
    h, v = {}, {}
    for d in drawings(page):
        r = d["rect"]
        if r.width <= 2.5 and r.height <= 2.5 and all(it[0] == "c" for it in d["items"]):      # 동그란 점으로 그린 점선 (071번 47쪽)
            h.setdefault(round((r.y0 + r.y1) / 2, 1), []).append((r.x0, r.x1))
            v.setdefault(round((r.x0 + r.x1) / 2, 1), []).append((r.y0, r.y1))
            continue
        if d["type"] == "f":
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            a, b = it[1], it[2]
            if abs(a.y - b.y) < 0.3 and 0 < abs(a.x - b.x) < 6:
                h.setdefault(round(a.y, 1), []).append(tuple(sorted((a.x, b.x))))
            elif abs(a.x - b.x) < 0.3 and 0 < abs(a.y - b.y) < 6:
                v.setdefault(round(a.x, 1), []).append(tuple(sorted((a.y, b.y))))
    out = []
    for hor, grp in ((True, h), (False, v)):
        for k, segs in grp.items():
            segs.sort()
            s, e, n = segs[0][0], segs[0][1], 1
            for x0, x1 in segs[1:] + [(1e9, 1e9)]:
                if x0 - e <= 3:
                    e, n = max(e, x1), n + 1
                    continue
                if n >= 8 and e - s >= 25:
                    out.append(((s, k), (e, k)) if hor else ((k, s), (k, e)))
                s, e, n = x0, x1, 1
    return out


def rules(page):
    """쪽의 가로선·세로선을 이어 붙여 [(고정 좌표, 시작, 끝)] 으로 돌려준다 (긴 선, 점선, 가는 사각형 모두)."""
    if getattr(page, "_rfp_rules", None) is not None:
        return page._rfp_rules
    h, v = [], []
    grad = gradient_parts(page)
    axis = bool(time_axis(page))
    for n, d in enumerate(drawings(page)):
        if n in grad or is_ornament(d) or (axis and is_bar_line(d, axis) and n not in frame_lines(page)):
            continue
        stroke = d["type"] != "f"
        for it in d["items"]:
            if it[0] == "l" and stroke:
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 0.5:
                    h.append(((a.y + b.y) / 2, *sorted((a.x, b.x))))
                elif abs(a.x - b.x) < 0.5:
                    v.append(((a.x + b.x) / 2, *sorted((a.y, b.y))))
            elif it[0] == "re":
                r = it[1]
                if r.height < 3 <= r.width:
                    h.append(((r.y0 + r.y1) / 2, r.x0, r.x1))
                elif r.width < 3 <= r.height:
                    v.append(((r.x0 + r.x1) / 2, r.y0, r.y1))
                elif stroke:
                    h += [(r.y0, r.x0, r.x1), (r.y1, r.x0, r.x1)]
                    v += [(r.x0, r.y0, r.y1), (r.x1, r.y0, r.y1)]

    def merge(segs):
        rows = []   # 고정 좌표가 1pt 안인 조각끼리 묶는다
        for k, s, e in sorted(segs):
            if rows and k - rows[-1][0] <= 1.0:
                rows[-1][1].append((s, e))
            else:
                rows.append((k, [(s, e)]))
        out = []
        for k, part in rows:
            part.sort()
            s, e = part[0]
            for s2, e2 in part[1:]:
                if s2 - e <= 3:
                    e = max(e, e2)
                else:
                    out.append((k, s, e))
                    s, e = s2, e2
            out.append((k, s, e))
        return [x for x in out if x[2] - x[1] >= 8]

    page._rfp_rules = (merge(h), merge(v))
    return page._rfp_rules


def covered(v, x, y0, y1, part=0.9):
    """세로선이 x(±2) 자리에서 y0~y1 구간의 part 이상을 덮는가."""
    got = sum(max(0, min(e, y1) - max(s, y0)) for k, s, e in v if abs(k - x) <= 2)
    return got >= part * (y1 - y0)


def gradient_parts(page):
    """그러데이션 채움을 이루는 조각들의 도형 번호. 같은 높이(너비)의 조각 10개 이상이 빈틈없이 늘어서고,
    조각이 3pt 보다 가늘거나 색이 조각마다 바뀌는 것. 조각의 변이 칸 경계로 읽히면
    '…'처럼 제목이 글자마다 갈라지거나(010번 4쪽) 제목 행이 다음 행과 합쳐진다(048번 7쪽)."""
    if getattr(page, "_rfp_gradient", None) is not None:
        return page._rfp_gradient
    groups = {}
    for n, d in enumerate(drawings(page)):
        if d["type"] != "f":
            continue
        r = d["rect"]
        if r.height >= 5:
            groups.setdefault(("v", round(r.y0), round(r.y1)), []).append((r.x0, r.x1, n))
        if r.width >= 5:
            groups.setdefault(("h", round(r.x0), round(r.x1)), []).append((r.y0, r.y1, n))
    out = set()
    for part in groups.values():
        if len(part) < 10:
            continue
        part.sort()
        run, end = [part[0]], part[0][1]
        for a in part[1:] + [(1e9, 1e9, -1)]:
            if a[0] - end <= 0.6:
                run.append(a)
                end = max(end, a[1])
                continue
            if len(run) >= 10:
                colors = {tuple(round(v, 3) for v in drawings(page)[n]["fill"] or ()) for _, _, n in run}
                if len(colors) >= 0.5 * len(run) or all(b - a < 3 for a, b, _ in run):
                    out |= {n for _, _, n in run}
            run, end = [a], a[1]
    page._rfp_gradient = out
    return out


def is_ornament(d):
    """표 선이 아닌 작은 채움 도형(로고·그러데이션 띠 조각, 도형으로 그린 글자). 수백 개가 선으로 읽혀 표를 망가뜨린다
    (090번 30쪽: 머리말 띠 조각 500여 개 때문에 요구사항 표 3개가 통째로 사라지던 것,
     079번 47쪽: 도형으로 그린 '…' 글자 획이 선으로 읽혀 한 행이 둘로 갈라지던 것).
    사각형만으로 된 것은 가는 칸 테두리일 수 있어 남긴다."""
    r = d["rect"]
    if r.width >= 30 or r.height >= 30 or all(it[0] == "re" for it in d["items"]):
        return False
    if d["type"] != "s" and r.width < 12 and r.height < 12:
        return True
    return r.width > 2 and r.height > 2 and len(d["items"]) >= 6     # 획이 여럿인 글자 (한 줄로 늘어선 점선은 아니다)


def inside(inner, outer, part=0.8):
    """inner 의 넓이 대부분(part 이상)이 outer 안에 있는가. 안쪽 표가 칸보다 조금 삐져나온 것도 안쪽으로 본다(056번 47쪽)."""
    r = pymupdf.Rect(inner)
    return abs(r) > 0 and abs(r & pymupdf.Rect(outer)) >= part * abs(r)


def ruled(page):
    """쪽에 보이는 가로선 [(y, x0, x1)] 과 세로선 [(x, y0, y1)]. 점선도 넣는다"""
    flat, upright = rules(page)
    dots = dotted_lines(page)
    return (list(flat) + [(a[1], a[0], b[0]) for a, b in dots if a[1] == b[1]],
            list(upright) + [(a[0], a[1], b[1]) for a, b in dots if a[0] == b[0]])


def walled(upright, x0, x1, a, b):
    """높이 a~b 에 세로선이 하나라도 서 있는가"""
    return any(x0 - 3 <= x <= x1 + 3 and min(e, b) - max(s, a) >= 0.5 * (b - a) for x, s, e in upright)
