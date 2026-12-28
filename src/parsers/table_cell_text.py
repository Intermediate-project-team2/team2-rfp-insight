"""표 칸 안의 글을 읽고, 다음 줄로 넘어간 문장을 잇는다.

PDF 는 칸의 글을 줄 단위 조각으로만 준다. 여기서는 칸 영역 안의 글자를 모아 글을 만들고(cell_text),
첨자·두 단 글머리표처럼 위에서 아래로 그대로 읽으면 안 되는 칸을 가려내고, 넘어간 줄을 한 문장으로 잇는다(reflow_cell).
줄 잇기 규칙(join_wrapped, new_item)은 본문 추출(extract_pdf.py)도 함께 쓴다.
"""
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import line_text, page_blocks  # noqa: E402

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
