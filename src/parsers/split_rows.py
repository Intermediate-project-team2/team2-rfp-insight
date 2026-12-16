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

사용: python -I -X utf8 src/parsers/split_rows.py <프로젝트 루트> [PDF 폴더]      (restore_spacing.py 다음에)
입력·갱신: parsed/pages_clean.jsonl, parsed/tables.jsonl / 기록: parsed/원본_칸배치.csv
"""
import csv
import html as H
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import page_chars, plain  # noqa: E402
from restore_spacing import html_text  # noqa: E402

CELL = re.compile(r"<td([^>]*)>(.*?)</td>", re.S)
NESTED = "[표 안의 표]"
LONE = re.compile(r"[:()\[\]{}~]+")          # 이 기호만 든 칸이 있는 원본 표는 쓰지 않는다 ('소속' | ':' 처럼 한 낱말을 잘게 나눈 서식, 분수의 괄호)
ARROWS = set("→➜➝➔➨⇒⇨▶▸►↓⇩▼↔")             # PDF 에서는 그림으로 그려져 글자로 남지 않기도 하는 화살표
FILL_MAX = 30      # 합쳐진 칸의 값을 빈 자리에 되풀이하는 최대 글자 수 (build_tables_html 과 같다)


def bare(t):
    return re.sub(r"\s+", "", H.unescape(re.sub(r"<[^>]+>", "", t.replace("<br>", "\n"))))


def keys(t):
    return re.sub(r"[^가-힣A-Za-z0-9]", "", bare(t))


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
                if k < len(texts) and keys(c) == texts[k]:
                    found[i] = k
                    k += 1
                elif k and keys(c) and keys(c) == texts[k - 1]:      # 가로로 합친 칸의 되풀이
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
    """칸들 → (HTML, 본문 줄들, 행 수, 열 수). 본문 줄을 만드는 방법은 build_tables_html.table_markdown 과 같다."""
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
                    grid[r + i][c + j] = s if (i, j) == (0, 0) or len(s.replace("<br>", "")) <= FILL_MAX else ""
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
            k += k < len(row) and mark(c) == row[k]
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
    """표의 글자들이 쪽에서 놓인 자리 [x0, y0, x1, y1]. 위아래로 이어진 한자리에 모여 있지 않으면 None."""
    want = Counter(keys("".join(x[4] for x in cells)))
    n = sum(want.values())
    chars = sorted((c for c in chars if re.fullmatch(r"[가-힣A-Za-z0-9]", c[4])), key=lambda c: c[1] + c[3])
    diff = Counter(c[4] for c in chars[:n])
    diff.subtract(want)
    off = sum(v != 0 for v in diff.values())
    for i in range(len(chars) - n + 1):
        if i:
            for c, d in ((chars[i - 1][4], -1), (chars[i + n - 1][4], 1)):
                off -= diff[c] != 0
                diff[c] += d
                off += diff[c] != 0
        if off == 0:
            own = chars[i:i + n]
            return [round(f(c[k] for c in own), 1) for f, k in ((min, 0), (min, 1), (max, 2), (max, 3))]
    return None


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
        after = [b[3] for b in blocks[at[1]:] if b[3]]
        spot = next((k for k, t in enumerate(tables) if any(t is x for x in old + after)), len(tables))
        new = {"table_id": "", "doc": page["doc"], "page": page["page"], "bbox": box, "n_rows": nr, "n_cols": nc, "html": html,
               "text": html_text(html), "method": "hwp_cells"}
        tables[:] = [t for t in tables[:spot] if not any(t is x for x in old)] + [new] + [t for t in tables[spot:] if not any(t is x for x in old)]
        done.append((new, cells, part))
        blocks = blocks_of(page["text"], tables)
    return done


def one_doc(hwp):
    """문서 하나의 원본 표들 → (열 둘 이상인 표들의 열별 글, 원본에 그대로 있는 행들, 글자 구성으로 찾는 표들, 짝이 있는 표들과 그 글자 수)"""
    known = set()
    for t in hwp:
        rows = {}
        for r, c, rs, cs, s in sorted(t["cells"]):
            rows.setdefault(r, []).append(keys(plain(unicodedata.normalize("NFC", s)).replace("<", "&lt;")))
        known |= {tuple(k for k in v if k) for v in rows.values()}
    cols = [table_columns(t) for t in hwp] + [table_columns(t, True) for t in hwp if any(r == 0 and cs > 1 for r, _, _, cs, _ in t["cells"])]
    order, sources = source_tables(hwp)
    pairs = [(c, Counter(keys("".join(x[4] for x in c)))) for c in order if len(rows_of(c)) >= 2 and max(map(len, rows_of(c))) >= 2]
    return [c for c in cols if len(c) >= 2], known, sources, [x for x in pairs if sum(x[1].values()) >= 6]


def main(root: Path, pdfs: Path) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    hwp = {}
    with open(root / "parsed/hwp_reference.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            hwp[unicodedata.normalize("NFC", r["doc"])] = r["tables"]
    pc, tc = root / "parsed/pages_clean.jsonl", root / "parsed/tables.jsonl"
    pages = [json.loads(l) for l in pc.open(encoding="utf-8")]
    tables = [json.loads(l) for l in tc.open(encoding="utf-8")]
    where = {(unicodedata.normalize("NFC", p["doc"]), p["page"]): p for p in pages}
    paths = {unicodedata.normalize("NFC", p.stem): p for p in pdfs.glob("*.pdf")}
    log, ready = [], {}                              # 기록: (표, 고친 뒤 행 수, 내용)
    for t in tables:
        doc = unicodedata.normalize("NFC", t["doc"])
        if doc not in hwp:
            continue
        if doc not in ready:
            ready[doc] = one_doc(hwp[doc])
        cols, known, sources, _ = ready[doc]
        html, done = split_html(t["html"], cols, known)
        page = where[(doc, t["page"])]
        if not done:
            cells = adopt(t["html"], sources)
            if cells is None:
                continue
            html, lines, nr, nc = lay_out(cells)
            text = swap_lines(page["text"], cells_of(t["html"]), lines)
            if text is None:
                log.append((t, 0, "본문에서 같은 표를 찾지 못해 두었음"))
                continue
            if Counter(bare(html)) != Counter(bare(t["html"])):
                raise ValueError(f"{t['table_id']}: 글자가 달라짐")
            log.append((t, nr, f"원본의 칸 배치 {t['n_rows']}×{t['n_cols']}→{nr}×{nc}"))
            page["text"], t["html"], t["text"], t["n_rows"], t["n_cols"] = text, html, html_text(html), nr, nc
            continue
        text = split_lines(page["text"], done)
        if text is None:                        # 본문과 HTML 이 달라지지 않게 둘 다 고칠 수 있을 때만
            log.append((t, 0, "본문에서 같은 행을 찾지 못해 두었음"))
            continue
        if keys(html) != keys(t["html"]) and sorted(keys(html)) != sorted(keys(t["html"])):
            raise ValueError(f"{t['table_id']}: 글자가 달라짐")
        page["text"], t["html"], t["text"] = text, html, html_text(html)
        t["n_rows"] += sum(d[1] - 1 for d in done)
        log.append((t, sum(d[1] for d in done), " / ".join(f"1행→{d[1]}행" for d in done)))

    by_page, out = {}, []
    for t in tables:
        by_page.setdefault((unicodedata.normalize("NFC", t["doc"]), t["page"]), []).append(t)
    opened = [None, None]                            # 열어 둔 PDF 는 하나만

    def chars_of(doc, no):
        if opened[0] != doc:
            opened[:] = [doc, pymupdf.open(paths[doc])]
        return page_chars(opened[1][no - 1])

    number = {}
    for p in pages:
        doc = unicodedata.normalize("NFC", p["doc"])
        own = by_page.get((doc, p["page"]), [])
        number.setdefault(doc, len(number) + 1)
        if doc in hwp:
            if doc not in ready:
                ready[doc] = one_doc(hwp[doc])
            for new, cells, part in lift(p, own, ready[doc][3], lambda: chars_of(doc, p["page"])):
                n = sum(b[3] is not None for b in part)
                note = f"흩어진 표 되돌림: 본문 {sum(b[3] is None for b in part)}줄" + (f"과 표 조각 {n}개" if n else "")
                log.append((new or {"table_id": "", "doc": p["doc"], "page": p["page"]}, new["n_rows"] if new else 0,
                            note if new else "쪽에서 한자리에 모여 있지 않아 두었음"))
            if any(not t["table_id"] for t in own):  # 표가 새로 생기거나 합쳐진 쪽은 번호를 다시 매긴다
                for k, t in enumerate(own, 1):
                    t["table_id"] = f"{number[doc]:03d}_p{p['page']:03d}_t{k:02d}"
        out += own
    for path, rows in ((pc, pages), (tc, out)):
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    log.sort(key=lambda x: (number[unicodedata.normalize("NFC", x[0]["doc"])], x[0]["page"], x[0]["table_id"]))
    with open(root / "parsed/원본_칸배치.csv", "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["표", "문서", "쪽", "고친 뒤 행 수", "내용"]] + [[t["table_id"], unicodedata.normalize("NFC", t["doc"]), t["page"], n, w] for t, n, w in log])
    kinds = Counter("두었음" if n == 0 else w[:6] for _, n, w in log)
    print(f"뭉친 행을 나눈 표 {sum(v for k, v in kinds.items() if k.startswith('1행'))}개, 원본의 칸 배치를 쓴 표 {kinds['원본의 칸 ']}개,"
          f" 흩어진 표를 되돌린 곳 {kinds['흩어진 표 ']}개, 찾지 못해 둔 곳 {kinds['두었음']}개")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else Path(sys.argv[1]) / "PDF")
