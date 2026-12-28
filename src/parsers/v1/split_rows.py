"""PDF 에 선이 모자라 짝이 흐트러진 표를 원본(HWP) 표를 보고 바로잡는다.

1) 행 나누기
PDF 에 가로선이 없으면 여러 행이 한 행으로 뭉쳐 '가<br>나<br>다 | 176<br>137<br>106'처럼 나온다. 줄 수가 칸마다 다르면 어느 값이
어느 항목의 것인지 알 수 없다(060번 64쪽, 072번 81쪽, 009번 5쪽).
우리 표의 한 행이 원본 표에서 이어진 여러 행을 열마다 이어 붙인 글과 똑같을 때만, 원본의 행대로 나눈다.
두 열 이상이 여러 조각이고 그 조각들이 같은 행에서 시작할 때(값의 짝이 있을 때)만 나눈다. 글자는 하나도 바꾸지 않는다.
2) 칸 배치 옮기기
선 없이 나란히 놓인 칸이 하나로 읽힌 표(028번 59쪽 '…', 066번 74쪽 서약자 서명란)는, 글자와 기호가
하나도 다르지 않은 원본 표가 있을 때 그 표의 행·열·합침을 그대로 쓴다. 일정표 막대(■)나 안쪽 표가 있는 표는 건드리지 않는다.
3) 흩어진 표 되돌리기
칸마다 떨어진 상자로 그린 표(015번 77쪽, 020번 12쪽, 083번 4쪽)는 본문 줄로 흩어져 어느 값이
어느 항목의 것인지 알 수 없다. 이어진 줄들의 글자와 기호가 원본 표 하나와 똑같고, 그 글자들이 쪽에서도 한자리에 모여 있을 때만
그 자리에 원본 표를 놓는다. 여러 조각으로 갈라진 서식도 한 표로 돌아온다(003번 71쪽).
4) 맞붙은 표 나누기
원본에서는 다른 표인데 틈 없이 맞붙어 그려져 한 표로 읽힌 것(070번 16~46쪽의 요구사항 표들)을 원본의 경계에서 나눈다.
위 행이 어떤 원본 표의 끝 행이고 아래 행이 그 뒤에 나오는 원본 표의 첫 행이며, 두 행이 이어진 원본 표가 없을 때만 나눈다.
5) 안쪽 표 떼어 내기
칸 안에 든 표의 선이 바깥 칸의 선과 닿아 있으면 선만 보고는 나눌 수 없어, 안쪽 표의 행마다 바깥 칸의 글이 되풀이된다(011번 73쪽,
060번 29쪽, 061번 26쪽). 원본에서 안쪽 표인 글자들이 한 네모 안에 빠짐없이 모여 있고 나머지 글자가 바깥 표와 똑같을 때만 둘로 나눈다.
6) 본문의 표와 표 파일 맞추기
같은 표인데 줄바꿈과 띄어쓰기가 본문(| … |)과 표 파일(HTML)에서 다른 칸이 2,200여 개 있었다. 원본이 있는 문서에서는 표 파일 쪽이
원본에 더 가까워(어긋난 자리 80 대 1,607) 본문의 줄을 표 파일의 글로 다시 적고, 원본이 없는 문서에서는 넘어간 줄을 이어 놓은 본문의
글을 표 파일에 적는다. 글자는 바꾸지 않는다.

사용: python -I -X utf8 src/parsers/v1/split_rows.py <데이터 폴더> [PDF 폴더]      (restore_spacing.py 다음에)
입력·갱신: data/parsed/pages_clean.jsonl, data/parsed/tables.jsonl / 기록: data/parsed/hwp_cell_layout.csv
"""
import csv
import html as H
import json
import re
import sys
import unicodedata
from collections import Counter
from functools import partial
from pathlib import Path

import pymupdf

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402
from glyphs import page_chars, plain  # noqa: E402
from make_doc_ids import read_numbers  # noqa: E402
from restore_spacing import html_text  # noqa: E402
from table_grid import NESTED  # noqa: E402
from table_render import FILL_MAX  # noqa: E402

CELL = re.compile(r"<td([^>]*)>(.*?)</td>", re.S)
LONE = re.compile(r"[:()\[\]{}~]+")          # 이 기호만 든 칸이 있는 원본 표는 쓰지 않는다 ('소속' | ':' 처럼 한 낱말을 잘게 나눈 서식, 분수의 괄호)
ARROWS = set("→➜➝➔➨⇒⇨▶▸►↓⇩▼↔")             # PDF 에서는 그림으로 그려져 글자로 남지 않기도 하는 화살표


def bare(t):
    return re.sub(r"\s+", "", H.unescape(re.sub(r"<[^>]+>", "", t.replace("<br>", "\n"))))


def keys(t):
    return re.sub(r"[^가-힣A-Za-z0-9]", "", bare(t))


def shown(c):
    """본문 줄의 칸을 HTML 칸과 같은 꼴로. 본문에는 '…' 같은 글이 꺾쇠 그대로 있어, 그냥 두면 태그로 잘못 읽는다(034번 30쪽)."""
    return H.escape(c.replace("<br>", "\n"), quote=False)


def span(attrs, name):
    m = re.search(name + r'="(\d+)"', attrs)
    return int(m.group(1)) if m else 1


def table_columns(t, by_head=False):
    """원본 표의 열마다 글이 있는 칸들: [(열, 이어 붙인 글, [(시작 자리, 끝 자리, 행, 세로칸, 빈칸 뺀 글)])]
    by_head: 첫 행의 칸 폭으로 열을 묶는다. '…' 한 열이 원본에서는 화살표·상자 자리로 잘게 나뉜 표가 있다(047번 7쪽, 009번 5쪽)."""
    group = {}
    if by_head:
        for r, c, rs, cs, _ in t["cells"]:
            if r == 0:
                group.update({c + i: c for i in range(cs)})
    cols = {}
    for r, c, rs, cs, s in sorted(t["cells"]):
        s = bare(plain(unicodedata.normalize("NFC", s)).replace("<", "&lt;"))
        if s:
            part = cols.setdefault(group.get(c, c), [])
            if part and part[-1][0] == r:             # 묶은 열에서 같은 행에 놓인 칸들은 한 조각
                part[-1] = (r, max(part[-1][1], rs), part[-1][2] + s)
            else:
                part.append((r, rs, s))
    out = []
    for c in sorted(cols):
        n, part, text = 0, [], ""
        for r, rs, s in cols[c]:
            k = len(keys(s.replace("<", "&lt;")))
            part.append((n, n + k, r, rs, s))
            n += k
            text += keys(s.replace("<", "&lt;"))
        out.append((c, text, part))
    return out


def find_run(cells, cols):
    """cells: 글이 있는 칸마다 (글자·숫자만, 빈칸만 뺀 글). 우리 표의 한 행(글이 있는 칸들의 글)이 원본 표에서 이어진 여러 행을 뭉친 것이면 열마다 [(행, 세로칸, 그 조각에서 우리 칸에 든 글자 수)].
    쪽이 넘어가며 첫 행의 앞부분이나 끝 행의 뒷부분이 다른 쪽에 있는 것도 찾는다(090번 77·78쪽). 아니면 None."""
    texts = [c[0] for c in cells]

    def pieces(k, part, at):
        a, b = at, at + len(texts[k])
        own = [(max(a, s), min(b, e), s, e, r, rs, w) for s, e, r, rs, w in part if min(b, e) > max(a, s) or (s == e and a < s < b)]
        # 글자도 숫자도 없는 조각('〃')이 앞뒤에 붙어 있으면 기호까지 같아지는 데까지 넣는다
        first, last = ([(s, e, s, e, r, rs, w) for s, e, r, rs, w in part if s == e == x] for x in (a, b))
        for m in range(len(first) + 1):
            for n in range(len(last) + 1):
                more = first[len(first) - m:] + own + last[:n]
                if "".join(o[6] for o in more) == cells[k][1]:
                    return more
        return own

    def search(k, frm, got):
        if k == len(texts):
            return check(got)
        for n in range(frm, len(cols)):
            _, text, part = cols[n]
            at = text.find(texts[k])
            while at >= 0:
                own = pieces(k, part, at)
                if not got or overlap(own, got[0][1]):
                    res = search(k + 1, n + 1, got + [(part, own)])
                    if res:
                        return res
                at = text.find(texts[k], at + 1)
        return None

    def overlap(a, b):
        return a[0][4] < b[-1][4] + b[-1][5] and b[0][4] < a[-1][4] + a[-1][5]

    def check(got):
        i, j = min(own[0][4] for _, own in got), max(own[-1][4] for _, own in got)
        if j <= i:
            return None
        head = any(own[0][0] > own[0][2] for _, own in got)
        tail = any(own[-1][1] < own[-1][3] for _, own in got)
        for part, own in got:
            if (own[0][0] > own[0][2] and own[0][4] > i) or (own[-1][1] < own[-1][3] and own[-1][4] + own[-1][5] <= j):
                return None                    # 잘린 조각은 첫 행과 끝 행에만 있을 수 있다
            mine = {o[4] for o in own}
            for s, e, r, rs, w in part:        # 사이에 있는 조각을 빠뜨렸으면 다른 행들이다
                if s < e and i <= r <= j and r not in mine and not (r == i and head) and not (r == j and tail):
                    return None
        return [[(r, rs, hi - lo, w if (lo, hi) == (s, e) else None) for lo, hi, s, e, r, rs, w in own] for _, own in got]

    return search(0, 0, [])


def worth(cols):
    """행을 나눠야 값의 짝이 보이는가: 두 열 이상이 여러 조각이고 같은 행에서 함께 시작하는 조각이 두 번 이상이거나,
    조각 수가 같고 순서대로 나란하다(021번 4쪽: 원본의 행이 반 줄씩 어긋나 있다). 나눌 행 목록 [열마다 {행 번호: (걸친 행 수, 조각)}] 또는 None."""
    multi = [c for c in cols if len(c) >= 2]
    if len(multi) < 2:
        return None
    begin = [{p[0] for p in c} for c in multi]
    starts = sorted(set().union(*begin, *[{p[0] for p in c} for c in cols]))
    if any(len(a & b) >= 2 for n, a in enumerate(begin) for b in begin[n + 1:]):
        rows = []
        for c in cols:
            rows.append({starts.index(p[0]): (max(1, sum(p[0] <= s < p[0] + p[1] for s in starts)), n) for n, p in enumerate(c)})
        return len(starts), rows
    size = {len(c) for c in multi}
    if len(size) == 1 and all(len(c) == 1 for c in cols if c not in multi) and all(
            a[0] < b[0] + b[1] and b[0] < a[0] + a[1] for c in multi[1:] for a, b in zip(multi[0], c)):
        m = size.pop()
        return m, [{n: (1, n) for n in range(m)} if len(c) == m else {0: (m, 0)} for c in cols]
    return None


def cut_text(text, parts):
    """칸의 글을 조각들의 글자 수대로 자른다. 자르는 자리는 되도록 줄바꿈(<br>)에 맞춘다. 못 자르면 None."""
    whole = all(w is not None for _, _, _, w in parts) and bare(text) == "".join(w for _, _, _, w in parts)
    want = [len(w) if whole else n for _, _, n, w in parts]
    if not whole and (sum(want) != len(keys(text)) or 0 in want):
        return None
    pos = []                                   # 세는 글자들의 자리
    for m in re.finditer(r"<br>|&[#\w]+;|.", text, re.S):
        ch = H.unescape(m.group(0))
        if m.group(0) != "<br>" and (not ch.isspace() if whole else re.fullmatch(r"[가-힣A-Za-z0-9]", ch)):
            pos.append(m.start())
    out, n, start = [], 0, 0
    for w in want[:-1]:
        n += w
        lo, hi = pos[n - 1] + 1, pos[n]
        br = text.rfind("<br>", lo, hi)
        at = br if br >= 0 else hi
        out.append(text[start:at].strip())
        start = at + (4 if br >= 0 else 0)
    return out + [text[start:].strip()]


def split_html(html, tables, known):
    """표 HTML 의 행을 나눈다: (새 HTML, [(행의 글, 행 수, 열마다 {행: (걸친 행 수, 조각 번호)}, 열마다 조각들)])
    tables: 문서의 원본 표들(table_columns), known: 원본에 그대로 있는 행들의 글."""
    rows = [[[a, t] for a, t in CELL.findall(r)] for r in re.findall(r"<tr>(.*?)</tr>", html, re.S)]
    done = []
    r = 0
    while r < len(rows):
        full = [c for c in rows[r] if keys(c[1])]
        texts = tuple(keys(c[1]) for c in full)
        if len(full) < 2 or sum("<br>" in c[1] for c in full) < 2 or texts in known:
            r += 1
            continue
        plan = None
        for cols in tables:
            run = find_run([(keys(c[1]), bare(c[1])) for c in full], cols)
            # 화살표만 든 조각은 놓인 순서가 원본과 다르면 자를 자리를 알 수 없다. 앞 조각에 붙여 둔다(047번 7쪽)
            run = run and [p if cut_text(c[1], p) else [q for q in p if q[2]] for c, p in zip(full, run)]
            plan = run and worth(run)
            if plan:
                break
        if not plan or any(span(c[0], "rowspan") > 1 and len(p) > 1 for c, p in zip(full, plan[1])):
            r += 1
            continue
        cuts = [cut_text(c[1], p) for c, p in zip(full, run)]
        if any(c is None for c in cuts):
            r += 1
            continue
        size, where = plan
        new = [[] for _ in range(size)]
        mine = {id(c): (w, cut) for c, w, cut in zip(full, where, cuts)}
        for c in rows[r]:
            tall = span(c[0], "rowspan")
            attrs = re.sub(r'\s*rowspan="\d+"', "", c[0])
            w, cut = mine.get(id(c), ({}, []))
            if not w or w.get(0, (0, 0))[0] == size or tall > 1:      # 나누지 않는 칸은 나뉜 행들을 모두 덮는다
                new[0].append([f' rowspan="{tall + size - 1}"' + attrs, c[1]])
                continue
            q = 0
            while q < size:
                n, t = (w[q][0], cut[w[q][1]]) if q in w else (1, "")
                n = max(1, min([n] + [x - q for x in w if x > q]))
                new[q].append([(f' rowspan="{n}"' if n > 1 else "") + attrs, t])
                q += n
        # 위에서 내려와 이 행을 덮는 칸은 늘어난 만큼 세로로 늘인다
        for r0 in range(r):
            for c in rows[r0]:
                rs = span(c[0], "rowspan")
                if r0 + rs > r:
                    c[0] = re.sub(r'rowspan="\d+"', f'rowspan="{rs + size - 1}"', c[0])
        done.append((texts, size, where, run, [span(c[0], "rowspan") > 1 for c in full]))
        rows[r:r + 1] = new
        r += size
    if not done:
        return html, []
    return "<table>" + "".join("<tr>" + "".join(f"<td{a}>{t}</td>" for a, t in row) + "</tr>" for row in rows) + "</table>", done


def split_lines(text, done):
    """본문에 든 같은 표의 줄(| … |)을 똑같이 나눈다. 못 찾으면 None."""
    lines = text.split("\n")
    for texts, size, where, run, tall in done:
        for n, ln in enumerate(lines):
            if not ln.startswith("| ") or not ln.endswith(" |"):
                continue
            cells = [c.strip() for c in ln[1:-1].split("|")]
            found, k = {}, 0
            for i, c in enumerate(cells):
                if k < len(texts) and keys(shown(c)) == texts[k]:
                    found[i] = k
                    k += 1
                elif k and keys(shown(c)) and keys(shown(c)) == texts[k - 1]:      # 가로로 합친 칸의 되풀이
                    found[i] = k - 1
            if k < len(texts):
                continue
            new = [[] for _ in range(size)]
            for i, c in enumerate(cells):
                short = len(c.replace("<br>", "")) <= FILL_MAX
                w = where[found[i]] if i in found else {}
                if not w or w.get(0, (0, 0))[0] == size or tall[found[i]]:
                    col = [c if q == 0 or short else "" for q in range(size)]
                else:
                    cut = cut_text(c, run[found[i]])
                    if cut is None:
                        break
                    col = [""] * size
                    for q, (m, p) in w.items():
                        for x in range(q, q + m):
                            if x == q or (x not in w and len(cut[p].replace("<br>", "")) <= FILL_MAX):
                                col[x] = cut[p]
                for q in range(size):
                    new[q].append(col[q])
            else:
                lines[n] = "\n".join(re.sub(" {2,}", " ", "| " + " | ".join(x) + " |") for x in new)
                break
        else:
            return None
    return "\n".join(lines)


def cells_of(html):
    """HTML 표의 칸들: [(행, 열, 세로칸, 가로칸, 글)]"""
    taken, out = set(), []
    for r, row in enumerate(re.findall(r"<tr>(.*?)</tr>", html, re.S)):
        c = 0
        for a, t in CELL.findall(row):
            while (r, c) in taken:
                c += 1
            rs, cs = span(a, "rowspan"), span(a, "colspan")
            taken |= {(r + i, c + j) for i in range(rs) for j in range(cs)}
            out.append((r, c, rs, cs, t))
            c += cs
    return out


def rows_of(cells):
    """글이 있는 칸이 시작하는 행마다 그 칸들의 글(글자·숫자만). 차례는 왼쪽부터"""
    rows = {}
    for r, c, _, _, t in sorted(cells, key=lambda x: x[:2]):
        if keys(t):
            rows.setdefault(r, []).append(keys(t))
    return [tuple(rows[r]) for r in sorted(rows)]


def source_tables(hwp):
    """원본 표들의 칸들과, 글자 구성으로 찾을 수 있게 모은 것: ([칸들], {(글자 수, 글자 묶음): [칸들]})"""
    out, order = {}, []
    for t in hwp:
        cells = []
        for r, c, rs, cs, s in t["cells"]:
            s = plain(unicodedata.normalize("NFC", s))
            s = "\n".join(x for x in (re.sub(r"\s+", " ", ln).strip() for ln in s.split("\n")) if x)
            cells.append((r, c, rs, cs, H.escape(s).replace("\n", "<br>")))
        count = Counter("".join(bare(x[4]) for x in cells))
        order.append(cells)
        out.setdefault((sum(count.values()), frozenset(count.items())), []).append(cells)
    return order, out


def adopt(html, sources):
    """글자와 기호가 똑같은 원본 표가 있고 칸이 다르게 나뉘어 있으면 원본의 칸들을 돌려준다. 아니면 None."""
    if NESTED in html:
        return None
    ours = cells_of(html)
    count = Counter("".join(bare(x[4]) for x in ours))
    found = sources.get((sum(count.values()), frozenset(count.items())), [])
    if not found or sum(count.values()) < 6:
        return None
    mine = rows_of(ours)
    if any(rows_of(f) == mine for f in found):
        return None
    f = found[0]
    if any(LONE.fullmatch(bare(x[4])) for x in f):
        return None
    if Counter(keys(x[4]) for x in ours if keys(x[4])) != Counter(keys(x[4]) for x in f if keys(x[4])):
        return f                                    # 우리 칸 하나에 원본 칸 여럿이 뭉쳐 있다
    # 칸은 같고 행만 다르면, 글이 드문드문한 그림 같은 표(095번 120쪽 흐름도)에서만 원본의 자리를 쓴다
    if len(rows_of(f)) == len(mine) and sum(bool(keys(x[4])) for x in f) < 0.5 * len(f):
        return f
    return None


def lay_out(cells):
    """칸들 → (HTML, 본문 줄들, 행 수, 열 수). 본문 줄을 만드는 방법은 table_render.table_markdown 과 같다."""
    nr, nc = max(r + rs for r, _, rs, _, _ in cells), max(c + cs for _, c, _, cs, _ in cells)
    at = {(r, c): (rs, cs, t) for r, c, rs, cs, t in cells}
    grid, taken, rows = [[""] * nc for _ in range(nr)], set(), []
    for r in range(nr):
        tds = []
        for c in range(nc):
            if (r, c) in taken:
                continue
            rs, cs, t = at.get((r, c), (1, 1, ""))
            taken |= {(r + i, c + j) for i in range(rs) for j in range(cs)}
            tds.append("<td" + (f' rowspan="{rs}"' if rs > 1 else "") + (f' colspan="{cs}"' if cs > 1 else "") + f">{t}</td>")
            s = H.unescape(t).replace("|", "/")
            for i in range(rs):
                for j in range(cs):
                    grid[r + i][c + j] = s if (i, j) == (0, 0) or len(s.replace("<br>", "")) <= FILL_MAX and NESTED not in s else ""
        rows.append("<tr>" + "".join(tds) + "</tr>")
    fresh = sorted({r for (r, _), (_, _, t) in at.items() if t.strip()})
    lines = [re.sub(" {2,}", " ", "| " + " | ".join(grid[r]) + " |") for r in fresh]
    return "<table>" + "".join(rows) + "</table>", lines, nr, nc


def find_lines(lines, cells, used=()):
    """본문 줄들에서 표(칸들)의 줄이 시작하는 자리와 줄 수. 못 찾으면 None."""
    def mark(t):                                   # 글자 없이 기호만 든 칸은 기호로 견준다
        return keys(t) or bare(t).replace("|", "/")

    rows = {}
    for r, _, _, _, t in sorted(cells, key=lambda x: x[:2]):
        if bare(t):
            rows.setdefault(r, []).append(mark(t))
    want = [rows[r] for r in sorted(rows)]

    def holds(ln, row):
        if not ln.startswith("| ") or not ln.endswith(" |"):
            return False
        k = 0
        for c in ln[1:-1].split("|"):
            k += k < len(row) and mark(shown(c)) == row[k]
        return k == len(row)

    for i in range(len(lines) - len(want) + 1 if want else 0):
        if i not in used and all(holds(a, b) for a, b in zip(lines[i:i + len(want)], want)):
            return i, len(want)
    return None


def swap_lines(text, old, new):
    """본문에서 표 old(칸들)의 줄들을 찾아 new(줄들)로 바꾼다. 못 찾으면 None."""
    lines = text.split("\n")
    at = find_lines(lines, old)
    return at and "\n".join(lines[:at[0]] + new + lines[at[0] + at[1]:])


def blocks_of(text, tables):
    """쪽의 줄들을 차례대로 [(시작 줄, 끝 줄, 빈칸 뺀 글, 표 또는 None)]. 한 표의 줄들은 한 덩어리로 묶고,
    어느 표의 것인지 모르는 표 줄은 글을 None 으로 둔다."""
    lines, at, out = text.split("\n"), {}, []
    for t in tables:
        hit = find_lines(lines, cells_of(t["html"]), at)
        if hit:
            at[hit[0]] = (hit[1], t)
    i = 0
    while i < len(lines):
        n, t = at.get(i, (1, None))
        if t:
            out.append((i, i + n, "".join(bare(x[4]) for x in cells_of(t["html"])), t))
        elif lines[i].startswith("| "):
            out.append((i, i + 1, None, None))
        elif lines[i].strip():
            out.append((i, i + 1, bare(H.escape(lines[i], quote=False)), None))
        i += n
    return out


def find_block(blocks, cells):
    """글자와 기호가 표 cells 와 똑같은, 이어진 덩어리들의 범위 (처음, 끝). 없으면 None.
    원본에만 있는 화살표는 PDF 에서 그림으로 그린 것일 수 있으므로 모자라도 된다."""
    whole = "".join(bare(x[4]) for x in cells)
    letters, n, full = Counter(keys(whole.replace("<", "&lt;"))), len(keys(whole.replace("<", "&lt;"))), Counter(whole)
    word = [None if b[2] is None else keys(b[2].replace("<", "&lt;")) for b in blocks]
    for i in range(len(blocks)):
        if not word[i]:
            continue
        got, size, j = Counter(), 0, i
        while j < len(blocks) and word[j] is not None and size < n:
            got += Counter(word[j])
            size += len(word[j])
            j += 1
        if size != n or got != letters:
            continue
        a = i                                       # 앞뒤에 기호만 든 줄이 더 있으면 기호까지 같아지는 데까지 넣는다
        while True:
            for z in range(j, len(blocks) + 1):
                if z > j and word[z - 1] != "":
                    break
                part = Counter("".join(b[2] for b in blocks[a:z]))
                if not part - full and set(full - part) <= ARROWS:
                    return a, z
            if a == 0 or word[a - 1] != "":
                break
            a -= 1
    return None


def scattered(cells, part):
    """원본 표 cells 의 한 행에 놓인 값들의 짝이 본문 덩어리들 part 에서 끊겼는가"""
    rows = {}
    for r, c, _, _, t in sorted(cells, key=lambda x: x[:2]):
        if keys(t):
            rows.setdefault(r, []).append((c, keys(t)))
    multi = {r: "".join(t for _, t in v) for r, v in rows.items() if len(v) >= 2}
    known = {q for b in part if b[3] for q in rows_of(cells_of(b[3]["html"]))}
    lost = [r for r in multi if tuple(t for _, t in rows[r]) not in known]
    if len(rows) < 2 or not lost:
        return False
    flat = "".join(keys(b[2].replace("<", "&lt;")) for b in part)
    # 이름과 내용 두 칸이 차례로 이어져 있으면 그대로 읽어도 짝이 보인다 (043번 5쪽)
    if all(len(rows[r]) == 2 for r in multi) and all(multi[r] in flat for r in lost):
        return False
    # 이름 칸 아래 내용 칸이 놓인 묶음을 하나씩 이어 읽었으면 그대로 둔다 (019번 5쪽 기능별 요구사항)
    order = sorted(rows)
    return not (len(order) % 2 == 0 and all(
        [c for c, _ in rows[h]] == [c for c, _ in rows[t]] and "".join(x[1] + y[1] for x, y in zip(rows[h], rows[t])) in flat
        for h, t in zip(order[::2], order[1::2])))


def place(chars, cells):
    """표의 글자들이 쪽에서 놓인 자리 [x0, y0, x1, y1]. 위아래로 이어진 한자리에 모여 있지 않으면 None.
    위의 글과 같은 글자가 되풀이되면('…') 한두 행 위도 글자 구성이 같으므로, 첫 행(없으면 끝 행)의 글자가 제자리에 오는 곳을 고른다(081번 75쪽)."""
    want = Counter(keys("".join(x[4] for x in cells)))
    n = sum(want.values())
    chars = sorted((c for c in chars if re.fullmatch(r"[가-힣A-Za-z0-9]", c[4])), key=lambda c: c[1] + c[3])
    diff = Counter(c[4] for c in chars[:n])
    diff.subtract(want)
    off, hits = sum(v != 0 for v in diff.values()), []
    for i in range(len(chars) - n + 1):
        if i:
            for c, d in ((chars[i - 1][4], -1), (chars[i + n - 1][4], 1)):
                off -= diff[c] != 0
                diff[c] += d
                off += diff[c] != 0
        if off == 0:
            hits.append(i)
    if not hits:
        return None
    rows = [x[0] for x in cells if keys(x[4])]
    head, foot = (Counter(keys("".join(x[4] for x in cells if x[0] == f(rows)))) for f in (min, max))
    a, b = sum(head.values()), sum(foot.values())
    spot = next((i for i in hits if Counter(c[4] for c in chars[i:i + a]) == head), None)
    if spot is None:
        spot = next((i for i in hits if Counter(c[4] for c in chars[i + n - b:i + n]) == foot), hits[0])
    own = chars[spot:spot + n]
    return [round(f(c[k] for c in own), 1) for f, k in ((min, 0), (min, 1), (max, 2), (max, 3))]


def recount(page, tables, old, now):
    """안쪽 표 old 들이 한 표로 합쳐지거나 now 개로 나뉘면, 바깥 칸의 자리 표시 수도 그만큼 고친다(001번 9쪽).
    합친 조각들 사이에 있던 화살표는 합친 표 안에 들어 있으므로 바깥 칸에서 뺀다(015번 14쪽)."""
    def within(a, b):
        return a[0] >= b[0] - 2 and a[1] >= b[1] - 2 and a[2] <= b[2] + 2 and a[3] <= b[3] + 2

    outer = [t for t in tables if NESTED in t["html"] and not any(t is x for x in old) and all(within(x["bbox"], t["bbox"]) for x in old)]
    if not outer or len(old) == now:
        return
    t = min(outer, key=lambda t: (t["bbox"][2] - t["bbox"][0]) * (t["bbox"][3] - t["bbox"][1]))
    own = [x for x in tables if x is not t and within(x["bbox"], t["bbox"])]
    own = [x for x in own if not any(y is not x and within(x["bbox"], y["bbox"]) for y in own)]
    cells, rows = cells_of(t["html"]), {}
    for r, c, _, _, s in cells:
        if NESTED in s:
            rows.setdefault(r, []).append((c, s.count(NESTED)))
    own.sort(key=lambda x: x["bbox"][1] + x["bbox"][3])
    for r in sorted(rows):                          # 표시가 있는 칸마다 그 안에 놓인 표들을 위에서, 왼쪽에서부터 짝짓는다
        n = sum(k for _, k in rows[r])
        here, own = sorted(own[:n], key=lambda x: x["bbox"][0] + x["bbox"][2]), own[n:]
        for c, k in sorted(rows[r]):
            mine, here = sorted(here[:k], key=lambda x: x["bbox"][1] + x["bbox"][3]), here[k:]
            spot = next((i for i, x in enumerate(mine) if x is old[0]), None)
            if spot is None or not all(any(x is y for y in mine) for x in old):
                continue

            def fix(s):
                part = s.split("<br>")
                at = [i for i, x in enumerate(part) if x.strip() == NESTED]
                if len(at) < spot + len(old):
                    return s
                lo, hi = at[spot], at[spot + len(old) - 1] + 1
                if now < len(old) and hi < len(part) and part[hi].strip() in ARROWS:
                    hi += 1
                tail = part[hi - 1][len(part[hi - 1].rstrip()):]           # 본문 줄에서는 칸 끝의 빈칸을 남긴다
                return "<br>".join(part[:lo] + [NESTED] * now + part[hi:]) + (tail if hi == len(part) else "")

            lines, where = page["text"].split("\n"), sorted({q for q, _, _, _, s in cells if bare(s)})
            at = find_lines(lines, cells)
            if not at:
                return
            split = lines[at[0] + where.index(r)].split("|")
            split[c + 1] = (" " if split[c + 1].startswith(" ") else "") + fix(split[c + 1].lstrip(" "))
            lines[at[0] + where.index(r)] = "|".join(split)
            page["text"] = "\n".join(lines)
            t["html"] = lay_out([(a, b, rs, cs, fix(s) if (a, b) == (r, c) else s) for a, b, rs, cs, s in cells])[0]
            t["text"] = html_text(t["html"])
            return


def lift(page, tables, sources, chars):
    """본문 줄로 흩어진 원본 표를 그 자리에 되돌린다. page 의 글과 tables(그 쪽의 표 목록)를 고치고 되돌린 표들을 돌려준다.
    chars: 쪽의 글자들을 돌려주는 함수(필요할 때만 PDF 를 연다)."""
    done, blocks = [], blocks_of(page["text"], tables)
    total = Counter("".join(keys((b[2] or "").replace("<", "&lt;")) for b in blocks))
    for cells, letters in sources:
        if letters - total:
            continue
        at = find_block(blocks, cells)
        # 표 하나로 읽힌 것은 앞의 adopt 가 이미 정했다
        if not at or at[1] - at[0] == 1 or not scattered(cells, blocks[at[0]:at[1]]):
            continue
        part = blocks[at[0]:at[1]]
        box = place(chars(), cells)
        if box is None and all(b[3] for b in part):              # 바깥 표의 칸 안에 있어 옆 칸의 글과 높이가 겹치는 표 (015번 14쪽)
            box = [f(b[3]["bbox"][k] for b in part) for f, k in ((min, 0), (min, 1), (max, 2), (max, 3))]
        if box is None:
            done.append((None, cells, part))
            continue
        html, lines, nr, nc = lay_out(cells)
        text = page["text"].split("\n")
        head, tail = text[:part[0][0]], text[part[-1][1]:]
        page["text"] = "\n".join(head + ([""] if head and head[-1].strip() else []) + lines + ([""] if tail and tail[0].strip() else []) + tail)
        old = [b[3] for b in part if b[3]]
        if len(old) > 1:
            recount(page, tables, old, 1)
        after = [b[3] for b in blocks[at[1]:] if b[3]]
        spot = next((k for k, t in enumerate(tables) if any(t is x for x in old + after)), len(tables))
        new = {"table_id": "", "doc": page["doc"], "page": page["page"], "bbox": box, "n_rows": nr, "n_cols": nc, "html": html,
               "text": html_text(html), "method": "hwp_cells"}
        tables[:] = [t for t in tables[:spot] if not any(t is x for x in old)] + [new] + [t for t in tables[spot:] if not any(t is x for x in old)]
        done.append((new, cells, part))
        blocks = blocks_of(page["text"], tables)
    return done


def seams(cells, order):
    """맞붙은 표들이 한 표로 읽힌 자리: [아래 표의 첫 행 번호]. order: 문서의 원본 표마다 글이 있는 행들(rows_of)
    쪽의 첫 행은 앞 쪽에서 넘어와 앞부분이 잘려 있을 수 있으므로, 가장 긴 칸이 원본 행의 끝과 같으면 같은 행으로 본다(015번 20쪽)."""
    rows = {}
    for r, _, _, _, t in sorted(cells, key=lambda x: x[:2]):
        if keys(t):
            rows.setdefault(r, []).append(keys(t))
    at, out = sorted(rows), []
    for k, (a, b) in enumerate(zip(at, at[1:])):
        if any(r < b < r + rs and keys(t) for r, _, rs, _, t in cells):
            continue
        up, low = tuple(rows[a]), tuple(rows[b])
        tail = max(up, key=len) if k == 0 else ""

        def same(q):
            return q == up or len(tail) >= 4 and any(x.endswith(tail) for x in q)

        below = [j for j, q in enumerate(order) if len(q) >= 2 and q[0] == low]
        if below and any(len(q) >= 2 and same(q[-1]) for q in order[:below[-1]]) and not any(
                q == low and same(p) for t in order for p, q in zip(t, t[1:])):
            out.append(b)
    return out


def openers(tables):
    """원본이 없는 문서에서 요구사항 표를 여는 이름들. 표의 첫 행 첫 칸에 다섯 번 넘게 나오고, 가운데 행에는 그보다 적게 나온다.
    원본이 있는 96개 문서에서 이 이름으로 나누면 43곳 가운데 41곳이 원본의 경계와 같았다(2026-12-17)."""
    first, later = Counter(), Counter()
    for t in tables:
        rows = {}
        for r, c, _, _, s in sorted(cells_of(t["html"]), key=lambda x: x[:2]):
            if keys(s):
                rows.setdefault(r, []).append((c, keys(s)))
        for k, r in enumerate(sorted(rows)):
            if rows[r][0][0] == 0 and (k or len(rows[r]) >= 2):
                (later if k else first)[rows[r][0][1]] += 1
    return {h for h, n in first.items() if h.startswith("요구사항") and n >= 5 and later[h] < n}


def seams_by_name(cells, names):
    """원본이 없는 문서에서 맞붙은 표의 경계: 표 가운데 행이 표를 여는 이름으로 시작하고, 위 행은 '…' 행이 아니다(040번 25쪽)"""
    rows = {}
    for r, c, _, _, t in sorted(cells, key=lambda x: x[:2]):
        if keys(t):
            rows.setdefault(r, []).append((c, keys(t)))
    at = sorted(rows)
    return [b for a, b in zip(at, at[1:]) if rows[b][0][0] == 0 and rows[b][0][1] in names and len(rows[b]) >= 2
            and not rows[a][0][1].startswith("요구사항") and not any(r < b < r + rs and keys(t) for r, _, rs, _, t in cells)]


def part_table(t, page, cuts, chars):
    """표 t 를 행 cuts 앞에서 나눈 표들. 본문(page)의 줄들도 같은 자리에서 나눈다. 본문이나 쪽에서 자리를 찾지 못하면 None."""
    cells = cells_of(t["html"])
    ends = [0] + cuts + [max(r + rs for r, _, rs, _, _ in cells)]
    lines = page["text"].split("\n")
    at = find_lines(lines, cells)
    if not at:
        return None
    rows = sorted({r for r, _, _, _, s in cells if bare(s)})           # 본문 줄마다 몇 번째 행인지
    x0, y0, x1, y1 = t["bbox"]
    chars = [c for c in chars if x0 - 1 <= (c[0] + c[2]) / 2 <= x1 + 1 and y0 - 1 <= (c[1] + c[3]) / 2 <= y1 + 1]      # 옆 칸의 글이 섞이지 않게(001번 9쪽)
    ink = sorted((c for c in chars if re.fullmatch(r"[가-힣A-Za-z0-9]", c[4])), key=lambda c: c[1] + c[3])
    parts, body, boxes, done = [], [], [], 0
    for lo, hi in zip(ends, ends[1:]):
        own = [(max(r, lo) - lo, c, min(r + rs, hi) - max(r, lo), cs, s if r >= lo else "") for r, c, rs, cs, s in cells if r < hi and r + rs > lo]
        left = sorted({c for _, c, _, _, _ in own})                    # 이 부분에서 나뉘지 않는 열은 합친다
        parts.append([(r, left.index(c), rs, sum(c <= x < c + cs for x in left), s) for r, c, rs, cs, s in own])
        texts = [(*x[:4], x[4].replace(NESTED, "")) for x in own]
        n = len(keys("".join(x[4] for x in texts)))                    # 위에서부터 차례로 자른다. 표마다 같은 행이 되풀이되면(025번 55쪽 '…')
        boxes.append(place(ink[done:done + n], texts) or place(chars, texts))                      # 글자 구성만 보고는 한 행 위를 고른다
        done += n
        for n, r in enumerate(rows):
            if lo <= r < hi:
                split = [x.strip() for x in lines[at[0] + n][1:-1].split("|")]
                body.append(re.sub(" {2,}", " ", "| " + " | ".join(split[x] for x in left) + " |"))
        body.append("")
    if any(a is None and b is None for a, b in zip(boxes, boxes[1:])):
        return None
    page["text"] = "\n".join(lines[:at[0]] + body[:-1] + lines[at[0] + at[1]:])
    ys = [y0] + [round((a[3] + b[1]) / 2 if a and b else a[3] + 2 if a else b[1] - 2, 1) for a, b in zip(boxes, boxes[1:])] + [y1]
    out = []
    for own, a, b in zip(parts, ys, ys[1:]):
        html, _, nr, nc = lay_out(own)
        out.append(dict(t, table_id="", bbox=[x0, a, x1, b], n_rows=nr, n_cols=nc, html=html, text=html_text(html)))
    return out


def bring_up(page, own, spot, count):
    """나눈 표 own[spot:spot+count] 뒤에 놓인 안쪽 표들을, 네모가 그 표를 품는 조각의 바로 뒤로 옮긴다(본문의 차례도 같이).
    그대로 두면 PMR-005 칸 안의 '…' 표가 PMR-006 뒤에 나온다(076번 30쪽). 본문에서 이어진 자리를 찾지 못하면 그대로 둔다."""
    end, home = spot + count, {}
    while end < len(own):
        x0, y0, x1, y1 = own[end]["bbox"]
        k = next((k for k, (a, b, c, d) in enumerate(t["bbox"] for t in own[spot:spot + count]) if a - 2 <= x0 and b - 2 <= y0 and x1 <= c + 2 and y1 <= d + 2), None)
        if k is None:
            break
        home[end] = k
        end += 1
    turn = sorted(range(spot, end), key=lambda i: home.get(i, i - spot))
    if turn == list(range(spot, end)):
        return
    lines, at = page["text"].split("\n"), {}
    for t in own[spot:end]:
        hit = find_lines(lines, cells_of(t["html"]), at)
        if not hit:
            return
        at[hit[0]] = hit[0] + hit[1]
    if any(b < a or "".join(lines[a:b]).strip() for a, b in zip(at.values(), list(at)[1:])):
        return
    body = [lines[a:b] for a, b in at.items()]
    page["text"] = "\n".join(lines[:min(at)] + [x for i in turn for x in body[i - spot] + [""]][:-1] + lines[max(at.values()):])
    own[spot:end] = [own[i] for i in turn]


def letters(cells):
    """칸들의 글자와 기호 구성"""
    return Counter("".join(bare(x[4]) for x in cells).replace(bare(NESTED), ""))


def take_out(t, page, nested, chars):
    """바깥 칸의 선에 닿아 바깥 표와 한 표로 읽힌 안쪽 표를 떼어 낸다: [바깥 표, 안쪽 표]. 원본과 맞지 않으면 None.
    nested: 문서의 [(안쪽 표의 글자 구성, 바깥 표의 글자 구성, 바깥 표의 칸들, 안쪽 표가 든 칸의 번호)], chars: 쪽의 글자들을 돌려주는 함수"""
    cells = cells_of(t["html"])
    whole = letters(cells)
    for inside, outside, outer, spot in nested:
        if inside + outside != whole:
            continue
        ys, xs = ({x[i] for x in cells} | {x[i] + x[i + 2] for x in cells} for i in (0, 1))
        found = None
        for lo, hi, left, right in sorted(((a, b, c, d) for a in ys for b in ys if a < b for c in xs for d in xs if c < d), key=lambda x: (x[1] - x[0]) * (x[3] - x[2])):
            box = [x for x in cells if x[0] < hi and x[0] + x[2] > lo and x[1] < right and x[1] + x[3] > left]          # 네모에 걸친 칸들
            if all(lo <= r and r + rs <= hi and left <= c and c + cs <= right for r, c, rs, cs, _ in box) and letters(box) == inside:
                found = box
                break
        rest = [x for x in cells if not found or x not in found]
        if not found or not any(keys(x[4]) and x[0] <= lo and x[0] + x[2] >= hi for x in rest) or any(NESTED in x[4] for x in rest):
            continue                                                   # 옆에 이름 칸이 없는 틀(025번 10쪽)은 되풀이되는 글이 없어 그대로 둔다
        home = keys(outer[spot][4])                                    # 안쪽 표가 든 칸의 글: 표의 위와 아래에 나뉘어 있다
        near = [x for x in rest if keys(x[4]) and keys(x[4]) in home and x[1] < right and x[1] + x[3] > left]
        up, low = [x[4] for x in near if x[0] + x[2] <= lo], [x[4] for x in near if x[0] >= hi]
        if keys("".join(up + low)) != home:
            continue
        lines = page["text"].split("\n")
        at = find_lines(lines, cells)
        x0, y0, x1, y1 = t["bbox"]
        ink = [c for c in chars() if x0 - 1 <= (c[0] + c[2]) / 2 <= x1 + 1 and y0 - 1 <= (c[1] + c[3]) / 2 <= y1 + 1]
        edges = sorted({round(c[0], 1) for c in ink})                  # 왼쪽 이름 칸의 글을 빼 가며 찾은 자리 가운데 가장 좁은 것
        area = min((b for b in (place([c for c in ink if c[0] >= e - 0.1], found) for e in edges) if b),
                   key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=None)
        if not at or not area:
            return None
        ys, xs = sorted({x[0] for x in found}), sorted({x[1] for x in found})
        own = [(ys.index(r), xs.index(c), sum(r <= y < r + rs for y in ys), sum(c <= x < c + cs for x in xs), s) for r, c, rs, cs, s in found]
        around = [(*x[:4], "<br>".join(up + [NESTED] + low) if k == spot else x[4]) for k, x in enumerate(outer)]
        out, body = [], []
        for part, bbox in ((around, t["bbox"]), (own, area)):
            html, rows, nr, nc = lay_out(part)
            out.append(dict(t, table_id="", bbox=bbox, n_rows=nr, n_cols=nc, html=html, text=html_text(html)))
            body += rows + [""]
        page["text"] = "\n".join(lines[:at[0]] + body[:-1] + lines[at[0] + at[1]:])
        return out
    return None


def agree(page, tables, sourced):
    """쪽의 본문에 적힌 표와 표 파일의 칸 글을 같게 맞춘다. sourced: 원본(HWP)이 있는 문서인가. 돌려주는 것: 맞춘 표의 수"""
    lines, used, count = page["text"].split("\n"), {}, 0

    def squash(s):
        return re.sub(r"\s+", "", s.replace("<br>", ""))

    def told(line):
        """줄에 적힌 칸들의 글. 합친 칸이 되풀이된 것은 한 번만"""
        out = [squash(x) for x in line[1:-1].split("|")]
        return [x for k, x in enumerate(out) if x and (k == 0 or x != out[k - 1])]

    for t in tables:
        cells = cells_of(t["html"])
        at = find_lines(lines, cells, used)
        if not at:
            continue
        used[at[0]] = t
        rows = sorted({r for r, _, _, _, s in cells if bare(s)})
        now = lines[at[0]:at[0] + at[1]]
        if now == lay_out(cells)[1]:
            continue
        if not sourced:
            body = {r: [x.strip() for x in ln[1:-1].split("|")] for r, ln in zip(rows, now)}
            mine = []
            for r, c, rs, cs, s in cells:
                x = next((x for x in body.get(r, ())[c:] if bare(x) and squash(x) == squash(H.unescape(s))), None)
                mine.append((r, c, rs, cs, shown(x).replace("\n", "<br>") if x else s))
            cells = mine
            t["html"] = lay_out(cells)[0]
            t["text"] = html_text(t["html"])
        fixed = [b if told(a) == told(b) else a for a, b in zip(now, lay_out(cells)[1])]
        lines[at[0]:at[0] + at[1]] = fixed
        count += 1
    page["text"] = "\n".join(lines)
    return count


def one_doc(hwp):
    """문서 하나의 원본 표들 → (열 둘 이상인 표들의 열별 글, 원본에 그대로 있는 행들, 글자 구성으로 찾는 표들, 짝이 있는 표들과 그 글자 수, 표마다 행들,
    안쪽 표들과 그 바깥 표)"""
    known = set()
    for t in hwp:
        rows = {}
        for r, c, rs, cs, s in sorted(t["cells"]):
            rows.setdefault(r, []).append(keys(plain(unicodedata.normalize("NFC", s)).replace("<", "&lt;")))
        known |= {tuple(k for k in v if k) for v in rows.values()}
    cols = [table_columns(t) for t in hwp] + [table_columns(t, True) for t in hwp if any(r == 0 and cs > 1 for r, _, _, cs, _ in t["cells"])]
    order, sources = source_tables(hwp)
    pairs = [(c, Counter(keys("".join(x[4] for x in c)))) for c in order if len(rows_of(c)) >= 2 and max(map(len, rows_of(c))) >= 2]
    at = {t["id"]: n for n, t in enumerate(hwp)}
    nested = [(letters(order[n]), letters(order[at[t["parent"][0]]]), order[at[t["parent"][0]]], t["parent"][1])
              for n, t in enumerate(hwp) if t.get("parent") and len(rows_of(order[n])) >= 2]
    return [c for c in cols if len(c) >= 2], known, sources, [x for x in pairs if sum(x[1].values()) >= 6], [rows_of(c) for c in order], nested


def load_hwp(root: Path) -> dict:
    """원본(HWP)에서 읽어 둔 표: {문서: 표 목록}"""
    hwp = {}
    with open(root / P.HWP_REFERENCE, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            hwp[unicodedata.normalize("NFC", r["doc"])] = r["tables"]
    return hwp


def adopt_layout(t, page, sources, log) -> None:
    """뭉친 행을 나눌 수 없는 표에 원본의 칸 배치를 쓴다. 본문에서 같은 표를 찾았을 때만."""
    cells = adopt(t["html"], sources)
    if cells is None:
        return
    html, lines, nr, nc = lay_out(cells)
    text = swap_lines(page["text"], cells_of(t["html"]), lines)
    if text is None:
        log.append((t, 0, "본문에서 같은 표를 찾지 못해 두었음"))
        return
    if Counter(bare(html)) != Counter(bare(t["html"])):
        raise ValueError(f"{t['table_id']}: 글자가 달라짐")
    log.append((t, nr, f"원본의 칸 배치 {t['n_rows']}×{t['n_cols']}→{nr}×{nc}"))
    page["text"], t["html"], t["text"], t["n_rows"], t["n_cols"] = text, html, html_text(html), nr, nc


def fix_rows(t, page, layout, log) -> None:
    """표 하나의 뭉친 행을 나눈다. 나눌 행이 없으면 원본의 칸 배치를 써 본다. layout: one_doc 의 결과"""
    cols, known, sources = layout[:3]
    html, done = split_html(t["html"], cols, known)
    if not done:
        adopt_layout(t, page, sources, log)
        return
    text = split_lines(page["text"], done)
    if text is None:                        # 본문과 HTML 이 달라지지 않게 둘 다 고칠 수 있을 때만
        log.append((t, 0, "본문에서 같은 행을 찾지 못해 두었음"))
        return
    if keys(html) != keys(t["html"]) and sorted(keys(html)) != sorted(keys(t["html"])):
        raise ValueError(f"{t['table_id']}: 글자가 달라짐")
    page["text"], t["html"], t["text"] = text, html, html_text(html)
    t["n_rows"] += sum(d[1] - 1 for d in done)
    log.append((t, sum(d[1] for d in done), " / ".join(f"1행→{d[1]}행" for d in done)))


def char_reader(paths: dict):
    """(문서, 쪽 번호)의 글자를 읽는 함수를 돌려준다. 열어 둔 PDF 는 하나만"""
    opened = [None, None]

    def chars_of(doc, no):
        if opened[0] != doc:
            opened[:] = [doc, pymupdf.open(paths[doc])]
        return page_chars(opened[1][no - 1])

    return chars_of


def divide_tables(p, own, layout, names, chars, log) -> None:
    """쪽의 표마다 맞붙은 표를 나누고 안쪽 표를 떼어 낸다. own 을 그 자리에서 고친다.
    layout: 원본이 있는 문서의 one_doc 결과(없으면 None), names: 원본이 없는 문서의 표 머리글,
    chars: 이 쪽의 글자를 읽는 함수"""
    for t in list(own):
        cuts = seams(cells_of(t["html"]), layout[4]) if layout is not None else seams_by_name(cells_of(t["html"]), names)
        parts = cuts and part_table(t, p, cuts, chars())
        if parts:
            recount(p, own, [t], len(parts))
            spot = next(k for k, x in enumerate(own) if x is t)
            own[spot:spot + 1] = parts
            bring_up(p, own, spot, len(parts))
            log.append((parts[0], t["n_rows"], f"맞붙은 표를 {len(parts)}개로 나눔: " + " + ".join(f"{x['n_rows']}×{x['n_cols']}" for x in parts)))
        elif cuts:
            log.append((t, 0, "맞붙은 표로 보이나 자리를 찾지 못해 두었음"))
        parts = not cuts and layout is not None and take_out(t, p, layout[5], chars)
        if parts:
            spot = next(k for k, x in enumerate(own) if x is t)
            own[spot:spot + 1] = parts
            log.append((parts[0], parts[1]["n_rows"], "안쪽 표를 떼어 냄: " + " + ".join(f"{x['n_rows']}×{x['n_cols']}" for x in parts)))


def restore_scattered(p, own, layout, chars, log) -> None:
    """원본에서는 표인데 본문 줄과 표 조각으로 흩어진 곳을 표로 되돌린다."""
    for new, cells, part in lift(p, own, layout[3], chars):
        n = sum(b[3] is not None for b in part)
        note = f"흩어진 표 되돌림: 본문 {sum(b[3] is None for b in part)}줄" + (f"과 표 조각 {n}개" if n else "")
        log.append((new or {"table_id": "", "doc": p["doc"], "page": p["page"]}, new["n_rows"] if new else 0,
                    note if new else "쪽에서 한자리에 모여 있지 않아 두었음"))


def write_results(root: Path, pages: list, tables: list, log: list, numbers: dict, agreed: int) -> None:
    """고친 본문·표와 기록(hwp_cell_layout.csv)을 쓰고 요약을 찍는다. log: [(표, 고친 뒤 행 수, 내용)]"""
    for path, rows in ((root / P.PAGES_CLEAN, pages), (root / P.TABLES, tables)):
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    log.sort(key=lambda x: (numbers[unicodedata.normalize("NFC", x[0]["doc"])], x[0]["page"], x[0]["table_id"]))
    with open(root / P.HWP_CELL_LAYOUT, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["표", "문서", "쪽", "고친 뒤 행 수", "내용"]] + [[t["table_id"], unicodedata.normalize("NFC", t["doc"]), t["page"], n, w] for t, n, w in log])
    kinds = Counter("두었음" if n == 0 else w[:6] for _, n, w in log)
    print(f"뭉친 행을 나눈 표 {sum(v for k, v in kinds.items() if k.startswith('1행'))}개, 원본의 칸 배치를 쓴 표 {kinds['원본의 칸 ']}개,"
          f" 흩어진 표를 되돌린 곳 {kinds['흩어진 표 ']}개, 맞붙은 표를 나눈 곳 {kinds['맞붙은 표를']}개,"
          f" 안쪽 표를 떼어 낸 곳 {kinds['안쪽 표를 ']}개, 찾지 못해 둔 곳 {kinds['두었음']}개,"
          f" 본문과 표 파일의 줄바꿈·띄어쓰기를 맞춘 표 {agreed}개")


def main(root: Path, pdfs: Path) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    hwp = load_hwp(root)
    pages = [json.loads(l) for l in (root / P.PAGES_CLEAN).open(encoding="utf-8")]
    tables = [json.loads(l) for l in (root / P.TABLES).open(encoding="utf-8")]
    where = {(unicodedata.normalize("NFC", p["doc"]), p["page"]): p for p in pages}
    paths = {unicodedata.normalize("NFC", p.stem): p for p in pdfs.glob("*.pdf")}
    log, ready = [], {}                              # 기록: (표, 고친 뒤 행 수, 내용)
    for t in tables:
        doc = unicodedata.normalize("NFC", t["doc"])
        if doc not in hwp:
            continue
        if doc not in ready:
            ready[doc] = one_doc(hwp[doc])
        fix_rows(t, where[(doc, t["page"])], ready[doc], log)

    by_page, by_doc, out = {}, {}, []
    for t in tables:
        by_page.setdefault((unicodedata.normalize("NFC", t["doc"]), t["page"]), []).append(t)
        by_doc.setdefault(unicodedata.normalize("NFC", t["doc"]), []).append(t)
    names = {doc: openers(own) for doc, own in by_doc.items() if doc not in hwp}
    chars_of = char_reader(paths)
    numbers, agreed = read_numbers(root, (doc for doc, _ in where)), 0
    for p in pages:
        doc = unicodedata.normalize("NFC", p["doc"])
        own = by_page.get((doc, p["page"]), [])
        if doc in hwp and doc not in ready:
            ready[doc] = one_doc(hwp[doc])
        layout = ready[doc] if doc in hwp else None
        chars = partial(chars_of, doc, p["page"])
        divide_tables(p, own, layout, names.get(doc), chars, log)
        if layout is not None:
            restore_scattered(p, own, layout, chars, log)
        if any(not t["table_id"] for t in own):      # 표가 새로 생기거나 합쳐진 쪽은 번호를 다시 매긴다
            for k, t in enumerate(own, 1):
                t["table_id"] = f"{numbers[doc]}_p{p['page']:03d}_t{k:02d}"
        out += own
        agreed += agree(p, own, doc in hwp)
    write_results(root, pages, out, log, numbers, agreed)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else Path(sys.argv[1]) / P.PDF)
