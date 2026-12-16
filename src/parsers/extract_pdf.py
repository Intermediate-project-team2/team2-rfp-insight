"""PDF -> 쪽 단위 텍스트 추출 (PyMuPDF).

- 본문은 일반 추출, 표는 find_tables 로 뽑아 마크다운 표로 바꿔 제자리에 끼워 넣는다.
- 결과: parsed/pages.jsonl (문서, 쪽, 텍스트) + parsed/추출요약.csv

사용법: python extract_pdf.py <프로젝트 폴더>
  <프로젝트 폴더>/PDF/*.pdf 를 읽어 <프로젝트 폴더>/parsed/ 에 저장한다.
"""
import csv
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_tables_html as BT  # noqa: E402
from glyphs import line_text, page_blocks, page_numbers  # noqa: E402

MIN_CHARS = 30           # 이보다 짧은 쪽은 '글자 거의 없음'으로 표시 (그림만 있는 쪽 후보)
PAGE_NUM = re.compile(r"^\s*-\s*\d+\s*-\s*$")   # "- 22 -" 같은 쪽번호 줄


# 표 격자와 표 글자는 build_tables_html.py 한 곳에서 만든다 (HTML 표와 본문 표가 서로 다르지 않도록)


def _N(s: str) -> str:
    return re.sub(r"[^가-힣A-Za-z0-9]", "", s)


def _overlap(a, b) -> float:
    """a 좌표 면적 중 b 와 겹치는 비율(0~1)."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    area = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
    return max(w, 0) * max(h, 0) / area


def wraps(prev, prev_x1, right, nxt):
    """앞 줄이 오른쪽 끝까지 차고 문장이 끝나지 않았으며 다음 줄이 새 항목이 아니면, 넘어간 줄이다."""
    return (prev_x1 >= 0.88 * right and len(prev.strip()) >= 20
            and not BT.SENT_END.search(prev) and not BT.BULLET.match(nxt))


MARK = re.compile(r"[◈○◯●■□▶▷◆◇▣ㅇ※·•\-–❍❏◦▪✓❑☑➔➢►▸‣⦁∙❶-❿①-⑳]|\(?\d{1,2}[.)]|[가나다라마바사아자차카타파하][.)]")


def attach_marks(page, lines):
    """글과 떨어져 따로 나온 글머리표·번호를 같은 높이의 오른쪽 글 앞에 붙인다.
    (061번 요구사항의 '•', 028번 14쪽: 글머리표만 홀로 한 줄이 되어 어느 항목의 것인지 알 수 없던 것)
    사이에 세로선이 있으면 다른 칸이므로 붙이지 않는다."""
    _, v = BT.rules(page)
    out = list(lines)
    for i, (_, t, a) in enumerate(lines):
        if not MARK.fullmatch(t.strip()):
            continue
        y, best = (a[1] + a[3]) / 2, None
        for j, item in enumerate(out):
            if j == i or item is None or MARK.fullmatch(item[1].strip()) or BT.BULLET.match(item[1]):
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
    _, v = BT.rules(page)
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


def columns(page, blocks, cards, tables):
    """글이 좌우 두 단으로 짜인 곳: [(위, 아래, 가운데 빈 띠의 x)]. 한 단을 끝까지 읽은 뒤 다음 단을 읽어야 한다.
    ① 쪽 번호가 나란히 두 개인 쪽(042번: 한 장에 두 쪽을 인쇄) ② 양쪽 모두 긴 줄이 5개 이상인 쪽(061번 49쪽)
    ③ 양쪽이 같은 종류의 글머리표·번호로 된 목록(040번 8쪽, 077번 68쪽 제안서 목차)."""
    W = page.rect.width
    lines = [(0, line_text(ln).strip(), ln["bbox"]) for b in blocks for ln in b]
    lines = [(b, t) for _, t, b in attach_marks(page, [q for q in lines if q[1]])]
    boxes = [tuple(b) for b in tables]
    x = two_up(page)
    if x and not any(b[0] < x < b[2] for b in [b for b, _ in lines] + boxes):
        return [(-1e9, 1e9, x)]
    loose = [(b, t) for b, t in lines if not any(BT.inside(b, c) for c in cards)]
    flat, _ = BT.rules(page)

    def bands(x, rows):
        """x 를 가로지르는 줄·표·가로선을 경계로 나눈 띠마다 (왼쪽 줄들, 오른쪽 줄들)"""
        cross = sorted([(b[1], b[3]) for b in [b for b, _ in lines] + boxes if b[0] < x < b[2]]
                       + [(y, y) for y, s, e in flat if s < x - 2 and e > x + 2])
        edges = [-1e9] + [y for c in cross for y in c] + [1e9]
        for lo, hi in zip(edges[::2], edges[1::2]):
            part = [(b, t) for b, t in rows if lo - 1 <= (b[1] + b[3]) / 2 <= hi + 1]
            yield [r for r in part if r[0][2] <= x], [r for r in part if r[0][0] >= x]

    def prose(side, width):
        return sum(b[2] - b[0] >= 0.6 * width and len(re.findall("[가-힣]", t)) >= 8 for b, t in side) >= 5

    def listed(side):
        kind = [next((k for k, p in enumerate(KINDS) if p.match(t)), None) for _, t in side]
        return Counter(k for k in kind if k is not None), sum(k is not None for k in kind) >= 0.6 * len(kind)

    found = []
    for rows, test in ((lines, "글"), (loose, "목록")):
        for x in range(int(0.25 * W), int(0.75 * W), 3):
            for left, right in bands(x, rows):
                if min(len(left), len(right)) < (6 if test == "글" else 4):
                    continue
                lo, hi = max(min(b[1] for b, _ in s) for s in (left, right)), min(max(b[3] for b, _ in s) for s in (left, right))
                span = min(max(b[3] for b, _ in s) - min(b[1] for b, _ in s) for s in (left, right))
                if hi - lo < 0.6 * span:
                    continue
                if test == "글":
                    ok = (prose(left, max(b[2] for b, _ in left) - min(b[0] for b, _ in left))
                          and prose(right, max(b[2] for b, _ in right) - min(b[0] for b, _ in right)))
                else:
                    (a, p), (c, q) = listed(left), listed(right)
                    ok = p and q and a and c and a[c.most_common(1)[0][0]] >= 2 and c[a.most_common(1)[0][0]] >= 2
                if ok:
                    gap = min(b[0] for b, _ in right) - max(b[2] for b, _ in left)
                    every = left + right
                    found.append((len(every), gap, min(b[1] for b, _ in every) - 1, max(b[3] for b, _ in every) + 1,
                                  (min(b[0] for b, _ in right) + max(b[2] for b, _ in left)) / 2))
        if found:
            break
    out = []
    for _, _, y0, y1, x in sorted(found, reverse=True):      # 줄을 많이 나누는 것부터. 같은 자리를 두 번 나누지 않는다
        if not any(min(y1, b) - max(y0, a) > 0 and not any(min(x, c) <= (q[0] + q[2]) / 2 <= max(x, c) and y0 <= q[1] <= y1
                                                           for q, _ in lines) for a, b, c in out):
            out.append((y0, y1, x))
    return out


def join_pieces(page, blocks):
    """글꼴·링크가 바뀌는 곳에서 여러 덩어리로 나뉜 한 줄의 글을 다시 한 줄로 잇는다
    (079번 49쪽: '…'가 따로 나와 문장 순서가 뒤바뀌던 것)."""
    _, v = BT.rules(page)
    rows = [(ln["bbox"], bi, ln) for bi, b in enumerate(blocks) for ln in b if not ln["eq"] and line_text(ln).strip()]
    rows.sort(key=lambda r: r[0][0])
    nxt, has = {}, set()
    for a, bi, ln in rows:
        h, y = a[3] - a[1], (a[1] + a[3]) / 2
        for b, bj, other in rows:
            if (bi != bj and id(other) not in has and abs((b[1] + b[3]) / 2 - y) <= 1.5 and abs(b[3] - b[1] - h) <= 0.25 * h
                    and -1.5 <= b[0] - a[2] <= h and b[2] > a[2]
                    and not any(a[2] - 2 <= k <= b[0] + 2 and s <= y <= e for k, s, e in v)):
                nxt[id(ln)] = (bj, other)
                has.add(id(other))
                break
    if not nxt:
        return blocks
    size = [sum(bool(line_text(ln).strip()) for ln in b) for b in blocks]
    gone, put = set(), {}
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
        put[id(keep)] = {"eq": False, "chars": chars, "bbox": (min(b[0] for b in box), min(b[1] for b in box),
                                                               max(b[2] for b in box), max(b[3] for b in box))}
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
    every = BT.loose_cards(page)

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
    boxes = [BT.table_bbox(page, t) for t, _ in tables]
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


def dedup_blocks(page, blocks, tol: float = 4.0):
    """줄 단위로 읽어, 같은 자리에 겹쳐 그려진 같은 줄(그림자·윤곽 장식)은 하나만 남긴다."""
    allines = []  # (블록 번호, 글, 좌표)
    for bi, b in enumerate(blocks):
        for ln in b:
            raw = line_text(ln)
            txt = raw.strip() + (" " if raw.endswith(" ") else "")   # 끝 공백 = 단어 경계 표시
            if txt:
                allines.append((bi, txt, ln["bbox"]))

    allines = attach_page_numbers(page, attach_marks(page, allines))

    def inside(a, b):  # a 좌표가 b 좌표 안에 (오차 tol 이내로) 들어가는가
        return a[0] >= b[0] - tol and a[1] >= b[1] - tol and a[2] <= b[2] + tol and a[3] <= b[3] + tol

    drop = set()
    for i, (_, t, bb) in enumerate(allines):
        for j, (_, u, cb) in enumerate(allines):
            if i == j or i in drop:
                continue
            # 겹쳐 그려진 장식: 같은 글이 같은 자리에 있거나(먼저 나온 것만 남김), 더 긴 줄 안에 글·좌표가 모두 포함됨
            # 괄호·공백 종류가 달라도('｢' 와 '「') 같은 글로 보도록 한글·영문·숫자만 비교하고,
            # 위치는 '완전히 안에 있음' 대신 '면적의 절반 이상이 겹침'으로 본다 (조각이 조금 어긋나 그려진 장식 대응)
            nt, nu = _N(t), _N(u)
            if not nt:
                continue
            ov = _overlap(bb, cb)
            if nt == nu and ov >= 0.5:
                if j < i:
                    drop.add(i)
            elif len(nt) < len(nu) and nt in nu and ov >= 0.5:
                drop.add(i)
    right = max((bb[2] for _, _, bb in allines), default=0)   # 본문 오른쪽 끝
    kept: dict[int, list] = {}
    for i, (bi, t, bb) in enumerate(allines):
        if i not in drop:
            kept.setdefault(bi, []).append((t, bb))
    for bi, b in enumerate(blocks):
        if bi in kept:
            box = [ln["bbox"] for ln in b] + [bb for _, bb in kept[bi]]
            x0, y0 = min(bb[0] for bb in box), min(bb[1] for bb in box)
            x1, y1 = max(bb[2] for bb in box), max(bb[3] for bb in box)
            out, last = [kept[bi][0][0]], kept[bi][0][1]
            for t, bb in kept[bi][1:]:
                if wraps(out[-1], last[2], right, t):
                    out[-1] = BT.join_wrapped(out[-1], t)
                else:
                    out.append(t)
                last = bb
            # 6번째 값 = 마지막 줄이 오른쪽 끝까지 찼는지
            yield x0, y0, x1, y1, "\n".join(out), last[2] >= 0.88 * right


def page_text(page) -> tuple[str, int]:
    """한 쪽의 텍스트(표는 마크다운)와 표 개수를 돌려준다."""
    tables = BT.page_tables(page)        # 표가 아닌 것(제목 띠·장식)은 빠져 있다
    boxes = [BT.table_bbox(page, t) for t, _ in tables]
    items = []  # (y좌표, 글)
    blocks, cards = by_cards(page, join_pieces(page, outside_tables(page, tables)))
    bands = columns(page, blocks, cards, boxes)
    for x0, y0, x1, y1, text, full in dedup_blocks(page, split_blocks(blocks, bands, boxes + cards)):
        text = "\n".join(l for l in text.splitlines() if not PAGE_NUM.match(l)).strip("\n").lstrip()
        if text:
            items.append((x0, y0, x1, y1, text, full))
    for t, g in tables:
        md, b = BT.table_markdown(page, g), BT.table_bbox(page, t)
        if md:
            items.append((b.x0, b.y0, b.x1, b.y1, md))
    return "\n\n".join(merge_lines(in_columns(join_wrapped_items(items), bands))), len(tables)


# 새 문단으로 시작하는 표시: 글머리표, 번호, 가) 나) 같은 항목 기호
BULLET = re.compile(r"^\s*(?:[㉠-㉻ⓐ-ⓩ◈○●■□▶▷◆◇▣ㅇ※·•\-–❍❏◦▪✓❑☑➔➢►▸‣⦁∙❶-❿\uf000]|[①-⑳⑴-⒇]|\(?\d{1,2}[.)]|[가나다라마바사아자차카타파하][.)]|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]\.|\[)")


def join_wrapped_items(items: list) -> list:
    """오른쪽 끝까지 찬 줄로 끝난 덩어리와 바로 아래에서 이어지는 덩어리를, 읽는 순서를 정하기 전에 먼저 잇는다
    (096번 101쪽: 괄호 안 치수 표기 사이에 왼쪽 그림 상자의 글이 끼어들던 것)."""
    items = sorted(items, key=lambda it: (it[1], it[0]))
    k = 0
    while k < len(items):
        a = items[k]
        if len(a) > 5 and a[5] and not BT.SENT_END.search(a[4]):
            near = [it for it in items[k + 1:] if -3 <= it[1] - a[3] <= 20 and min(it[2], a[2]) > max(it[0], a[0])]
            b = min(near, key=lambda it: it[1], default=None)
            if b is not None and len(b) > 5 and abs(b[0] - a[0]) <= 40 and not BT.BULLET.match(b[4]) and not BULLET.match(b[4]):
                items[k] = (min(a[0], b[0]), a[1], max(a[2], b[2]), b[3], BT.join_wrapped(a[4], b[4]), b[5])
                items.remove(b)
                continue
        k += 1
    return items


def merge_lines(ordered: list) -> list[str]:
    """한 줄이 한 블록으로 나오는 PDF에서, 바로 아래에 이어지는 줄을 한 문단으로 합친다.
    표·글머리표로 시작하는 줄·떨어진 줄·들여쓰기가 크게 다른 줄은 새 문단으로 둔다."""
    out: list[str] = []
    prev = None
    for it in ordered:
        text = it[4]
        is_table = text.startswith("|")
        joinable = (prev is not None and not is_table and not prev[5] and not BULLET.match(text)
                    and -3 <= it[1] - prev[3] <= 10 and abs(it[0] - prev[0]) <= 40)
        # 줄 간격이 넓거나 둘째 줄 들여쓰기가 달라도, 앞 줄이 꽉 차고 문장이 안 끝났으면 잇는다
        h = 16
        wrapped = (prev is not None and not is_table and not prev[5] and prev[6]
                   and not BT.SENT_END.search(out[-1]) and not BT.BULLET.match(text)
                   and -3 <= it[1] - prev[3] <= 1.3 * h)
        if wrapped:
            out[-1] = BT.join_wrapped(out[-1], text)
            prev = (prev[0], prev[1], max(prev[2], it[2]), it[3], True, False, len(it) > 5 and it[5])
            continue
        if joinable:
            out[-1] = out[-1].rstrip() + " " + " ".join(text.split("\n"))
            prev = (prev[0], prev[1], max(prev[2], it[2]), it[3], True, False, len(it) > 5 and it[5])
        else:
            out.append(text)
            prev = (it[0], it[1], it[2], it[3], True, is_table, len(it) > 5 and it[5])
    return [t.rstrip() for t in out]


def xy_cut(items: list, gap_y: float = 8.0, gap_x: float = 10.0) -> list:
    """읽는 순서 정하기(XY-cut): 위아래로 완전히 떨어진 띠로 먼저 나누고, 띠 안에서 좌우로 떨어진
    칸이 있으면 왼쪽 칸을 위에서 아래까지 다 읽은 뒤 오른쪽 칸을 읽는다. 항목 이름(왼쪽)과 내용(오른쪽)이 섞이지 않는다."""
    if len(items) <= 1:
        return list(items)
    for axis, gap in ((1, gap_y), (0, gap_x)):       # 1: 세로로 자르기(띠), 0: 가로로 자르기(칸)
        lo, hi = (1, 3) if axis == 1 else (0, 2)
        order = sorted(items, key=lambda it: (it[lo], it[3 - lo] if False else it[hi]))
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
            return [x for g in groups for x in xy_cut(g, gap_y, gap_x)]
    rows = []                                             # 더 못 나누면 위→아래로, 높이가 절반 넘게 겹치는 것끼리는 왼→오른쪽
    for it in sorted(items, key=lambda it: (it[1], it[0])):
        last = rows[-1][-1] if rows else None
        if last is not None and min(last[3], it[3]) - max(last[1], it[1]) > 0.5 * min(last[3] - last[1], it[3] - it[1]):
            rows[-1].append(it)
        else:
            rows.append([it])
    return [it for row in rows for it in sorted(row, key=lambda it: it[0])]


def main(project: Path) -> None:
    out_dir = project / "parsed"
    out_dir.mkdir(exist_ok=True)
    summary, failed = [], []
    with open(out_dir / "pages.jsonl", "w", encoding="utf-8") as jf:
        for pdf in sorted((project / "PDF").glob("*.pdf")):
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
            except Exception as e:  # 실패한 문서는 목록에 남기고 계속 진행
                failed.append([name, str(e)])
                print("실패:", name, e)
    with open(out_dir / "추출요약.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["문서", "쪽수", "글자수", "표 개수", "글자 거의 없는 쪽"])
        w.writerows(summary)
    if failed:
        with open(out_dir / "추출실패.csv", "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows([["문서", "오류"]] + failed)
    print(f"완료: {len(summary)}개 성공, {len(failed)}개 실패")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
