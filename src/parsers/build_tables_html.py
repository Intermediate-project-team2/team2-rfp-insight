"""PDF 의 표를 원본 셀 좌표 기준 HTML(rowspan/colspan)로 저장한다. 셀 내용을 복제하지 않는다.

사용: python -I -X utf8 src/parsers/build_tables_html.py <데이터 폴더>
출력: data/parsed/tables.jsonl  (표 1개 = 1줄: table_id, doc, page, bbox, n_rows, n_cols, html, text)
"""
import bisect
import html as H
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import median
from types import SimpleNamespace

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_paths as P  # noqa: E402
from glyphs import drawings, fixed_points, line_text, page_blocks, page_chars  # noqa: E402,F401

TOL = 2.0   # 가장자리 좌표를 같은 선으로 보는 허용 오차(pt)


# ---- 줄바꿈(문장이 다음 줄로 넘어간 것) 이어붙이기: 본문과 표 셀이 함께 쓴다
# 글머리표는 HWP 원본 96건에서 줄 머리에 나온 기호를 세어, 새 문단을 시작하는 데만 쓰인 것을 넣었다
# (\uff4f 는 전각 소문자 o: 문단 머리에 4,466번, 문단 가운데에 0번. 042번 71쪽 '…'가 한 줄로 붙던 것)
BULLET = re.compile(r"^\s*(?:[㉠-㉻ⓐ-ⓩ◈○●■□▶▷◆◇▣ㅇ※·•\-–❍❏◦▪✓￮❑☑➔➢►▸‣⦁∙․∘▫∎☞＊◯▹◉▯￭－▢【\u0387❶-❿\uf000\uff4f◎▻⚪⚬၀§—\u2010\u2011⒜-⒵➊-➓]|[oO〇]\s|\*|[①-⑳⑴-⒇]|\(?\d{1,2}[.)]|[가나다라마바사아자차카타파하][.)]|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]\.|\[|<|\||제\d+)")
DOTS = "ㆍ․･‧・"
SENT_END = re.compile(r"(?:[.!?:]|[다함음임됨]\)?|[·…․.]{3,}\s*\d{1,3})\s*$")      # 문장이 끝난 줄, 쪽 번호로 끝난 목차 줄
SPACE_AFTER = re.compile(r"(?:을|를|으로|에서|하며|하고|및)$")   # 공백 정보가 없어도 뒤를 띄울 어절 끝


def join_wrapped(a, b):
    """넘어간 두 줄을 잇는다. PDF 줄 끝에 공백이 있으면 단어 경계, 없으면 한글 단어 중간으로 본다
    (25건 눈 판정 중 22건이 단어 중간. 앞 어절이 조사 등으로 끝나면 띄운다)."""
    if a.endswith(" "):
        return a.rstrip() + " " + b
    if a and b and "가" <= a[-1] <= "힣" and "가" <= b[0] <= "힣" and not SPACE_AFTER.search(a):
        return a + b
    return a + " " + b


def new_item(prev, nxt):
    """다음 줄이 새 항목으로 시작하는가. 글머리표처럼 보여도 앞 문장이 이어지는 두 경우는 새 항목이 아니다.
    괄호 안은 원본이 있는 96건에서 잰 값이다(2026-12-17).
    - 줄이 넘어가며 떨어진 문장 끝 '다.' (042번 38쪽 '…'. 홀로 선 '다.' 108곳은 모두 문장 끝이었고,
      뒤에 글이 이어지는 '다.'는 앞 줄이 한·있·없·니로 끝난 36곳이 모두 문장 끝이었다)
    - 문장 가운데서 넘어간 '제47조' (016번 37쪽 '…'. 본문 207곳 중 202곳, 표 칸 122곳 중 103곳이 이어졌다)"""
    tail = re.match(r"\s*다[.)]\s*(.*)", nxt, re.S)
    if tail and re.search(r"[한있없니]\s*$" if tail.group(1) else r"[가-힣]\s*$", prev):
        return False
    if re.match(r"\s*제\d", nxt):
        return bool(SENT_END.search(prev))
    return bool(BULLET.match(nxt))


def line_places(page):
    """쪽의 줄: {빈칸을 뺀 글: [(왼쪽, 위, 오른쪽, 첫 낱말의 폭)]} 와, 끝에 빈칸 글자가 있는 줄(빈칸을 뺀 글)의 모음."""
    at, spaced = {}, set()
    for blk in page_blocks(page):
        for ln in blk:
            t, cs = line_text(ln), [c for c in ln["chars"] if c[4].strip()]
            if cs:
                key = re.sub(r"\s+", "", t)
                word = cs[min(len(t.split()[0]), len(cs)) - 1]
                at.setdefault(key, []).append((cs[0][0], cs[0][1], cs[-1][2], word[2] - cs[0][0]))
                if t.endswith(" "):
                    spaced.add(key)
    return at, spaced


def wide(text):
    """글의 폭을 한글 글자 수로 어림한 값(영문·숫자·빈칸은 반 글자)."""
    return sum(1 if ord(c) >= 0x1100 else 0.5 for c in text)


def reflow_cell(text, places, spaced):
    """표 칸 안의 줄: 글머리표·문장 끝이 아니고 다음 줄의 첫 낱말이 들어갈 자리가 남지 않은 줄은 다음 줄과 잇는다.
    오른쪽 끝은 그 칸에서 가장 긴 줄로 잡고, 자리를 모르는 줄은 글의 폭이 가장 긴 줄의 75% 를 넘는지로 정한다.
    원본이 있는 96건의 칸 안 줄바꿈 83,105곳에서 재면, 글자 수로 정할 때보다 못 잇는 곳이 4,389 → 3,057로 줄고 잘못 잇는 곳은 2,424 → 2,465로 비슷했다(2026-12-17).
    글자 수로 정하면 영문이 섞인 줄 하나 때문에 꽉 찬 한글 줄이 짧은 줄로 보였다 (013번 54쪽 '…').
    오른쪽 끝에 닿은 줄이 둘 이상인 칸에서는, 끝에 닿은 '…다'·'…함'은 문장 끝이 아니라 잘려 넘어간 낱말이다 (78곳 중 75곳)."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if len(lines) < 2:
        return lines
    spot = [places.get(re.sub(r"\s+", "", x), [None])[0] for x in lines]
    right = max((s[2] for s in spot if s), default=0)
    longest = max(map(wide, lines))
    dots = sum(x[0] in DOTS for x in lines) >= 2       # 가운뎃점으로 시작하는 줄이 둘 이상이면 글머리표로 쓴 것이다
    flush = sum(bool(s) and right - s[2] <= 1 for s in spot) >= 2
    out = [lines[0]]
    for y, x, p, q in zip(lines, lines[1:], spot, spot[1:]):
        a = out[-1]
        full = right - p[2] < q[3] + 4 if p and q else wide(y) >= 0.75 * longest
        cut = flush and p and right - p[2] <= 1 and re.search(r"[다함음임됨]\)?$", a)
        if full and wide(y) >= 8 and not new_item(a, x) and not (dots and x[0] in DOTS) and (cut or not SENT_END.search(a)):
            key = re.sub(r"\s+", "", a)
            tail = " " if any(key.endswith(k) for k in spaced if len(k) >= 6) else ""
            out[-1] = join_wrapped(a + tail, x)
        else:
            out.append(x)
    return out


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


NUMBER = re.compile(r"\(?\d{1,2}[.)]?|[①-⑳]|[가-하][.)]|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ][.)]?")


def number_first(chars, box, text):
    """칸 왼쪽에 번호만 따로 놓이고 이름이 오른쪽에 여러 줄로 놓인 칸의 글을 '…'으로 읽는다.
    (081번 64쪽: '…' → '…')"""
    lines = text.splitlines()
    if len(lines) < 2 or not (any(NUMBER.fullmatch(x.strip()) for x in lines)
                              or any(NUMBER.fullmatch(x.split()[0]) for x in lines[1:] if x.strip())):
        return text
    sel = sorted((c for c in chars if c[4].strip() and box[0] <= (c[0] + c[2]) / 2 < box[2]
                  and box[1] <= (c[1] + c[3]) / 2 < box[3]), key=lambda c: c[0])
    end = None
    for k, c in enumerate(sel):
        if end is not None and c[0] - end > 1.5:
            left = "".join(q[4] for q in sorted(sel[:k], key=lambda q: (round((q[1] + q[3]) / 6), q[0])))
            rest = cell_text(chars, (end + 0.5, *box[1:]))
            # 오른쪽 글에도 번호가 있으면 줄 첫머리가 어긋난 가운데 맞춤일 뿐이다 (072번 41쪽 '…')
            if not NUMBER.fullmatch(left) or any(NUMBER.fullmatch(x.split()[0]) for x in rest.splitlines() if x.strip()):
                return text
            # 번호는 오른쪽 글의 첫 줄이나 세로 가운데에 있어야 한다. 마지막 줄의 번호는 그 줄의 것이다 (048번 23쪽 '7. 기타 - …')
            at, ys = (sel[0][1] + sel[0][3]) / 2, [(c[1] + c[3]) / 2 for c in sel[k:]]
            if at > min(ys) + 3 and abs(at - (min(ys) + max(ys)) / 2) > 0.7 * (sel[0][3] - sel[0][1]):
                return text
            return left + " " + rest
        end = max(end or 0, c[2])
    return text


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


def is_sparse(boxes, texts, bbox, ncol):
    """표가 아니라 그림·구성도의 선이 얽힌 것인가. 열이 8개 이상이고 글이 든 칸이 25% 미만일 때만 따진다.
    실제 칸이 영역을 빈틈없이(95% 이상) 채우면 '…'이므로 남긴다
    (글이 적다는 이유만으로 빈 서식 표와 일정표 50여 개를 버리던 것, 028번 8쪽·095번 3쪽 추진일정 포함)."""
    if ncol < 8 or sum(1 for t in texts if t) / max(len(texts), 1) >= 0.25:
        return False
    area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)
    return area < 0.95 * (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])


def join_small(lines):
    """위·아래 첨자와 작은 글씨를 같은 줄의 큰 글자 사이로 되돌린다: ([줄], 되돌린 것이 있는가). 줄은 [가운데 높이, [글자]].
    높이만 보면 따로 떨어진 줄이 되어 첨자가 다음 줄로 밀리거나(041번 70쪽), 작은 글씨로 쓴 괄호가 뒤로 밀려
    사업명이 '…'로 바뀐다(077번 표지)."""
    def high(ln):
        return max(c[3] - c[1] for c in ln[1])

    def over(a, b, k):       # 두 줄에 가로로 같은 자리에 놓인 글자가 있는가 (좁혀 쓴 글자는 테두리가 서로 겹치므로 가운데 자리로 본다)
        return any(abs(c[0] + c[2] - d[0] - d[2]) / 2 < k * max(c[2] - c[0], d[2] - d[0]) for c in a[1] for d in b[1])

    seen = [[y, [c for c in ln if c[4].strip()], ln] for y, ln in lines]      # [높이, 빈칸 뺀 글자, 모든 글자]
    seen = [ln for ln in seen if ln[1]]
    if len(seen) < 2 or min(map(high, seen)) >= 0.85 * max(map(high, seen)):
        return lines, False
    out, joined = [], False
    for ln in sorted(seen, key=high, reverse=True):
        home = None
        for b in out:
            x0, x1 = min(c[0] for c in ln[1]), max(c[2] for c in ln[1])
            top, low = min(c[1] for c in b[1] if c[3] - c[1] >= 0.9 * high(b)), max(c[3] for c in b[1] if c[3] - c[1] >= 0.9 * high(b))
            if (high(ln) < 0.85 * high(b) and top <= ln[0] <= low and not over(ln, b, 0.25)
                    and min(max(c[0] - x1, x0 - c[2], 0) for c in b[1]) <= high(b)
                    and not any(t is not ln and high(t) < 0.85 * high(b) and top <= t[0] <= low and over(ln, t, 0.5) for t in seen)
                    and (home is None or abs(ln[0] - b[0]) < abs(ln[0] - home[0]))):
                home = b
        if home is None:
            out.append([ln[0], list(ln[1]), list(ln[2])])
        else:
            home[1] += ln[1]
            home[2] += ln[2]
            joined = True
    return ([[ln[0], ln[2]] for ln in out], True) if joined else (lines, False)


def odd_lines(chars, box):
    """줄을 위에서 아래로 그대로 읽으면 안 되는 칸인가: 큰 글자와 한 줄인데 높이가 어긋난 작은 글씨·첨자가 있거나, 글머리표가 두 단으로 놓였다"""
    lines = []
    for c in sorted((c for c in chars if c[4].strip() and box[0] <= (c[0] + c[2]) / 2 < box[2] and box[1] <= (c[1] + c[3]) / 2 < box[3]),
                    key=lambda c: (c[1] + c[3]) / 2):
        y = (c[1] + c[3]) / 2
        if lines and abs(y - lines[-1][0]) <= 3:
            lines[-1][1].append(c)
        else:
            lines.append([y, [c]])
    mixed = any(min(c[3] - c[1] for c in ln) < 0.85 * max(c[3] - c[1] for c in ln) for _, ln in lines)
    return mixed or join_small(lines)[1] or second_column(lines) is not None


def misplaced(chars, box, text):
    """PyMuPDF 가 준 칸의 글을 그대로 쓸 수 없는가. PyMuPDF 는 '_' 을 글자 모양대로 낮은 자리에 있다고 보아 다음 줄이나 아래 칸에 넣는다
    (020번 7·8쪽: '…'이 '…'이 되고 아래 칸이 '_'로 시작하던 것, 094번 39쪽 'magic_quotes_gpc').
    칸 안에 가운데가 놓인 글자들과 낱글자 수가 다른 칸도 자리로 다시 읽는다."""
    here = Counter(c[4] for c in chars if box[0] <= (c[0] + c[2]) / 2 < box[2] and box[1] <= (c[1] + c[3]) / 2 < box[3] and c[4].strip())
    return "_" in here or "_" in text or here != Counter("".join(text.split()))


BULLETS = set("▪•◦○●❍❑▶▷➢✓✔·․ㆍ∙‣◆◇ㅇ")


def second_column(lines):
    """한 칸에 글머리표가 두 단으로 놓이고 다음 줄로 넘어간 글이 있으면 오른쪽 단이 시작하는 x, 아니면 None.
    줄대로 읽으면 두 단의 글이 낱말 가운데서 섞인다 (066번 15쪽 '…').
    넘어간 글이 없으면 줄대로 읽어도 항목이 온전하므로 그대로 둔다 (090번 62쪽)."""
    rows = [sorted((c for c in ln if c[4].strip()), key=lambda c: c[0]) for _, ln in lines]
    rows = [r for r in rows if r]
    if len(rows) < 3 or rows[0][0][4] not in BULLETS:
        return None
    mid = next((b[0] for a, b in zip(rows[0], rows[0][1:]) if b[4] in BULLETS and b[0] - a[2] >= 8), None)
    if mid is None or any(c[0] < mid - 1 < c[2] for r in rows for c in r):
        return None
    left = [r[0] for r in rows if r[0][0] < mid - 1]
    right = [next(c for c in r if c[0] >= mid - 1) for r in rows if r[-1][0] >= mid - 1]
    if any(sum(c[4] in BULLETS and abs(c[0] - x) <= 2 for c in part) < 2 for part, x in ((left, rows[0][0][0]), (right, mid))):
        return None
    return None if all(c[4] in BULLETS for c in left + right) else mid - 1


def cell_text(chars, rect, marks=(), boxes=()):
    """영역 안에 중심점이 있는 글자로 글을 만든다 (find_tables 가 칸으로 인식하지 못한 자리와 안쪽에 표가 든 칸에 사용).
    경계에 걸친 글자는 한쪽에만 들어가고, 공백 글자가 없는 PDF는 글자 간격(글자 높이의 25% 초과)으로 띄어 쓴다.
    marks: [(y, 글)] 그 높이에 끼워 넣을 줄 (안쪽 표 자리 표시).
    boxes: 나란히 놓인 상자들. 같은 높이의 줄을 가로로 이어 읽지 않고 상자마다 따로 읽는다 (035번 67쪽 조직도)."""
    x0, y0, x1, y1 = rect
    sel = sorted((c for c in chars if x0 <= (c[0] + c[2]) / 2 < x1 and y0 <= (c[1] + c[3]) / 2 < y1),
                 key=lambda c: ((c[1] + c[3]) / 2, c[0]))
    marks = list(marks)
    if boxes:
        own, rest = {}, []
        for c in sel:
            hit = [b for b in boxes if b[0] <= (c[0] + c[2]) / 2 < b[2] and b[1] <= (c[1] + c[3]) / 2 < b[3]]
            if hit:
                own.setdefault(min(hit, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])), []).append(c)
            else:
                rest.append(c)
        if len(own) > 1:
            sel = rest
            rows = []                                     # 위 끝이 비슷한 상자끼리 한 줄, 줄 안에서는 왼쪽부터
            for b in sorted(own, key=lambda b: b[1]):
                if rows and b[1] - rows[-1][0][1] <= 6:
                    rows[-1].append(b)
                else:
                    rows.append([b])
            marks += [(row[0][1] + k * 1e-3, cell_text(own[b], b)) for row in rows
                      for k, b in enumerate(sorted(row, key=lambda b: b[0]))]
    lines = []
    for c in sel:
        cy = (c[1] + c[3]) / 2
        if lines and abs(cy - lines[-1][0]) <= 3:
            lines[-1][1].append(c)
        else:
            lines.append([cy, [c]])
    out = []
    lines = join_small(lines)[0]
    x = second_column(lines)
    if x is not None and not marks:                       # 왼쪽 단을 다 읽고 오른쪽 단을 읽는다
        lines = [[n * len(lines) + k, part] for k, (_, ln) in enumerate(sorted(lines, key=lambda q: q[0]))
                 for n, part in enumerate(([c for c in ln if c[0] < x], [c for c in ln if c[0] >= x])) if part]
    for y, mark in marks:
        lines.append([y, mark])
    for _, ln in sorted(lines, key=lambda x: x[0]):
        if isinstance(ln, str):
            out.append(ln)
            continue
        text, prev = "", None
        for c in sorted(ln, key=lambda c: c[0]):
            if prev and c[4] == prev[4] and abs(c[0] - prev[0]) < 1:   # 겹쳐 그린 장식 글자
                continue
            if prev and c[0] - prev[2] > 0.25 * (c[3] - c[1]) and c[4] != " " and not text.endswith(" "):
                text += " "
            text += c[4]
            prev = c
        out.append(re.sub(" +", " ", text).strip())
    return "\n".join(x for x in out if x)


def table_bbox(page, tb):
    """표 영역: 격자로 옮긴 칸들이 차지한 자리(table_grid 가 적어 둔다).
    조직도는 큰 틀 안에 상자가 떠 있어 맨 위 상자가 격자에 들지 않는다. 틀 전체를 표 영역으로 보면 그 상자의 글은 표에도 본문에도 남지 않을 수
    있다: 같은 말('…')이 다른 칸에 있으면 표에 있는 글로 보고 본문에서 뺐다(008번 59쪽 등 조직도 6쪽, 2026-12-17).
    PyMuPDF 가 '…'로 분류한 것은 붙이지 않는다: 표본 59건을 보니 대부분 표 위의 제목 줄이라
    표에 섞였다(2026-12-16). 그 글은 본문에 그대로 남는다."""
    return pymupdf.Rect(getattr(tb, "_rfp_area", None) or tb.bbox)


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


def inside(inner, outer, part=0.8):
    """inner 의 넓이 대부분(part 이상)이 outer 안에 있는가. 안쪽 표가 칸보다 조금 삐져나온 것도 안쪽으로 본다(056번 47쪽)."""
    r = pymupdf.Rect(inner)
    return abs(r) > 0 and abs(r & pymupdf.Rect(outer)) >= part * abs(r)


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


def ruled(page):
    """쪽에 보이는 가로선 [(y, x0, x1)] 과 세로선 [(x, y0, y1)]. 점선도 넣는다"""
    flat, upright = rules(page)
    dots = dotted_lines(page)
    return (list(flat) + [(a[1], a[0], b[0]) for a, b in dots if a[1] == b[1]],
            list(upright) + [(a[0], a[1], b[1]) for a, b in dots if a[0] == b[0]])


def walled(upright, x0, x1, a, b):
    """높이 a~b 에 세로선이 하나라도 서 있는가"""
    return any(x0 - 3 <= x <= x1 + 3 and min(e, b) - max(s, a) >= 0.5 * (b - a) for x, s, e in upright)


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


FILL_MAX = 30   # 합쳐진 칸의 값을 빈 자리에 채워 넣는 최대 글자 수 (짧은 분류명만)


def table_html(g):
    """격자를 HTML 표로. 글자도 선도 없는 빈 자리 역시 <td></td> 로 적는다 (빼면 그 뒤 칸이 왼쪽 열로 밀린다)."""
    nr, nc, place, texts = g
    covered = set()
    rows = []
    for r in range(nr):
        tds = []
        for c in range(nc):
            if (r, c) in covered:
                continue
            if (r, c) in place:
                rs, cs, t = place[(r, c)]
                for rr in range(r, r + rs):
                    for cc in range(c, c + cs):
                        if (rr, cc) != (r, c):
                            covered.add((rr, cc))
                attrs = (f' rowspan="{rs}"' if rs > 1 else "") + (f' colspan="{cs}"' if cs > 1 else "")
                tds.append(f"<td{attrs}>{H.escape(t).replace(chr(10), '<br>')}</td>")
            else:
                tds.append("<td></td>")
        rows.append("<tr>" + "".join(tds) + "</tr>")
    flat = " ".join(t for t in texts if t)
    return "<table>" + "".join(rows) + "</table>", nr, nc, flat


def table_markdown(page, g):
    """검색에 쓰이는 본문용 표 글자. HTML 표와 같은 격자에서 만든다.
    합쳐진 칸: 짧은 분류명(30자 이하)은 덮은 칸마다 채우고, 긴 글은 첫 칸에만 둔다. 셀 안 줄바꿈은 <br>."""
    nr, nc, place, _ = g
    grid = [["" for _ in range(nc)] for _ in range(nr)]
    places = line_places(page)
    for (r0, c0), (rs, cs, t) in place.items():
        t = "<br>".join(reflow_cell(t, *places)).replace("|", "/")
        for rr in range(r0, r0 + rs):
            for cc in range(c0, c0 + cs):
                grid[rr][cc] = t if ((rr, cc) == (r0, c0) or (len(t.replace("<br>", "")) <= FILL_MAX and NESTED not in t)) else ""
    # 새 글이 하나도 시작하지 않는 줄(빈 칸뿐이거나, 위에서 내려온 분류명만 되풀이되는 줄)은 적지 않는다. HTML 에는 그대로 있다
    fresh = {r0 for (r0, _), (_, _, t) in place.items() if t.strip()}
    return "\n".join("| " + " | ".join(row) + " |" for r, row in enumerate(grid) if r in fresh)


def main(root: Path, start: int = 1, end: int = 10**6) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    pdfs = sorted(((unicodedata.normalize("NFC", p.stem), p) for p in (root / P.PDF).glob("*.pdf")))
    out = root / P.TABLES
    n = 0
    # 이어쓰기: 시작 문서 번호 이상의 기존 줄은 지우고 그 뒤에 덧붙인다 (메모리 때문에 문서 묶음별로 나눠 실행)
    keep = []
    if out.exists():
        keep = [l for l in out.open(encoding="utf-8") if int(json.loads(l)["table_id"][:3]) < start]
    with out.open("w", encoding="utf-8") as f:
        f.writelines(keep)
        for no, (doc, path) in enumerate(pdfs, 1):
            if no < start or no > end:
                continue
            d = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
            for pi, page in enumerate(d):
                k = 0
                for tb, g in page_tables(page):
                    k += 1
                    n += 1
                    h, nr, nc, flat = table_html(g)
                    f.write(json.dumps({"table_id": f"{no:03d}_p{pi + 1:03d}_t{k:02d}", "doc": doc, "page": pi + 1,
                                        "bbox": [round(v, 1) for v in table_bbox(page, tb)], "n_rows": nr, "n_cols": nc,
                                        "html": h, "text": flat, "method": "pymupdf.find_tables+cell_geometry"},
                                       ensure_ascii=False) + "\n")
            d.close()
            del d
            print(no, flush=True)
    print("표", n, "개 ->", out)


if __name__ == "__main__":
    a = sys.argv
    main(Path(a[1]), int(a[2]) if len(a) > 2 else 1, int(a[3]) if len(a) > 3 else 10**6)
