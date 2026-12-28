"""일정표 읽기: 막대(칸의 배경색)와 ●▲ 같은 표시를 [작업, 기간] 으로 바꾼다.

막대는 칸의 배경색이라 글만 뽑으면 언제인지가 사라진다. 머리글에 M+1, 3월, 1분기 같은 기간이 이어지는 표를 찾아 바꾼다.
- 작업 이름과 같은 색이면 행 전체를 칠한 것으로 보고 뺀다.
- 한 달이 두 칸이면 전반·후반, 세 칸이나 네 칸이면 초·중반·말, 더 많으면 M+1(2/5) 처럼 적는다. 칸이 몇 주인지는 문서에 없으므로 짐작하지 않는다.
- V1 의 표를 이 규칙이 읽는 칸으로 바꾸는 것은 from_v1.py 의 schedules_of 가 한다.
"""
import re
from collections import Counter

from .text import squash

# 기간을 나타내는 머리글: M+1, M3, 3월, 2주차, 1분기, '24년, 24.7, 상반기 … (띄어쓰기를 뺀 글과 비교한다)
PERIOD = re.compile(r"[MDTW](?:[+-]?\d{1,3})?|\d{1,2}[MWQ]|Q[1-4]|(?:[’'‘]?\d{2,4}[년.])?\d{1,2}(?:월|주차?|개월차?|차월|분기|/4분기)(?:\(.*\))?"
                    r"|[’'‘]?\d{2,4}(?:년도?|\.\d{1,2}\.?)|[상하]반기")
NO_BAR = "원본에 막대 없음"
BULLET = re.compile(r"([□■○●◦•❍❏▪◆▶ㅇ*]|[-–⁃](?=\D)|[oO](?=\s))\s*")
LINE_MARK = re.compile(r"[■▬━─═→←↔⇒⇨➔➢<>=\s-]+")              # 칸마다 이어 적어 막대처럼 쓰는 기호


def grid_of(cells, rows, cols):
    """[(행, 열, 행 수, 열 수, 글, 배경색)]을 행×열로 펼친다. 병합된 칸은 같은 칸을 여러 자리에 놓는다."""
    grid = [[None] * cols for _ in range(rows)]
    for r, c, height, width, text, fill in cells:
        cell = {"r": r, "c": c, "end": c + width - 1, "height": height, "text": " ".join(text.split()), "fill": fill}
        for i in range(r, min(rows, r + height)):
            for j in range(c, min(cols, c + width)):
                grid[i][j] = cell
    return grid


def distinct(cells):
    """병합 때문에 되풀이된 칸을 하나로 줄인다."""
    return list({id(c): c for c in cells if c}.values())


def period_rows(grid):
    """기간이 적힌 머리글의 마지막 행과, 기간이 시작되는 열. 없으면 None"""
    last = first = None
    for i, row in enumerate(grid[:5]):
        cells = [(c["c"], squash(c["text"])) for c in distinct(row)]
        named = [c for c, text in cells if PERIOD.fullmatch(text)]
        plain = [(c, int(text)) for c, text in cells if re.fullmatch(r"\d{1,2}", text)]
        in_turn = len(plain) >= 3 and plain[0][1] == 1 and all(b == a + 1 or b == 1 for (_, a), (_, b) in zip(plain, plain[1:]))
        above = " ".join(c["text"] for r in grid[: i + 1] for c in distinct(r))
        if len(named) >= 3 or in_turn and (first is not None or re.search(r"월|주|일정|\bM\b", above)):
            last, first = i, min(named + [c for c, _ in plain if in_turn] + ([first] if first is not None else []))
    return (last, first) if first else None


def period_names(grid, last, first):
    """열마다 (기간 이름, 그 기간 안의 몇 번째 칸, 칸 수)"""
    names, corner = [], " ".join(c["text"] for row in grid[: last + 1] for c in distinct(row[:first]))
    for j in range(first, len(grid[0])):
        heads = [c for c in distinct(row[j] for row in grid[: last + 1]) if c["text"]
                 and (PERIOD.fullmatch(squash(c["text"])) or not (c["c"] <= first and c["end"] == len(grid[0]) - 1))]   # 모든 열을 덮는 '추진 일정' 같은 제목은 뺀다
        texts, at, size = [c["text"] for c in heads], 1, 1
        if heads and re.fullmatch(r"\d{1,2}", texts[-1]):
            number, above = int(texts.pop()), heads[-2] if len(heads) > 1 else None
            width = above["end"] - above["c"] + 1 if above else 0
            if width == 1:                                        # M 아래에 1 → M1
                texts[-1] += str(number)
            elif above and PERIOD.fullmatch(squash(above["text"])) and "년" not in above["text"]:
                at, size = j - above["c"] + 1, width              # M+1 아래에 1, 2, 3, 4 → 네 칸 가운데 몇 번째
            else:
                texts.append(f"{number}" + next((u for u in "월주" if u in corner), ""))
        elif heads:
            at, size = j - heads[-1]["c"] + 1, heads[-1]["end"] - heads[-1]["c"] + 1
        names.append((" ".join(texts), at, size))
    return names


def part_name(i, k, n):
    """한 기간을 n칸으로 나눈 것 가운데 i~k번째 칸: 전반, 후반, 초, 중반, 말. 다섯 칸부터는 (i/n~k/n)"""
    if (i, k) == (1, n):
        return ""
    if n % 2 == 0 and n <= 4 and (i, k) in ((1, n // 2), (n // 2 + 1, n)):
        return " 전반" if i == 1 else " 후반"
    if n <= 4:
        a, b = ["초" if x == 1 else "말" if x == n else "중반" for x in (i, k)]
        return f" {a}" if a == b else f" {a}~{b}"
    return f"({i}/{n})" if i == k else f"({i}/{n}~{k}/{n})"


def span_text(names, start, end):
    """열 범위를 글로 바꾼다: M+1, M ~ M+2, M+1 후반, M 말 ~ M+2 초"""
    (a, i, n), (b, k, m) = names[start], names[end]
    if a == b:
        return a + part_name(i, k, n)
    whole = i == 1 and k == m                                     # 첫 칸에서 시작해 마지막 칸에서 끝나면 달만 적는다
    left, right = (a, b) if whole else (a + part_name(i, i, n), b + part_name(k, k, m))
    upper = a.rpartition(" ")[0]                                  # '2단계 M13 ~ 2단계 M16'은 '2단계 M13 ~ M16'으로 줄인다
    return f"{left} ~ {right.removeprefix(upper + ' ') if upper else right}"


def read_schedule(grid):
    """일정표이면 [[작업, 기간]]을 돌려준다. 막대(칸의 배경색), ●▲ 같은 표시, 칸에 적힌 글이 놓인 열을 기간으로 바꾼다.
    일정표가 아니면 None, 일정표 같은데 표시를 하나도 찾지 못하면 []"""
    if len(grid) < 3 or not (found := period_rows(grid)):
        return None
    (last, first), body = found, grid[found[0] + 1 :]
    # 첫 기간의 머리글이 '사전 준비'처럼 기간 모양이 아니면 작업 이름 열로 읽힌다. 글 없이 색만 있는 칸이 있으면 그 열부터 기간이다
    first = min([first] + [c["c"] for row in body for c in distinct(row[1:first]) if c["c"] and c["fill"] and not c["text"]])
    names = period_names(grid, last, first)
    if len(body) < 2 or not all(name for name, _, _ in names):
        return None
    inner = [c for c in distinct(c for row in body for c in row[first:]) if c["c"] >= first]
    fills = Counter(c["fill"] for c in inner)
    base = fills.most_common(1)[0][0] if fills and None not in fills and len(fills) > 1 else None   # 모든 칸에 색이 있으면 가장 흔한 색이 바탕이다

    tall = [c for c in inner if c["text"] and c["height"] > max(1, len(body) / 2)]   # 여러 작업에 걸친 칸(예: 안정화)은 따로 적는다
    beside = {}                                                   # 칸마다, 걸쳐 있는 행들의 작업 이름 칸 색
    for row in body:
        for c in distinct(row[first:]):
            beside.setdefault(id(c), {base, None}).update(x["fill"] for x in distinct(row[:first]))
    tasks, stack, bars, notes = [], [], 0, []
    for row in body:
        labels = [c for c in distinct(row[:first]) if c["text"]]
        parts = [c["text"] for c in labels]
        bullet = BULLET.match(parts[-1]) if parts else None
        if bullet:                                                # 글머리표가 바뀌면 한 단계 아래, 앞에 나온 글머리표면 그 단계로 돌아간다
            mark, parts[-1] = bullet[1], parts[-1][bullet.end() :]
            stack = stack[: next((i for i, (m, _) in enumerate(stack) if m == mark), len(stack))]
            parts[-1:] = [name for _, name in stack] + parts[-1:]
            stack.append((mark, parts[-1]))
        elif parts:
            stack = []
        spans = []                                                # [시작 열, 끝 열, 종류, 적힌 글]
        for c in distinct(row[first:]):
            if c["c"] < first or c in tall:
                continue
            start, end = c["c"] - first, c["end"] - first
            words = re.sub(r"^[^\w(\[]+|[^\w)\].%]+$", "", c["text"])
            if c["fill"] not in beside[id(c)]:                    # 작업 이름과 같은 색이면 막대가 아니라 행 전체를 칠한 것이다
                kind = c["fill"]
                if words:
                    notes.append((words, end > start))
                else:
                    bars += 1
            elif words:
                kind = "글"
                notes.append((words, end > start))
            elif c["text"]:
                kind = "선" if LINE_MARK.fullmatch(c["text"]) else "표시"
                bars += 1
            else:
                continue
            if spans and spans[-1][1] == start - 1 and spans[-1][2] == kind and kind not in ("글", "표시"):
                spans[-1][1] = end
                spans[-1][3] = " ".join(filter(None, (spans[-1][3], words)))
            else:
                spans.append([start, end, kind, words])
        when = [span_text(names, a, b) + (f" ({words})" if words else "") for a, b, _, words in spans]
        if not parts and not when:
            continue
        name = " > ".join(parts) or (tasks[-1][0] if tasks else "")
        if tasks and tasks[-1][0] == name:                        # 한 작업이 여러 행에 걸친 경우
            tasks[-1][1] += [w for w in when if w not in tasks[-1][1]]
        else:
            tasks.append([name, when])
    tasks += [[c["text"], [span_text(names, c["c"] - first, c["end"] - first)]] for c in tall]

    if sum(not re.search(r"[가-힣A-Za-z]{2}", words) for words, _ in notes) > (len(notes) + bars) * 0.3:
        return None                                               # 연도별 금액 같은 통계표
    if not bars and not tall and not any(wide for _, wide in notes):
        return None if notes else []                              # 칸마다 글이 하나씩 있는 표는 그냥 읽어도 된다
    # 아래 작업의 이름 앞에 붙은 묶음 이름은 따로 적지 않는다
    return [[name, ", ".join(when) or NO_BAR] for name, when in tasks if when or not any(other.startswith(name + " > ") for other, _ in tasks)]
