"""글꼴 전용 코드로 적혀 깨져 나오는 글자를 보통 글자로 바꾸고, 한컴 수식의 분수를 한 줄로 편다.

PDF 에는 글자 모양과 글자 코드가 따로 들어 있다. 기호 글꼴(Wingdings)과 한컴 수식 글꼴은 자기만의 코드를 써서
그대로 뽑으면 글머리표 '❍'가 'm'으로, 가격평가 산식의 '80%'가 읽을 수 없는 코드 3개로 나온다.
아래 대응표는 100개 PDF 에 실제로 쓰인 것만, 쪽 그림과 하나씩 대조해 적었다(2026-12-16).

한컴 전용 기호는 모두 같은 코드(U+F000)로 나오므로 글자 모양으로 알아낸다(glyph_shape.py).

쓰는 곳: extract_pdf.py(본문), build_tables_html.py(표 칸), restore_spacing.py(HWP 원본의 기호)
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyph_shape import symbol  # noqa: E402

SYMBOL_FONT = re.compile(r"wingding|webding", re.I)
EQUATION_FONT = re.compile(r"hwpEQ|HancomEQN", re.I)

# Wingdings 글자 (글꼴 이름이 맞을 때만 바꾼다)
SYMBOL = {
    "m": "❍", "Ÿ": "•", "\uf09f": "•", "§": "▪", "ü": "✓", "è": "➔", "ž": "·", "¡": "○",
    "n": "■", "q": "❑", "þ": "☑", "¨": "□", "\uf02a": "□", "Œ": "❶", "\x04": "❷", "Ž": "❸",
    "…": "⑤",
}
# 글꼴과 상관없이 바꾸는 것: 부드러운 붙임표(글머리 '-'), 옛한글 자모로 적힌 가운뎃점·동그라미, 폭 없는 빈칸, 한컴의 '한'(옛한글)·'따'
COMMON = {"\u00ad": "-", "\u119e": "·", "\u110b": "ㅇ", "\u3181": "ㅇ", "\u200b": "", "\uf53a": "한", "\ue3e5": "따"}
# 빈칸으로 쓰인 글자(한글의 고정 폭 빈칸 등), 낱자로 흩어진 옛한글 자모(원문의 오타: 056번 50쪽)
COMMON.update({"\x01": " ", "\xa0": " ", "\u3000": " ", "\u115f": "", "\u116f": "ㅝ", "\u1165": "ㅓ", "\u11ab": "ㄴ"})
# 옆 글자에 겹쳐 찍히는 글자: 서식의 '○○부문'(003번 66쪽), 방점으로 쓴 가운뎃점(068번 3쪽 '…'), 잘못 들어간 따옴표(065번 19쪽)
COMMON.update({"\u20dd": "○", "\u302e": "·", "\u0312": ""})

UNKNOWN = "\uf000"     # 한컴 전용 기호. 글자 모양으로 알아내고(glyph_shape.py), 모르는 모양이면 HWP 원본에서 찾는다(restore_spacing.py)
# HWP 원본에 적힌 한컴 전용 기호와 기호 글꼴 코드 -> 보통 글자
HWP_SYMBOL = {
    0xF000E: "「", 0xF001B: "」", 0xF0035: "↑", 0xF003A: "↑", 0xF006F: "◈", 0xF007E: "➡",
    0xF0099: "(인)", 0xF012B: "(인)", 0xF01F5: "[나]", 0xF02D0: "[3]",
    0xF02EC: "◇", 0xF02EF: "◆", 0xF02FB: "▸", 0xF02FC: "►", 0xF03C5: "□", 0xF03DA: "□",
    0xF080F: "-", 0xF0832: "=", 0xF0852: "“", 0xF0853: "”", 0xF0854: "『", 0xF0855: "』",
    0x10101: "·", 0x10A50: "·",
    0xF06D: "❍", 0xF09F: "•", 0xF0FC: "✓", 0xF0E8: "➔", 0xF0A7: "▪", 0xF09E: "·", 0xF0A1: "○", 0xF071: "❑",
    0xF0FE: "☑", 0xF06E: "■", 0xF0A8: "□", 0xF08C: "❶", 0xF08D: "❷", 0xF08E: "❸", 0xF085: "⑤", 0xF53A: "한",
    0xE045: ")",
}
HWP_SYMBOL.update({0xF02B1 + i: f"[{i + 1}]" for i in range(9)})                                # 네모 안 1~9
HWP_SYMBOL.update({0xF009B + i: f"[{c}]" for i, c in enumerate("가나다라마바사아자차카타파하")})     # 네모 안 가~하
OLD_HANGUL = (("\u1112\u119e\u11ab", "한"), ("\u1104\u119e", "따"),
              ("\u115f\u116f\u11ab", "ㅝㄴ"), ("\u115f\u1165\u11ab", "ㅓㄴ"))

# 옛한글 한 글자는 PDF 에 기호 하나로 남는다. HWP 원본에서도 한 글자로 묶어 짝을 맞춘다
HWP_SYMBOL.update({0xE900 + i: b for i, (_, b) in enumerate(OLD_HANGUL)})

RING = "\u20dd"                                                           # 앞뒤 글자에 덧씌우는 원
BAR = "\ue06d"                                                             # 분수선
EQUATION = {chr(0xE034 + i): str((i + 1) % 10) for i in range(10)}         # 1~9, 0
EQUATION.update({chr(0xE000 + i): chr(65 + i) for i in range(26)})         # A~Z
EQUATION.update({chr(0xE0E5 + i): chr(97 + i) for i in range(26)})         # a~z
EQUATION.update({
    "\ue042": "%", "\ue043": "*", "\ue044": "(", "\ue045": ")", "\ue046": "-", "\ue047": "=", "\ue048": "+",
    "\ue049": "[", "\ue04a": "]", "\ue05c": "√", "\ue067": "∑",
    "\ue100": "[", "\ue102": "]", "\ue101": "", "\ue103": "", "\ue104": "", "\ue105": "",   # 큰 대괄호는 세 조각이다
})


OPEN, CLOSE = "×=([+-/", ")]×+=-/"         # 뒤에(앞에) 식이 이어지는 기호


def fix_char(c, font):
    """글자 1개를 보통 글자로. 대응이 없으면 그대로."""
    if EQUATION_FONT.search(font):
        return EQUATION.get(c, c)
    if SYMBOL_FONT.search(font) and c in SYMBOL:
        return SYMBOL[c]
    return COMMON.get(c, c)


def plain(text):
    """HWP 원본 글의 한컴 전용 기호를 보통 글자로 바꾼다."""
    return join_old(text).translate(HWP_SYMBOL).translate({0x119E: "·", 0x3181: "ㅇ", 0x200B: None, 0xAD: "-", 0x20DD: "○", 0x302E: "·", 0x312: None})


def join_old(text):
    """자모로 흩어진 옛한글을 한 글자(임시 코드)로 묶는다."""
    for i, (a, _) in enumerate(OLD_HANGUL):
        text = text.replace(a, chr(0xE900 + i))
    return text


def drawings(page):
    """쪽의 도형 목록. 여러 함수가 쓰므로 한 번만 읽는다."""
    if getattr(page, "_rfp_drawings", None) is None:
        page._rfp_drawings = page.get_drawings()
    return page._rfp_drawings


def _cx(c):
    return (c["x0"] + c["x1"]) / 2


def _cy(c):
    return (c["y0"] + c["y1"]) / 2


def _rows(chars, gap=4.0):
    """글자를 높이(세로 중심)가 비슷한 줄로 묶는다."""
    out = []
    for c in sorted(chars, key=_cy):
        if out and _cy(c) - _cy(out[-1][-1]) <= gap and _cy(c) - _cy(out[-1][0]) <= 1.5 * gap:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def _text(chars):
    return "".join(c["c"] for c in sorted(chars, key=lambda c: c["x0"]) if c["c"].strip())


def _wrap(t):
    """분자·분모에 셈 기호가 있으면 괄호로 묶는다."""
    return f"({t})" if re.search(r"[+\-−–×/]", t) and not (t[0] == "(" and t.find(")") == len(t) - 1) else t


def _spread(text, x0, x1, y, size=11.0):
    """한 줄로 편 글자들을 원래 자리(x0~x1, 높이 y)에 고르게 놓는다."""
    w = (x1 - x0) / max(len(text), 1)
    return [{"c": ch, "raw": ch, "eqfont": False, "x0": x0 + i * w, "x1": x0 + (i + 1) * w,
             "y0": y - size / 2, "y1": y + size / 2} for i, ch in enumerate(text)]


def _parts(chars, x0, x1, y):
    """높이 y 의 분수선 위(분자)와 아래(분모)에 놓인 글자들"""
    near = [c for c in chars if c["raw"] != BAR and c["c"].strip() and x0 - 1 <= _cx(c) <= x1 + 1]
    return [c for c in near if 0 < y - _cy(c) <= 14], [c for c in near if 0 < _cy(c) - y <= 14]


def fraction_bars(page, chars):
    """분수선 [(x0, x1, 높이, 글자 또는 None)]. 수식 글꼴의 글자로 그린 것과 가는 선으로 그린 것(015번 28쪽, 048번 73쪽) 두 가지다."""
    out = []
    for c in chars:
        if c["raw"] == BAR and c["eqfont"] and not any(s["c"] == "√" and -3 <= c["x0"] - s["x1"] <= 3 for s in chars):
            out.append((c["x0"], c["x1"], c["y0"] + 0.795 * (c["y1"] - c["y0"]) - 7))         # 선이 그려진 높이(어림)
    if not any(c["c"] == "×" for c in chars):
        return out
    left, right = [c for c in chars if c["c"] in "×=(["], [c for c in chars if c["c"] in "×)]"]
    for d in drawings(page):
        for it in d["items"]:
            if it[0] == "l" and abs(it[1].y - it[2].y) < 0.3:
                (x0, x1), y = sorted((it[1].x, it[2].x)), it[1].y
            elif it[0] == "re" and it[1].height < 1.2:
                x0, x1, y = it[1].x0, it[1].x1, (it[1].y0 + it[1].y1) / 2
            else:
                continue
            # 선과 같은 높이의 왼쪽에 '×(' 나 오른쪽에 ')' 가 있어야 분수선이다 (밑줄·표 선과 구별)
            if (not 20 <= x1 - x0 <= 400 or any(abs(x0 - a) < 3 and abs(x1 - b) < 3 and abs(y - k) < 4 for a, b, k in out)
                    or not (any(abs(_cy(c) - y) <= 4 and -2 <= x0 - c["x1"] <= 12 for c in left)
                            or any(abs(_cy(c) - y) <= 4 and -2 <= c["x0"] - x1 <= 12 for c in right))):
                continue
            up, down = _parts(chars, x0, x1, y)
            if len(up) < 2 or len(down) < 2 or min(y - _cy(c) for c in up) < 3 or min(_cy(c) - y for c in down) < 3:
                continue
            ends = [c for c in chars if c["c"].strip() and not x0 - 1 <= _cx(c) <= x1 + 1
                    and (abs(_cy(c) - _cy(up[0])) < 2 or abs(_cy(c) - _cy(down[0])) < 2)
                    and (0 <= x0 - c["x1"] < 3 or 0 <= c["x0"] - x1 < 3) and c["c"] not in "()[]×"]
            if not ends:                   # 글이 선 밖으로 이어지면 밑줄이다
                out.append((x0, x1, y))
    return out


def _linked(a, b):
    """가로로 이웃한 글자 a, b 가 한 식으로 이어지는가. '×(' 처럼 뒤에 식이 와야 하는 기호 옆은 조금 떨어져도 잇는다."""
    gap = b["x0"] - a["x1"]
    return gap <= 12 or (gap <= 40 and (a["c"] in OPEN or b["c"] in CLOSE))


def equation_lines(lines, bars):
    """분수선마다 분자·분모가 든 줄과, 그 옆으로 이어지는 줄(식의 앞뒤 줄)에 eq 표시를 한다."""
    for x0, x1, y in bars:
        part = {id(c) for side in _parts([c for ln in lines for c in ln["chars"]], x0, x1, y) for c in side}
        ends = [{"c": " ", "x0": x0, "x1": x1}, {"c": " ", "x0": x0, "x1": x1}]       # 지금까지 이어진 식의 왼쪽 끝, 오른쪽 끝
        rows = []
        for ln in lines:
            if any(id(c) in part for c in ln["chars"]):
                ln["eq"] = True
            row = [c for c in ln["chars"] if c["c"].strip() and id(c) not in part and abs(_cy(c) - y) <= 5]
            if row:
                rows.append((min(row, key=lambda c: c["x0"]), max(row, key=lambda c: c["x1"]), ln))
        more = True
        while more:
            more = False
            for item in list(rows):
                first, last, ln = item
                if last["x1"] <= ends[0]["x0"] + 3 and _linked(last, ends[0]):
                    ends[0] = first
                elif first["x0"] >= ends[1]["x1"] - 3 and _linked(ends[1], first):
                    ends[1] = last
                else:
                    continue
                ln["eq"] = more = True
                rows.remove(item)


def flatten(chars, bars):
    """한컴 수식의 분수를 '…'로 편다.
    (007번 117쪽 가격평가 산식: '…' → '…')"""
    chars, flat = [c for c in chars if c["raw"] != BAR], []
    for x0, x1, y in bars:
        num, den = _parts(chars, x0, x1, y)
        if not num or not den:
            continue
        used = {id(c) for c in num + den}
        chars = [c for c in chars if id(c) not in used
                 and (c["c"].strip() or not x0 <= _cx(c) <= x1 or abs(_cy(c) - y) > 14)]       # 분자·분모 안의 빈칸도 뺀다
        flat += _spread(f"{_wrap(_text(num))}/{_wrap(_text(den))}", x0, x1, y)
    for c in chars:                # 같은 식의 괄호·등호·아래첨자를 가까운 분수선 높이에 맞춘다
        near = [b for b in bars if abs(_cy(c) - b[2]) <= (10 if c["c"] in "[]" else 8)]
        if near and (c["eqfont"] or c["c"] in "()[]×=+-"):
            y = min(near, key=lambda b: max(b[0] - c["x1"], c["x0"] - b[1]))[2]
            c["y0"], c["y1"] = y - 5.5, y + 5.5
    chars += flat
    for s in [c for c in chars if c["c"] == "∑" and c["eqfont"]]:              # 합 기호의 범위: ∑(k=1~n)
        near = [c for c in chars if c is not s and c["eqfont"] and c["y1"] - c["y0"] < 9 and s["x0"] - 6 <= _cx(c) <= s["x1"] + 6]
        low = [c for c in near if s["y1"] - 5 <= _cy(c) <= s["y1"] + 9]
        top = [c for c in near if s["y0"] - 9 <= _cy(c) <= s["y0"] + 4]
        if low and top:
            used = {id(c) for c in low + top} | {id(s)}
            chars = [c for c in chars if id(c) not in used] + _spread(f"∑({_text(low)}~{_text(top)})", s["x0"], s["x1"], _cy(s))
    return chars


CIRCLE, BOX = "\u25ef\u25cb\u3007", "\u25a1\u2610"          # 동그라미, 네모
CHECK = re.compile("[\u221a\u2228\u02c7\u2713\u2714vV]")                # 네모에 겹쳐 친 표시


def overlaid(lines):
    """도형 글자 위에 다른 글자를 겹쳐 쓴 것을 한 글자로 바꾼다. 바꾼 자리 [(x, y)] 를 돌려준다.
    네모 + V 는 '선택함'(069번 43쪽 '…' → '…'), 동그라미 + 6 은 ⑥, 동그라미 + 1-1 은 (1-1).
    도형만 따로 한 줄이면 바꾼 글자를 겹쳐 쓴 글자의 자리에 넣는다 (026번 20쪽 '…', 053번 42쪽 '…'으로 나뉘던 것)."""
    chars = [c for ln in lines for c in ln["chars"] if c["c"].strip()]
    alone = {id(c[0]) for c in ([c for c in ln["chars"] if c["c"].strip()] for ln in lines) if len(c) == 1}
    out = []
    for s in chars:
        if len(s["c"]) != 1 or s["c"] not in CIRCLE + BOX:
            continue
        w, h = s["x1"] - s["x0"], s["y1"] - s["y0"]
        over = sorted((c for c in chars if c is not s and c["c"] and c["c"] not in CIRCLE + BOX
                       and s["x0"] - 0.05 * w <= _cx(c) <= s["x1"] + 0.05 * w and abs(_cy(c) - _cy(s)) <= 0.35 * h),
                      key=lambda c: c["x0"])
        t = "".join(c["c"] for c in over)
        if not t or len(t) > 4:
            continue
        if s["c"] in BOX:
            if not CHECK.fullmatch(t):
                continue
            new = "\u2611"
        elif t.isdigit() and 1 <= int(t) <= 20:
            new = chr(0x245f + int(t))
        else:
            new = f"({t})"
        if id(s) in alone:
            over[0].update(s)
            s, over = over[0], [s] + over[1:]
        s["c"] = new
        for c in over:
            c["c"] = ""
        out.append((_cx(s), _cy(s)))
    for ln in lines if out else ():
        ln["chars"] = [c for c in ln["chars"] if c["c"] or c["raw"] == BAR]
    return out


def shadows(lines):
    """같은 글자를 조금씩 어긋나게 겹쳐 그린 장식(그림자·윤곽)에서 맨 위(마지막)에 그린 글자만 남긴다. 뺀 자리 [(x, y)] 를 돌려준다.
    (089번 1쪽 표지: 그림자까지 읽어 '…'가 되던 것)"""
    seen, out = {}, []
    for ln in reversed(lines):
        kept = []
        for c in reversed(ln["chars"]):
            x, y, w, h = _cx(c), _cy(c), c["x1"] - c["x0"], c["y1"] - c["y0"]
            if not c["c"].strip() or w < 1:
                kept.append(c)
                continue
            k = (c["c"], int(x // 12), int(y // 12))
            near = (p for i in (-1, 0, 1) for j in (-1, 0, 1) for p in seen.get((k[0], k[1] + i, k[2] + j), ()))
            if any(abs(x - a) < 0.45 * w and abs(y - b) < 0.3 * h and abs(h - q) < 0.1 * h for a, b, q in near):
                out.append((x, y))
                continue
            seen.setdefault(k, []).append((x, y, h))
            kept.append(c)
        ln["chars"] = kept[::-1]
    return out


def drawn_marks(page, lines):
    """글자가 아니라 도형(흰 네모와 어긋난 검은 네모)으로 그린 글머리표를 '❏' 로 적는다. 넣은 자리 [(x, y)] 를 돌려준다.
    (070번 10쪽: 글머리표가 글자로 남지 않아 추진전략 네 항목이 한 문장으로 붙던 것. 064·070·071·078번에 있다)"""
    box = {True: [], False: []}
    for d in drawings(page):
        r, f = d["rect"], d.get("fill")
        if f and 8 <= r.width <= 18 and 8 <= r.height <= 18 and (min(f) > 0.95 or max(f) < 0.4):
            box[min(f) > 0.95].append(r)
    out = []
    for r in box[True]:
        if not any(1 <= q.x0 - r.x0 <= 4 and 0.5 <= q.y0 - r.y0 <= 4 and abs(q.width - r.width) < 1.5 and abs(q.height - r.height) < 1.5
                   for q in box[False]):
            continue
        x, y = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
        if any(abs(x - a) < 2 and abs(y - b) < 2 for a, b in out):
            continue
        row = [(min(c["x0"] for c in ln["chars"] if c["c"].strip()), ln) for ln in lines
               if ln["bbox"][1] <= y <= ln["bbox"][3] and any(c["c"].strip() for c in ln["chars"])]
        near = [q for q in row if -2 <= q[0] - r.x1 <= 14]
        if not near:
            continue
        ln = min(near, key=lambda q: q[0])[1]
        first = next(c for c in ln["chars"] if c["c"].strip())
        y0, y1 = first["y0"], first["y1"]
        new = [{"c": ch, "raw": ch, "x0": a, "y0": y0, "x1": b, "y1": y1, "eqfont": False}
               for ch, a, b in (("❏", r.x0, r.x1 - 1), (" ", r.x1 - 1, first["x0"]))]
        ln["chars"] = new + ln["chars"][ln["chars"].index(first):]
        b = ln["bbox"]
        ln["bbox"] = (min(b[0], r.x0), b[1], b[2], b[3])
        out.append((x, y))
    return out


PAGE_NUM = re.compile(r"\s*-\s*\d{1,3}\s*-\s*")          # '- 39 -' 처럼 쪽 아래(위)에 적힌 쪽 번호


def take_page_numbers(page, lines):
    """쪽 번호 줄을 뺀다. 표가 쪽 끝까지 내려온 쪽에서는 번호가 마지막 칸의 글에 섞인다(088번 41쪽 '…').
    번호의 자리는 page_numbers() 로 볼 수 있다. 뺀 글자의 자리 [(x, y)] 를 돌려준다."""
    h, out = page.rect.height, []
    page._rfp_numbers = []
    for ln in lines:
        y = (ln["bbox"][1] + ln["bbox"][3]) / 2
        if (y > 0.88 * h or y < 0.08 * h) and PAGE_NUM.fullmatch("".join(c["c"] for c in ln["chars"])):
            page._rfp_numbers.append(ln["bbox"])
            out += [(_cx(c), _cy(c)) for c in ln["chars"]]
            ln["chars"] = []
    return out


def page_numbers(page):
    """쪽 번호가 적힌 자리 [사각형]"""
    page_blocks(page)
    return page._rfp_numbers


def rings(page, origin):
    """같은 자리에 겹쳐 찍힌 원의 수. 글자를 꺼낼 때는 겹친 것이 하나로 합쳐진다."""
    if getattr(page, "_rfp_rings", None) is None:
        page._rfp_rings = [c[2] for s in page.get_texttrace() for c in s["chars"] if c[0] == ord(RING)]
    return max(1, sum(abs(x - origin[0]) < 0.5 and abs(y - origin[1]) < 0.5 for x, y in page._rfp_rings))


WORD_GAP = 0.3


def add_spaces(chars):
    """빈칸 글자를 적지 않고 자리만 띄운 곳에 빈칸을 넣는다. 넣은 자리 [(x, y)] 를 돌려준다.
    (040번 88쪽 '…'가 '…'로 붙던 것. PyMuPDF 는 한글 뒤에 빈칸을 채워 주지 않는다)
    글자 크기의 30% 넘게 벌어진 곳을 빈칸으로 본다. HWP 원본이 있는 96개 문서에서 이런 곳의 97~99%가 실제 빈칸이고,
    20% 아래에서는 절반이 안 된다. 자간을 고르게 벌려 쓴 낱말을 나누지 않도록 그 줄의 가장 좁은 간격은 빼고 잰다."""
    seen = [c for c in chars if c["c"].strip()]
    gaps = [b["x0"] - a["x1"] for a, b in zip(seen, seen[1:])]
    out, points = chars[:1], []
    for a, b in zip(chars, chars[1:]):
        if (a["c"].strip() and b["c"].strip() and not a["eqfont"] and not b["eqfont"] and "size" in a and "size" in b
                and b["x0"] - a["x1"] - max(0, min(gaps)) > WORD_GAP * b["size"]):
            out.append({"c": " ", "raw": " ", "x0": a["x1"], "y0": a["y0"], "x1": b["x0"], "y1": a["y1"], "eqfont": False})
            points.append((_cx(out[-1]), _cy(out[-1])))
        out.append(b)
    chars[:] = out
    return points


def span_chars(page, s, chars, points):
    """조각(span) 하나의 글자를 고쳐 줄의 글자 목록 chars 에 더한다. 고친 자리는 points 에 더한다."""
    if s["size"] < 3.5:                        # 눈에 보이지 않게 작게 적어 둔 글 (041번 105쪽 제목 앞의 '…')
        points.extend(((q["bbox"][0] + q["bbox"][2]) / 2, (q["bbox"][1] + q["bbox"][3]) / 2) for q in s["chars"])
        return
    eqfont = bool(EQUATION_FONT.search(s["font"]))
    for ch in s["chars"]:
        c, (x0, y0, x1, y1) = fix_char(ch["c"], s["font"]), ch["bbox"]
        if c == UNKNOWN:
            c = symbol(page, s["font"], UNKNOWN, ch["origin"])
            if x1 - x0 < 0.1:                   # 옛한글 한 글자는 폭만 있는 코드와 모양만 있는 코드 둘로 나온다 (056번 50쪽)
                if c and chars and chars[-1]["c"] == UNKNOWN:
                    chars[-1]["c"] = c
                continue
            c = c or UNKNOWN
        if ch["c"] == RING and x1 - x0 < 0.1:   # 폭이 없어 다음 글자와 순서가 뒤바뀐다 (003번 66쪽 '○○부문')
            n, step = rings(page, ch["origin"]), s["size"] / 2
            chars += [{"c": c, "raw": RING, "x0": x0 - (n - k) * step, "y0": y0, "x1": x0 - (n - k - 1) * step, "y1": y1,
                       "eqfont": eqfont} for k in range(n)]
            points.append((x0, (y0 + y1) / 2))
            continue
        if c != ch["c"]:
            points.append(((x0 + x1) / 2, (y0 + y1) / 2))
        if c or ch["c"] == BAR:
            chars.append({"c": c, "raw": ch["c"], "x0": x0, "y0": y0, "x1": x1, "y1": y1, "eqfont": eqfont,
                          "size": s["size"]})


def raw_blocks(page):
    """쪽의 글자를 고쳐 블록 → 줄로 묶는다: (블록들, 고친 자리들)"""
    blocks, points = [], []
    for b in page.get_text("rawdict")["blocks"]:
        lines = []
        for ln in b.get("lines", []):
            chars = []
            for s in ln["spans"]:
                span_chars(page, s, chars, points)
            if chars:
                lines.append({"bbox": tuple(ln["bbox"]), "chars": chars, "eq": False, "flat": abs(ln["dir"][1]) < 0.1})
        if lines:
            blocks.append(lines)
    return blocks, points


def drop_marked(page, blocks, points):
    """쪽 번호, 그림자, 겹쳐 찍은 글을 뺀 블록들. 뺀 자리는 points 에 더한다."""
    lines = [ln for b in blocks for ln in b]
    marked = take_page_numbers(page, lines) + shadows(lines) + overlaid(lines)
    if not marked:
        return blocks
    for ln in lines:              # 빈칸만 남은 줄은 그림자가 있던 줄이다
        if not any(c["c"].strip() or c["raw"] == BAR for c in ln["chars"]):
            ln["chars"] = []
    points.extend(marked)
    return [b for b in ([ln for ln in b if ln["chars"]] for b in blocks) if b]


def linked_parts(row):
    """수식 한 줄(row)의 글자를 왼쪽부터 이어진 조각으로 나눈다. 글자가 있는 조각만 준다."""
    part, last = [], None
    for c in sorted(row, key=lambda c: c["x0"]) + [None]:
        if c is not None and (last is None or not c["c"].strip() or _linked(last, c)):      # 옆 칸의 글과는 잇지 않는다
            if last is not None and last["c"] in "([" and not c["c"].strip():
                continue
            if c["c"] in ")]" and part and not part[-1]["c"].strip():
                part.pop()
            part.append(c)
            last = c if c["c"].strip() else last
            continue
        if any(p["c"].strip() for p in part):
            yield part
        part, last = [c], c


def equation_blocks(page, blocks, lines, points):
    """분수를 펴서 새로 만든 수식 줄을 맨 뒤에 따로 블록으로 붙인 블록들. lines: blocks 의 줄 전체"""
    if any(c["raw"] == BAR for ln in lines for c in ln["chars"]):
        for ln in lines:
            ln["eq"] = any(c["eqfont"] for c in ln["chars"])
    bars = fraction_bars(page, [c for ln in lines for c in ln["chars"]])
    equation_lines(lines, bars)
    equation = [c for ln in lines if ln["eq"] for c in ln["chars"]]
    if not equation:
        return blocks
    blocks = [b for b in ([ln for ln in b if not ln["eq"]] for b in blocks) if b]
    points.extend((_cx(c), _cy(c)) for c in equation)
    for row in _rows(flatten(equation, bars)):
        for part in linked_parts(row):
            box = (part[0]["x0"], min(p["y0"] for p in part), max(p["x1"] for p in part), max(p["y1"] for p in part))
            blocks.append([{"bbox": box, "chars": part, "eq": True}])
            points.extend((_cx(p), _cy(p)) for p in part)
    return blocks


def page_blocks(page):
    """쪽의 글자를 고친 뒤 블록 → 줄로 돌려준다: [[{"bbox", "chars": [(x0, y0, x1, y1, 글자)], "eq"}]].
    eq 는 분수를 펴서 새로 만든 수식 줄인지. 수식 줄은 맨 뒤에 따로 블록으로 붙는다."""
    if getattr(page, "_rfp_blocks", None) is not None:
        return page._rfp_blocks
    blocks, points = raw_blocks(page)
    blocks = drop_marked(page, blocks, points)
    lines = [ln for b in blocks for ln in b]
    points += drawn_marks(page, lines)
    blocks = equation_blocks(page, blocks, lines, points)
    for b in blocks:
        for ln in b:
            if not ln["eq"] and ln["flat"]:
                points += add_spaces(ln["chars"])
    page._rfp_fixed = points
    page._rfp_blocks = [[{"bbox": ln["bbox"], "eq": ln["eq"],
                          "chars": [(c["x0"], c["y0"], c["x1"], c["y1"], c["c"]) for c in ln["chars"]]} for ln in b]
                        for b in blocks]
    return page._rfp_blocks


def line_text(ln):
    """줄의 글. 수식을 편 줄은 빈칸 글자가 없으므로 글자 사이가 넓은 곳을 띄운다."""
    if not ln["eq"]:
        return "".join(c[4] for c in ln["chars"])
    out, prev = "", None
    for c in ln["chars"]:
        if prev and c[0] - prev[2] > 0.25 * (c[3] - c[1]) and c[4] != " " and not out.endswith(" "):
            out += " "
        out += c[4]
        prev = c
    return re.sub(" +", " ", out)


def page_chars(page):
    """쪽의 모든 글자와 좌표 [(x0, y0, x1, y1, 글자)]."""
    return [c for b in page_blocks(page) for ln in b for c in ln["chars"]]


def fixed_points(page):
    """글자를 바꾼 자리 [(x, y)]. 이 점이 든 표 칸은 PyMuPDF 의 표 글 대신 page_chars 로 다시 읽는다."""
    page_blocks(page)
    return page._rfp_fixed
