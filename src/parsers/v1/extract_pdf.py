"""PDF -> 쪽 단위 텍스트 추출 (PyMuPDF).

- 본문은 일반 추출, 표는 find_tables 로 뽑아 마크다운 표로 바꿔 제자리에 끼워 넣는다.
- 결과: data/parsed/pages.jsonl (문서, 쪽, 텍스트) + data/parsed/extract_summary.csv

사용: python -I -X utf8 src/parsers/v1/extract_pdf.py <데이터 폴더>
  <데이터 폴더>/data/raw/PDF/*.pdf 를 읽어 <데이터 폴더>/data/parsed/ 에 저장한다.
"""
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402
from glyphs import line_text, page_blocks, page_numbers  # noqa: E402
from table_cell_text import BULLET, SENT_END, join_wrapped, line_places, new_item, wide  # noqa: E402
from table_grid import loose_cards, page_tables, table_bbox  # noqa: E402
from table_lines import inside, rules  # noqa: E402
from table_render import table_markdown  # noqa: E402

MIN_CHARS = 30           # 이보다 짧은 쪽은 '글자 거의 없음'으로 표시 (그림만 있는 쪽 후보)
PAGE_NUM = re.compile(r"^\s*-\s*\d+\s*-\s*$")   # "- 22 -" 같은 쪽번호 줄


# 표 격자와 표 글자는 table_grid.py, table_render.py 한 곳에서 만든다 (HTML 표와 본문 표가 서로 다르지 않도록)


def hangul_alnum(s: str) -> str:
    return re.sub(r"[^가-힣A-Za-z0-9]", "", s)


def _overlap(a, b) -> float:
    """a 좌표 면적 중 b 와 겹치는 비율(0~1)."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    area = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
    return max(w, 0) * max(h, 0) / area


def room_after(bb, lines, bands, width):
    """(줄 뒤에 남은 자리, 쪽 오른쪽에 혼자 놓인 줄인지). 자리는 pt 이고, 폭의 88% 를 넘게 찬 줄은 0, 그중 오른쪽 끝에 닿은 줄은 -1 로 본다. 오른쪽 끝은 줄이 둘 이상 닿은 곳이다.
    그런 곳이 없으면 짧은 줄뿐인 쪽(013번 248쪽 서식 목록)일 수 있으므로, 가장 긴 줄과 왼쪽 여백만큼 남긴 곳 가운데 먼 쪽으로 잡는다.
    단이 나뉜 곳에서는 그 줄이 놓인 단의 폭으로 잰다. 장 전체로 재면 한 장에 두 쪽을 인쇄한 문서에서 왼쪽 쪽의 줄이 모두 짧은 줄로 보여 문장이 줄마다 끊긴다 (042번 33쪽)."""
    def mid(b):
        return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2

    x, y = mid(bb)
    lo, hi, own = 0, width, lines
    for y0, y1, k in bands:
        if y0 <= y <= y1:
            own = [b for b in lines if y0 <= mid(b)[1] <= y1 and (mid(b)[0] >= k) == (x >= k)]
            lo, hi = (k, width) if x >= k else (0, k)
            break
    end = max(b[2] for b in own)
    left = min(b[0] for b in own)
    right = end if lo + hi - left <= end + 12 or sum(end - b[2] <= 1 for b in own) >= 2 else lo + hi - left
    aside = bb[0] > (left + right) / 2 and not any(abs(b[1] + b[3] - bb[1] - bb[3]) <= 3 and b[2] <= bb[0] + 1 for b in own)
    if bb[2] - lo < 0.88 * (right - lo):
        return right - bb[2], aside
    return -1 if end - bb[2] <= 1 else 0, aside


LAID = re.compile(r"\S {4,}\S")                         # 서명란처럼 사이를 크게 벌린 줄
SIGN = re.compile(r"\((?:서명\s*(?:또는\s*인)?|직?인)\)\s*$")
CUT = re.compile(r"(?:[.!?]|[다함음임됨]\)?)\s*$")        # 오른쪽 끝에 닿았다면 문장 끝이 아닐 수 있는 글자


ARTICLE = re.compile(r"\s*제\s?\d{1,3}\s?조(?:의\s?\d{1,2})?\s?[(\[【〔][^)\]】〕]{1,40}[)\]】〕]\s*①")


def apart(a, b):
    """위아래 두 줄이 한 문장으로 볼 수 없을 만큼 떨어져 있거나 글자 크기가 다른지. 이은 29,939곳의 높이와 간격을 원본 문단과 견주어 정했다(2026-12-17).
    - 사이가 낮은 줄 높이의 2.1배를 넘는다 (009번 12쪽 머리말과 본문. 원본에서 확인된 121곳 중 117곳이 다른 문단)
    - 높이가 1.45배를 넘거나 0.58배가 안 된다 (009번 36쪽 표지의 사업명과 '제 안 서'. 37곳 모두 다른 문단)
    - 높이가 1.28배를 넘거나 0.74배가 안 되고 사이도 벌어져 있다 (027번 3쪽 본문과 작은 글자로 적은 꼬리말)"""
    ha, hb = max(a[3] - a[1], 1), max(b[3] - b[1], 1)
    gap, size = (b[1] - a[3]) / min(ha, hb), hb / ha
    return gap > 2.1 or not 0.58 <= size <= 1.45 or gap > 0.9 and not 0.74 <= size <= 1.28


def runs_on(prev, tail, nxt, head):
    """앞 줄의 문장이 다음 줄로 넘어갔는지. tail: 앞 줄의 (남은 자리, 오른쪽에 혼자 놓였는지, 좌표), head: 다음 줄의 (첫 낱말의 폭, 좌표).
    괄호 안은 원본이 있는 96건의 본문에서 잰 값이다(2026-12-17).
    - 폭의 88% 를 넘은 줄은 이어진다 (98.1%). 다만 사이를 크게 벌린 서명란(040번 106쪽)은 오른쪽 끝에 닿았을 때만 이어진다
    - 그보다 짧은 줄은 다음 줄의 첫 낱말이 들어갈 자리가 없을 때만 이어진다 (040번 79쪽 '…', 37곳 중 30곳).
      가운데에 맞춘 제목(026번 1쪽)은 빼고 20자가 넘는 글줄만 본다
    - 문장 끝으로 보이는 줄은 오른쪽 끝에 닿았을 때만 이어진다 (013번 232쪽 '…'. 닿은 269곳 중 263곳, 닿지 않은 97곳 중 17곳)
    - 바로 아래 줄이 앞 줄의 가운데보다 오른쪽에서 시작하면 이어지지 않는다 (030번 8쪽 '…', 이어진 것은 8곳 중 1곳).
      숫자뿐인 줄은 가운데에 적은 쪽 번호일 수 있어 4분의 1만 넘어도 그렇다 (081번 95쪽 '…')
    - 번호 상자와 나란히 놓인 장·절 제목(낱말의 폭을 None 으로 적음)은 앞 문장과 이어지지 않는다 (004번 2쪽 '…')
    - 조문 제목 '…'로 시작하는 줄도 이어지지 않는다 (046번 78쪽, 이은 7곳 모두 다른 문단)
    - 쪽 오른쪽에 혼자 놓인 줄은 왼쪽으로 돌아간 다음 줄과 이어지지 않는다 (021번 2쪽 머리말 '…', 이어진 것은 30곳 중 2곳).
      '(인)'·'(서명)'으로 끝난 줄도 같다 (59곳 중 1곳)"""
    (room, aside, a), (word, b) = tail, head
    if (word is None or apart(a, b) or ARTICLE.match(nxt) or new_item(prev, nxt) or SIGN.search(prev) or aside and a[0] - b[0] > 60
            or b[1] > a[1] and b[0] - a[0] > (a[2] - a[0]) * (0.25 if nxt.strip().isdecimal() else 0.5)
            or SENT_END.search(prev) and (room >= 0 or not CUT.search(prev))):
        return False
    if room < 0 or LAID.search(prev):
        return room < 0
    return room == 0 or room < word + 4 and len(prev.strip()) >= 20 and abs(a[0] + a[2] - b[0] - b[2]) > 32


def inked(places, text, bb):
    """줄의 (빈칸을 뺀 글자만의 좌표, 첫 낱말의 폭). 줄의 좌표에는 앞뒤의 빈칸 글자도 들어 있어, 그대로 재면 오른쪽 끝에 닿은 줄도
    빈칸으로 밀어 오른쪽에 붙인 머리말(021번 2쪽)도 알아보지 못한다."""
    spot = min(places.get(re.sub(r"\s+", "", text), []), key=lambda s: abs(s[0] - bb[0]) + abs(s[1] - bb[1]), default=None)
    if spot:
        return (spot[0], bb[1], spot[2], bb[3]), spot[3]
    return bb, (bb[2] - bb[0]) * wide("".join(text.split()[:1])) / wide(text)


def centered(a, b):
    """가운데에 맞춰 쓴 두 줄인지. 이런 줄은 낱말 중간에서 끊기지 않으므로 이을 때 띄운다 (026번 1쪽 제목의 '…').
    본문의 들여쓰기(10~20pt)와 구별되도록 왼쪽 끝이 30pt 넘게 들어간 줄만 본다."""
    return abs((a[0] + a[2]) - (b[0] + b[2])) <= 4 and b[0] - a[0] > 30


MARK = re.compile(r"[◈○◯●■□▶▷◆◇▣ㅇ※·•\-–❍❏◦▪✓❑☑➔➢►▸‣⦁∙․∘▫∎☞＊◯▹◉▯￭－▢【\u0387❶-❿①-⑳]|\(?\d{1,2}[.)]|[가나다라마바사아자차카타파하][.)]")


def attach_marks(page, lines):
    """글과 떨어져 따로 나온 글머리표·번호를 같은 높이의 오른쪽 글 앞에 붙인다.
    (061번 요구사항의 '•', 028번 14쪽: 글머리표만 홀로 한 줄이 되어 어느 항목의 것인지 알 수 없던 것)
    사이에 세로선이 있으면 다른 칸이므로 붙이지 않는다."""
    _, v = rules(page)
    out = list(lines)
    for i, (_, t, a) in enumerate(lines):
        if not MARK.fullmatch(t.strip()):
            continue
        y, best = (a[1] + a[3]) / 2, None
        for j, item in enumerate(out):
            if j == i or item is None or MARK.fullmatch(item[1].strip()) or BULLET.match(item[1]):
                continue
            b = item[2]
            if abs((b[1] + b[3]) / 2 - y) <= 4 and -1 <= b[0] - a[2] <= 40 and (best is None or b[0] < out[best][2][0]):
                best = j
        if best is None:
            continue
        bj, u, b = out[best]
        if any(a[2] - 1 <= k <= b[0] + 1 and s <= y <= e for k, s, e in v):
            continue
        out[best] = (bj, t.strip() + " " + u, (a[0], min(a[1], b[1]), b[2], max(a[3], b[3])))
        out[i] = None
    return [x for x in out if x is not None]


def attach_page_numbers(page, lines):
    """목차에서 제목과 떨어져 따로 나온 쪽 번호를 같은 높이의 왼쪽 제목 뒤에 붙인다 (002번 2쪽 '…' / '3').
    오른쪽 끝이 나란한 숫자가 셋 이상일 때만 쪽 번호로 본다."""
    nums = [(i, b) for i, (_, t, b) in enumerate(lines) if re.fullmatch(r"\d{1,3}", t.strip())]
    _, v = rules(page)
    out = list(lines)
    for i, a in nums:
        if sum(abs(b[2] - a[2]) <= 6 for _, b in nums) < 3:
            continue
        y = (a[1] + a[3]) / 2
        left = [j for j, x in enumerate(out) if x is not None and j != i and x[2][2] <= a[0] + 1
                and abs((x[2][1] + x[2][3]) / 2 - y) <= 4 and re.search(r"[가-힣A-Za-z]{2}", x[1])]
        if not left:
            continue
        j = max(left, key=lambda j: out[j][2][2])
        bj, u, b = out[j]
        if any(b[2] - 1 <= k <= a[0] + 1 and s <= y <= e for k, s, e in v):
            continue
        out[j] = (bj, u.rstrip() + " " + lines[i][1].strip(), (b[0], min(a[1], b[1]), a[2], max(a[3], b[3])))
        out[i] = None
    return [x for x in out if x is not None]


KINDS = [re.compile(p) for p in (
    r"[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]", r"\(?\d{1,2}\s*[.)]\s*[^\d\s]", r"[①-⑳]", r"[가나다라마바사아자차카타파하][.)]", r"[\[【<〈]",
    r"[•·ㆍ∙○◦❍ㅇ▪■□※▸▶◆◇-]\s*[^\s\d·.…-]")]


def two_up(page):
    """한 장에 두 쪽을 나란히 인쇄한 문서의 가운데 x, 아니면 None. 쪽 번호가 나란히 두 개 적힌 쪽이 셋 이상이면 그런 문서다(042번).
    번호가 하나뿐인 첫 쪽도 같은 문서이므로 나눠 읽는다."""
    doc = page.parent
    if page.rect.width <= page.rect.height:
        return None
    if not hasattr(doc, "_rfp_two_up"):
        mid = []
        for p in doc:
            n = sorted(page_numbers(p)) if p.rect.width > p.rect.height else []
            if len(n) == 2 and n[1][0] - n[0][2] > 0.3 * p.rect.width:
                mid.append((n[0][2] + n[1][0]) / 2)
        doc._rfp_two_up = sorted(mid)[len(mid) // 2] if len(mid) >= 3 else None
    return doc._rfp_two_up


def side_bands(x, rows, crossing, flat):
    """x 를 가로지르는 줄·표·가로선을 경계로 나눈 띠마다 (왼쪽 줄들, 오른쪽 줄들).
    crossing: 쪽의 줄과 표의 좌표, flat: 가로선"""
    cross = sorted([(b[1], b[3]) for b in crossing if b[0] < x < b[2]]
                   + [(y, y) for y, s, e in flat if s < x - 2 and e > x + 2])
    edges = [-1e9] + [y for c in cross for y in c] + [1e9]
    for lo, hi in zip(edges[::2], edges[1::2]):
        part = [(b, t) for b, t in rows if lo - 1 <= (b[1] + b[3]) / 2 <= hi + 1]
        yield [r for r in part if r[0][2] <= x], [r for r in part if r[0][0] >= x]


def prose(side, width):
    """긴 줄(폭의 60% 이상, 한글 8자 이상)이 5개 이상인가"""
    return sum(b[2] - b[0] >= 0.6 * width and len(re.findall("[가-힣]", t)) >= 8 for b, t in side) >= 5


def listed(side):
    """줄마다 글머리표·번호의 종류를 세어 (종류별 수, 60% 이상이 목록 줄인가)"""
    kind = [next((k for k, p in enumerate(KINDS) if p.match(t)), None) for _, t in side]
    return Counter(k for k in kind if k is not None), sum(k is not None for k in kind) >= 0.6 * len(kind)


def two_sided(left, right, test):
    """왼쪽·오른쪽 줄들이 두 단인가. test: 양쪽 모두 긴 글인지("글"), 같은 종류의 목록인지("목록")"""
    if test == "글":
        return (prose(left, max(b[2] for b, _ in left) - min(b[0] for b, _ in left))
                and prose(right, max(b[2] for b, _ in right) - min(b[0] for b, _ in right)))
    (a, p), (c, q) = listed(left), listed(right)
    return p and q and a and c and a[c.most_common(1)[0][0]] >= 2 and c[a.most_common(1)[0][0]] >= 2


def column_candidates(page_width, rows, test, crossing, flat):
    """두 단으로 보이는 곳: [(줄 수, 가운데 빈 띠의 폭, 위, 아래, 가운데 빈 띠의 x)]"""
    found = []
    for x in range(int(0.25 * page_width), int(0.75 * page_width), 3):
        for left, right in side_bands(x, rows, crossing, flat):
            if min(len(left), len(right)) < (6 if test == "글" else 4):
                continue
            lo, hi = max(min(b[1] for b, _ in s) for s in (left, right)), min(max(b[3] for b, _ in s) for s in (left, right))
            span = min(max(b[3] for b, _ in s) - min(b[1] for b, _ in s) for s in (left, right))
            if hi - lo < 0.6 * span:
                continue
            if two_sided(left, right, test):
                gap = min(b[0] for b, _ in right) - max(b[2] for b, _ in left)
                every = left + right
                found.append((len(every), gap, min(b[1] for b, _ in every) - 1, max(b[3] for b, _ in every) + 1,
                              (min(b[0] for b, _ in right) + max(b[2] for b, _ in left)) / 2))
    return found


def pick_columns(found, lines):
    """후보 가운데 줄을 많이 나누는 것부터 고른다. 같은 자리를 두 번 나누지 않는다: [(위, 아래, x)]"""
    out = []
    for _, _, y0, y1, x in sorted(found, reverse=True):      # 줄을 많이 나누는 것부터. 같은 자리를 두 번 나누지 않는다
        if not any(min(y1, b) - max(y0, a) > 0 and not any(min(x, c) <= (q[0] + q[2]) / 2 <= max(x, c) and y0 <= q[1] <= y1
                                                           for q, _ in lines) for a, b, c in out):
            out.append((y0, y1, x))
    return out


def columns(page, blocks, cards, tables):
    """글이 좌우 두 단으로 짜인 곳: [(위, 아래, 가운데 빈 띠의 x)]. 한 단을 끝까지 읽은 뒤 다음 단을 읽어야 한다.
    ① 쪽 번호가 나란히 두 개인 쪽(042번: 한 장에 두 쪽을 인쇄) ② 양쪽 모두 긴 줄이 5개 이상인 쪽(061번 49쪽)
    ③ 양쪽이 같은 종류의 글머리표·번호로 된 목록(040번 8쪽, 077번 68쪽 제안서 목차)."""
    page_width = page.rect.width
    lines = [(0, line_text(ln).strip(), ln["bbox"]) for b in blocks for ln in b]
    lines = [(b, t) for _, t, b in attach_marks(page, [q for q in lines if q[1]])]
    boxes = [tuple(b) for b in tables]
    x = two_up(page)
    if x and not any(b[0] < x < b[2] for b in [b for b, _ in lines] + boxes):
        return [(-1e9, 1e9, x)]
    loose = [(b, t) for b, t in lines if not any(inside(b, c) for c in cards)]
    flat, _ = rules(page)
    crossing = [b for b, _ in lines] + boxes
    found = []
    for rows, test in ((lines, "글"), (loose, "목록")):
        found = column_candidates(page_width, rows, test, crossing, flat)
        if found:
            break
    return pick_columns(found, lines)


NUMBER = re.compile(r"(?:\d{1,2}|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]|[IVX]{1,4}|[가나다라마바사아자차카타파하])[.)]?")


def titled(ln, other, same):
    """번호만 든 상자와 바로 오른쪽에 나란히 놓인 제목인가. 사이에 상자의 테두리가 있어도 한 줄이다
    (028번 5쪽 '…', 088번 3쪽 '…'). 낱자를 멀리 띄운 날짜와 이름도 한 줄이다
    (040번 110쪽 '년    월    일', 042번 1쪽 '목      차'). same: 같은 덩어리 안의 두 조각인가"""
    left, right = line_text(ln).strip(), line_text(other).strip()
    day = re.fullmatch(r"[\d○oO. ]*[년월]|20[\d○oO]{0,2}", left) and re.fullmatch(r"[월일]|[년월][월일 ]*", right)
    day = day or same and re.fullmatch("[가-힣]", left) and re.fullmatch("[가-힣]", right)
    if not day and not (NUMBER.fullmatch(left) and re.match(r"[.]?\s*[\[(「｢<‘“'\"]?\s*[가-힣A-Za-z]\s?[가-힣A-Za-z]", right)):
        return False
    a, b = ([c for c in x["chars"] if c[4].strip()] for x in (ln, other))      # 그림자 글을 뺀 줄은 좌표가 글자보다 넓게 남아 있다 (033번 4쪽)
    mid, high = ([f(c[1], c[3]) for c in (a[0], b[0])] for f in (lambda p, q: (p + q) / 2, lambda p, q: q - p))
    return -1.5 <= b[0][0] - a[-1][2] <= (80 if day else 45) and abs(mid[0] - mid[1]) <= 0.35 * max(high)


def join_pieces(page, blocks):
    """글꼴·링크가 바뀌는 곳에서 여러 덩어리로 나뉜 한 줄의 글을 다시 한 줄로 잇는다
    (079번 49쪽: '…'가 따로 나와 문장 순서가 뒤바뀌던 것).
    양쪽 맞춤으로 낱말이 벌어져 같은 덩어리 안에서 나뉜 조각도 잇는다(042번 74쪽 '…', 013번 216쪽 '…').
    원본이 있는 96건에서 같은 덩어리의 조각은 사이가 글자 높이의 2배 안이면 1,007곳 중 959곳이 한 문단이었다.
    글머리표로 시작하는 조각은 옆 상자의 새 항목이므로 잇지 않는다(085번 14쪽 '…')."""
    _, v = rules(page)
    rows = [(ln["bbox"], bi, ln) for bi, b in enumerate(blocks) for ln in b if not ln["eq"] and line_text(ln).strip()]
    rows.sort(key=lambda r: r[0][0])
    nxt, has, heads = {}, set(), set()
    for a, bi, ln in rows:
        h, y = a[3] - a[1], (a[1] + a[3]) / 2
        for b, bj, other in rows:
            if other is ln or id(other) in has:
                continue
            if titled(ln, other, bi == bj) or (
                    b[2] > a[2] and abs((b[1] + b[3]) / 2 - y) <= 1.5 and abs(b[3] - b[1] - h) <= 0.25 * h
                    and -1.5 <= b[0] - a[2] <= (2 if bi == bj else 1) * h
                    and not any(a[2] - 2 <= k <= b[0] + 2 and s <= y <= e for k, s, e in v)
                    and not re.match(r"\s*[-–○●□■◦❍※▪]\s", line_text(other))):
                nxt[id(ln)] = (bj, other)
                has.add(id(other))
                if NUMBER.fullmatch(line_text(ln).strip()) and titled(ln, other, False):
                    heads.add(id(ln))
                break
    if not nxt:
        return blocks
    size = [sum(bool(line_text(ln).strip()) for ln in b) for b in blocks]
    gone, put, page._rfp_heads = set(), {}, set()        # _rfp_heads: 번호 상자와 이은 제목 줄의 좌표
    for _, bi, ln in rows:
        if id(ln) in has or id(ln) not in nxt:
            continue
        chain = [(bi, ln)]
        while id(chain[-1][1]) in nxt:
            chain.append(nxt[id(chain[-1][1])])
        chars = []
        for _, part in chain:
            if chars and part["chars"][0][0] - chars[-1][2] > 0.2 * (chars[-1][3] - chars[-1][1]) and chars[-1][4].strip():
                a = chars[-1]
                chars.append((a[2], a[1], part["chars"][0][0], a[3], " "))
            chars += part["chars"]
        box = [part["bbox"] for _, part in chain]
        home, keep = max(chain, key=lambda p: size[p[0]])
        gone |= {id(part) for _, part in chain if part is not keep}
        whole = (min(b[0] for b in box), min(b[1] for b in box), max(b[2] for b in box), max(b[3] for b in box))
        put[id(keep)] = {"eq": False, "chars": chars, "bbox": whole}
        if id(ln) in heads:
            page._rfp_heads.add(whole)
    return [[put.get(id(ln), ln) for ln in b if id(ln) not in gone] for b in blocks]


def split_blocks(blocks, bands, boxes):
    """한 덩어리로 묶여 나온 줄을 단이 바뀌는 곳과 표·상자·다른 덩어리의 줄이 사이에 낀 곳에서 나눈다
    (068번 24쪽: '…' 바로 아래 상자가 칸의 맨 끝으로, 028번 40쪽: 4번 항목이 6번 뒤로 밀리던 것)."""
    out, others = [], boxes
    every = [(bi, ln["bbox"]) for bi, b in enumerate(blocks) for ln in b if line_text(ln).strip()]
    for bi, b in enumerate(blocks):
        boxes = others + [c for bj, c in every if bj != bi]
        cur = []
        for ln in b:
            a = ln["bbox"]
            if cur:
                p = cur[-1]["bbox"]
                turned = any(y0 <= (a[1] + a[3]) / 2 <= y1 and ((a[0] + a[2]) / 2 < x) != ((p[0] + p[2]) / 2 < x) for y0, y1, x in bands)
                between = any(p[3] - 2 <= c[1] and c[3] <= a[1] + 2 and min(a[2], c[2]) > max(a[0], c[0]) for c in boxes)
                if turned or between:
                    out.append(cur)
                    cur = []
            cur.append(ln)
        out.append(cur)
    return out


def in_columns(items, bands):
    """단이 나뉜 곳은 왼쪽 단을 다 읽은 뒤 오른쪽 단을 읽는다."""
    if not bands:
        return xy_cut(items)
    (y0, y1, x), rest = bands[0], bands[1:]

    def mid(it):
        return (it[1] + it[3]) / 2

    above = [it for it in items if mid(it) < y0]
    below = [it for it in items if mid(it) > y1]
    part = [it for it in items if y0 <= mid(it) <= y1]
    return (in_columns(above, rest) + in_columns([it for it in part if (it[0] + it[2]) / 2 < x], rest)
            + in_columns([it for it in part if (it[0] + it[2]) / 2 >= x], rest) + in_columns(below, rest))


def by_cards(page, blocks):
    """옆에 다른 상자나 글이 나란히 있는 상자의 글은 상자마다 한 덩어리로 묶는다. 같은 높이의 줄을 가로로 이어 읽으면
    옆의 글과 섞인다 (019번 5쪽 기능 목록, 059번 4쪽 추진체계, 085번 14쪽 작업 절차)."""
    texts = [ln["bbox"] for b in blocks for ln in b if "".join(c[4] for c in ln["chars"]).strip()]
    every = loose_cards(page)

    def beside(a, b):
        return (min(a[3], b[3]) - max(a[1], b[1]) >= 0.5 * min(a[3] - a[1], b[3] - b[1])
                and (a[2] <= b[0] + 2 or b[2] <= a[0] + 2))

    cards = [c for c in every if any(beside(c, d) for d in every + texts if d is not c)]
    if not cards:
        return blocks, []
    own, rest = {}, []
    for b in blocks:
        keep = []
        for ln in b:
            x, y = (ln["bbox"][0] + ln["bbox"][2]) / 2, (ln["bbox"][1] + ln["bbox"][3]) / 2
            hit = [c for c in cards if c[0] <= x <= c[2] and c[1] <= y <= c[3]]
            if hit and "".join(c[4] for c in ln["chars"]).strip():
                own.setdefault(min(hit, key=lambda c: (c[2] - c[0]) * (c[3] - c[1])), []).append(ln)
            else:
                keep.append(ln)
        rest.append(keep)
    if not own:
        return blocks, []
    return rest + [sorted(own[c], key=lambda ln: (round(ln["bbox"][1] / 4), ln["bbox"][0])) for c in cards if c in own], list(own)


def _solid(s: str) -> str:
    return re.sub(r"\s+", "", s)


def outside_tables(page, tables):
    """표에 옮겨진 글자를 뺀 나머지 줄: 블록 → [{"bbox", "chars", "eq"}].
    글자가 놓인 자리로 어느 표의 것인지 정하고, 표의 글과 낱글자 수까지 맞으면 그 글자는 모두 뺀다. 하나라도 모자라면 줄마다
    견주어 표에 없는 글만 남긴다(도표·안내 상자를 표로 잘못 잡아도 글이 사라지지 않게).
    블록 가운데 점 하나로 판단하면 안쪽 표 두 개에 걸친 블록(038번 91쪽 배점)이나 여러 칸을 한 줄로 읽은 글(020번 7·8쪽)이
    본문에 한 번 더 나온다."""
    blocks = page_blocks(page)
    if not tables:
        return blocks
    boxes = [table_bbox(page, t) for t, _ in tables]
    small = sorted(range(len(boxes)), key=lambda k: abs(boxes[k]))      # 안쪽 표부터

    def owner(c):
        x, y = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        return next((k for k in small if boxes[k].x0 <= x <= boxes[k].x1 and boxes[k].y0 <= y <= boxes[k].y1), None)

    flat = [_solid("".join(t for _, _, t in (g[2][k] for k in sorted(g[2])))) for _, g in tables]
    count = [Counter() for _ in tables]
    for b in blocks:
        for ln in b:
            for c in ln["chars"]:
                k = owner(c)
                if k is not None:
                    count[k].update(_solid(c[4]))
    whole = [not (count[k] - Counter(flat[k])) for k in range(len(tables))]
    out = []
    for b in blocks:
        rows = []
        for ln in b:
            own = [owner(c) for c in ln["chars"]]
            if all(k is None for k in own):
                rows.append(ln)
                continue
            rest = []
            for k in dict.fromkeys(own):
                part = [c for c, o in zip(ln["chars"], own) if o == k]
                text = "".join(c[4] for c in part)
                if k is not None and (whole[k] or all(w in flat[k] for w in text.split()) or _solid(text) in flat[k]):
                    continue
                rest += part
            if rest:
                rest.sort(key=lambda c: c[0])
                box = (min(c[0] for c in rest), ln["bbox"][1], max(c[2] for c in rest), ln["bbox"][3])
                rows.append({"bbox": box, "chars": rest, "eq": ln["eq"]})
        out.append(rows)
    return out


def page_lines(blocks):
    """블록의 줄들: [(블록 번호, 글, 좌표)]. 빈 줄은 뺀다."""
    allines = []  # (블록 번호, 글, 좌표)
    for bi, b in enumerate(blocks):
        for ln in b:
            raw = line_text(ln)
            txt = raw.strip() + (" " if raw.endswith(" ") else "")   # 끝 공백 = 단어 경계 표시
            if txt:
                allines.append((bi, txt, ln["bbox"]))
    return allines


def duplicates(allines):
    """같은 자리에 겹쳐 그려진 같은 줄(그림자·윤곽 장식) 가운데 뺄 줄의 번호들"""
    drop = set()
    for i, (_, t, bb) in enumerate(allines):
        for j, (_, u, cb) in enumerate(allines):
            if i == j or i in drop:
                continue
            # 겹쳐 그려진 장식: 같은 글이 같은 자리에 있거나(먼저 나온 것만 남김), 더 긴 줄 안에 글·좌표가 모두 포함됨
            # 괄호·공백 종류가 달라도('｢' 와 '「') 같은 글로 보도록 한글·영문·숫자만 비교하고,
            # 위치는 '완전히 안에 있음' 대신 '면적의 절반 이상이 겹침'으로 본다 (조각이 조금 어긋나 그려진 장식 대응)
            nt, nu = hangul_alnum(t), hangul_alnum(u)
            ov = _overlap(bb, cb)
            if not nt:
                if nu and t.strip() in u and ov >= 0.5:        # 그림자 글에서 따로 떨어진 '.' (033번 4쪽)
                    drop.add(i)
                continue
            if nt == nu and ov >= 0.5:
                if j < i:
                    drop.add(i)
            elif len(nt) < len(nu) and nt in nu and ov >= 0.5:
                drop.add(i)
    return drop


def join_block(kept, boxes, bands, width):
    """블록에 남은 줄들을 문장이 이어지면 잇는다: (줄들, 마지막 줄의 좌표, 첫 줄의 (첫 낱말의 폭, 좌표)).
    kept: [(글, 좌표, 글자가 있는 곳까지의 좌표, 첫 낱말의 폭)]"""
    first, _, last, word = kept[0]
    out, head = [first], (word, last)
    for t, _, bb, word in kept[1:]:
        if len(out[-1].strip()) >= 20 and runs_on(out[-1], (*room_after(last, boxes, bands, width), last), t, (word, bb)):
            out[-1] = join_wrapped(out[-1] + " " * centered(last, bb), t)
        else:
            out.append(t)
        last = bb
    return out, last, head


def dedup_blocks(page, blocks, bands=()):
    """줄 단위로 읽어, 같은 자리에 겹쳐 그려진 같은 줄(그림자·윤곽 장식)은 하나만 남긴다."""
    allines = attach_page_numbers(page, attach_marks(page, page_lines(blocks)))
    drop = duplicates(allines)
    places = line_places(page)[0]
    ink = [inked(places, t, bb) for _, t, bb in allines]             # 줄마다 (글자가 있는 곳까지의 좌표, 첫 낱말의 폭)
    ink = [(b, None if tuple(bb) in getattr(page, "_rfp_heads", ()) else w) for (b, w), (_, _, bb) in zip(ink, allines)]
    boxes = [b for b, _ in ink]
    kept: dict[int, list] = {}
    for i, (bi, t, bb) in enumerate(allines):
        if i not in drop:
            kept.setdefault(bi, []).append((t, bb, *ink[i]))
    for bi, b in enumerate(blocks):
        if bi in kept:
            box = [ln["bbox"] for ln in b] + [k[1] for k in kept[bi]]
            x0, y0 = min(bb[0] for bb in box), min(bb[1] for bb in box)
            x1, y1 = max(bb[2] for bb in box), max(bb[3] for bb in box)
            out, last, head = join_block(kept[bi], boxes, bands, page.rect.width)
            # 6번째 값 = 마지막 줄의 (남은 자리, 오른쪽에 혼자 놓였는지, 좌표), 7번째 값 = 첫 줄의 (첫 낱말의 폭, 좌표)
            yield x0, y0, x1, y1, "\n".join(out), (*room_after(last, boxes, bands, page.rect.width), last), head


def page_text(page) -> tuple[str, int]:
    """한 쪽의 텍스트(표는 마크다운)와 표 개수를 돌려준다."""
    tables = page_tables(page)        # 표가 아닌 것(제목 띠·장식)은 빠져 있다
    boxes = [table_bbox(page, t) for t, _ in tables]
    items = []  # (y좌표, 글)
    blocks, cards = by_cards(page, join_pieces(page, outside_tables(page, tables)))
    bands = columns(page, blocks, cards, boxes)
    for x0, y0, x1, y1, text, tail, head in dedup_blocks(page, split_blocks(blocks, bands, boxes + cards), bands):
        text = "\n".join(l for l in text.splitlines() if not PAGE_NUM.match(l)).strip("\n").lstrip()
        if text:
            items.append((x0, y0, x1, y1, text, tail, head))
    for t, g in tables:
        md, b = table_markdown(page, g), table_bbox(page, t)
        if md:
            items.append((b.x0, b.y0, b.x1, b.y1, md))
    return "\n\n".join(merge_lines(in_columns(join_wrapped_items(items), bands))), len(tables)


def join_wrapped_items(items: list) -> list:
    """오른쪽 끝까지 찬 줄로 끝난 덩어리와 바로 아래에서 이어지는 덩어리를, 읽는 순서를 정하기 전에 먼저 잇는다
    (096번 101쪽: 괄호 안 치수 표기 사이에 왼쪽 그림 상자의 글이 끼어들던 것)."""
    items = sorted(items, key=lambda it: (it[1], it[0]))
    k = 0
    while k < len(items):
        a = items[k]
        if len(a) > 5:
            near = [it for it in items[k + 1:] if -3 <= it[1] - a[3] <= 20 and min(it[2], a[2]) > max(it[0], a[0])]
            b = min(near, key=lambda it: it[1], default=None)
            if b is not None and len(b) > 5 and abs(b[0] - a[0]) <= 40 and runs_on(a[4], a[5], b[4], b[6]):
                items[k] = (min(a[0], b[0]), a[1], max(a[2], b[2]), b[3], join_wrapped(a[4] + " " * centered(a, b), b[4]), b[5], a[6])
                items.remove(b)
                continue
        k += 1
    return items


def merge_lines(ordered: list) -> list[str]:
    """한 줄이 한 블록으로 나오는 PDF에서, 넘어간 줄을 앞 줄과 이어 한 문단으로 만든다. 자리가 남았는데 바뀐 줄은 새 문단이다
    (원본이 있는 96건에서 자리가 남은 줄과 바로 아래 줄이 한 문단이었던 것은 1,951곳 중 15곳, 2026-12-17)."""
    out: list[str] = []
    prev = None                     # 앞 덩어리의 (좌표 넷, 표인지, 마지막 줄의 (남은 자리, 오른쪽에 혼자 놓였는지, 좌표))
    for it in ordered:
        text = it[4]
        is_table = text.startswith("|")
        if prev is not None and not is_table and not prev[4] and runs_on(out[-1], prev[5], text, it[6]):
            if -3 <= it[1] - prev[3] <= 21:
                out[-1] = join_wrapped(out[-1] + " " * centered(prev, it), text)
                prev = (prev[0], prev[1], max(prev[2], it[2]), it[3], False, it[5])
                continue
            if it[0] > prev[2] and it[3] < prev[3] and len(out[-1]) >= 20 and not LAID.search(out[-1]):      # 왼쪽 단의 끝에서 오른쪽 단의 처음으로 넘어간 문장 (042번 38쪽)
                out[-1] = join_wrapped(out[-1], text)
                prev = (*it[:4], False, it[5])
                continue
        out.append(text)
        prev = (*it[:4], is_table, None if is_table else it[5])
    return [t.rstrip() for t in out]


def xy_cut(items: list, gap_y: float = 8.0, gap_x: float = 10.0) -> list:
    """읽는 순서 정하기(XY-cut): 위아래로 완전히 떨어진 띠로 먼저 나누고, 띠 안에서 좌우로 떨어진
    칸이 있으면 왼쪽 칸을 위에서 아래까지 다 읽은 뒤 오른쪽 칸을 읽는다. 항목 이름(왼쪽)과 내용(오른쪽)이 섞이지 않는다."""
    if len(items) <= 1:
        return list(items)
    for axis, gap in ((1, gap_y), (0, gap_x)):       # 1: 세로로 자르기(띠), 0: 가로로 자르기(칸)
        lo, hi = (1, 3) if axis == 1 else (0, 2)
        order = sorted(items, key=lambda it: (it[lo], it[hi]))
        groups, cur, reach = [], [order[0]], order[0][hi]
        for it in order[1:]:
            if it[lo] > reach + gap:
                groups.append(cur)
                cur, reach = [it], it[hi]
            else:
                cur.append(it)
                reach = max(reach, it[hi])
        groups.append(cur)
        if len(groups) > 1:
            tops = sorted(groups, key=lambda g: min(it[1] for it in g))
            if all(min(it[1] for it in b) >= max(it[3] for it in a) - 2 for a, b in zip(tops, tops[1:])):
                groups = tops                         # 좌우로 떨어졌지만 나란하지 않은 것은 위에서 아래로 (080번 18쪽: 안쪽 표 바로 아래의 소제목)
            return [x for g in groups for x in xy_cut(g, gap_y, gap_x)]
    rows = []                                             # 더 못 나누면 위→아래로, 높이가 절반 넘게 겹치는 것끼리는 왼→오른쪽
    for it in sorted(items, key=lambda it: (it[1], it[0])):
        last = rows[-1][-1] if rows else None
        if last is not None and min(last[3], it[3]) - max(last[1], it[1]) > 0.5 * min(last[3] - last[1], it[3] - it[1]):
            rows[-1].append(it)
        else:
            rows.append([it])
    return [it for row in rows for it in sorted(row, key=lambda it: it[0])]


def main(root: Path) -> None:
    (root / P.PARSED).mkdir(parents=True, exist_ok=True)
    summary, failed = [], []
    with open(root / P.PAGES, "w", encoding="utf-8") as jf:
        for pdf in sorted((root / P.PDF).glob("*.pdf")):
            name = unicodedata.normalize("NFC", pdf.stem)   # 파일명 자모 분리 -> 정상 한글
            try:
                doc = pymupdf.open(stream=pdf.read_bytes(), filetype="pdf")
                n_tab = n_short = n_chars = 0
                for i, page in enumerate(doc, 1):
                    text, nt = page_text(page)
                    n_tab += nt
                    n_chars += len(text)
                    n_short += len(text) < MIN_CHARS
                    jf.write(json.dumps({"doc": name, "page": i, "text": text}, ensure_ascii=False) + "\n")
                summary.append([name, doc.page_count, n_chars, n_tab, n_short])
            except Exception as e:  # 실패한 문서는 목록에 남기고 계속 진행. 끝에서 종료 코드 1 로 알린다
                failed.append([name, str(e)])
                print("실패:", name, e)
    with open(root / P.EXTRACT_SUMMARY, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["문서", "쪽수", "글자수", "표 개수", "글자 거의 없는 쪽"])
        w.writerows(summary)
    if failed:
        with open(root / P.EXTRACT_FAILURES, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows([["문서", "오류"]] + failed)
    print(f"완료: {len(summary)}개 성공, {len(failed)}개 실패")
    if failed:      # 읽다 만 문서의 앞쪽 쪽만 남은 채 다음 단계로 넘어가지 않게 한다
        sys.exit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
