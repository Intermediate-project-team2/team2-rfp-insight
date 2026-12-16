"""PDF 에서 만든 표의 행·열·합쳐진 칸이 HWP 원본 표와 같은지 대조한다.

사용: python -I -X utf8 src/review/compare_tables.py <프로젝트 루트> <표 jsonl> [결과 json]
      python -I -X utf8 src/review/compare_tables.py <프로젝트 루트> --default [결과 json]   (PyMuPDF 기본값 표)
- 기준: parsed/hwp_reference.jsonl (HWP 파일에 적힌 칸의 행·열·합침·글, 96개 문서)
- 한글·영문·숫자만 견주고 글이 있는 칸만 본다.

우리 -> HWP: 우리 표의 행마다, 칸들이 왼쪽부터 같은 순서로 한 HWP 행에 있는가
  row_ok     있음 (row_concat: 행의 글과 순서는 같고 칸을 나눈 자리만 다른 것도 포함)
  row_join   나란히 놓인 HWP 표 여러 개의 행을 한 행으로 이은 것
  row_bad    그런 HWP 행이 없음
HWP -> 우리: 두 칸 이상인 HWP 행이 우리 표에 있는가 (hrow_ok, hrow_bad)
열(col_ok, col_bad): 칸과 그 열의 맨 윗칸이 HWP 에서도 같은 열인가
합침(v_*, h_*): HWP 에서 세로·가로로 합쳐진 칸이 우리 표에서도 합쳐져 있는가. 우리 표는 쪽마다 따로 있으므로, 합쳐진 칸 안쪽의
  경계를 그 쪽의 다른 행이 쓰는 것만 센다(쓰지 않으면 그 쪽에서는 합칠 것이 없다)
"""
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import plain  # noqa: E402
from compare_text import CIRCLED, load_hwp, nfc  # noqa: E402

# 줄 앞의 번호. HWP 의 자동 번호는 글로 저장되지 않아 우리 쪽에만 있을 수 있다
NUMBER = re.compile(r"(?m)^\s*(?:\(?\d{1,2}[.)]|[가나다라마바사아자차카타파하][.)]|[①-⑳⑴-⒇]|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ][.)]?|[A-Za-z][.)]|[oOㅇ○]\s)\s*")


def key(text):
    """견줄 글자만 남긴 글. 동그라미는 모양이 여러 가지라 하나로 모은다"""
    text = nfc(text).translate(CIRCLED).replace("[표 안의 표]", "").replace("■", "")
    return re.sub(r"[○◯Ｏ]", "O", re.sub(r"[^가-힣A-Za-z0-9○◯●√✓Ｏ]", "", text))


class Grid(HTMLParser):
    """HTML 표 -> 행마다 [행 합침, 열 합침, 글]"""
    def __init__(self):
        super().__init__()
        self.rows, self.open = [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self.rows[-1].append([int(a.get("rowspan", 1)), int(a.get("colspan", 1)), ""])
            self.open = True
        elif tag == "br" and self.open:
            self.rows[-1][-1][2] += "\n"

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.open = False

    def handle_data(self, data):
        if self.open:
            self.rows[-1][-1][2] += data


def cells_of(html):
    """HTML 표 -> [(행, 열, 행 합침, 열 합침, 글)]"""
    g = Grid()
    g.feed(html)
    busy, out = set(), []
    for r, row in enumerate(g.rows):
        c = 0
        for rs, cs, text in row:
            while (r, c) in busy:
                c += 1
            busy |= {(r + i, c + j) for i in range(rs) for j in range(cs)}
            out.append((r, c, rs, cs, text))
            c += cs
    return out


class Index:
    """한쪽(HWP 또는 우리)의 모든 칸을 글로 찾는 색인"""
    def __init__(self, tables):              # tables: [칸 목록]
        self.cell = []                       # 칸 번호 -> (표, 행, 열, 행 합침, 열 합침, 글)
        self.bare = []                       # 칸 번호 -> 줄 앞 번호를 뺀 글
        self.rows = []                       # 표 -> {행: [(열, 칸 번호)]}
        self.same = defaultdict(list)        # 글 -> 칸 번호
        self.gram = defaultdict(set)         # 5글자 조각 -> 칸 번호
        self.memo = {}
        for t, cells in enumerate(tables):
            rows = defaultdict(list)
            for r, c, rs, cs, text in cells:
                x = key(text)
                if not x:
                    continue
                n, y = len(self.cell), key(NUMBER.sub("", text)) or x
                self.cell.append((t, r, c, rs, cs, x))
                self.bare.append(y)
                for s in {x, y}:
                    self.same[s].append(n)
                    for i in range(max(1, len(s) - 4)):
                        self.gram[s[i:i + 5]].add(n)
                for k in range(r, r + rs):
                    rows[k].append((c, n))
            for v in rows.values():
                v.sort()
            self.rows.append(rows)

    def find(self, x):
        """글이 x 인 칸, 또는 x 를 품은 칸(쪽이 넘어가 나뉜 칸)"""
        if x not in self.memo:
            hit = set(self.same.get(x, ()))
            if len(x) >= 5:
                grams = [x[i:i + 5] for i in range(len(x) - 4)]
                sample = grams[::max(1, len(grams) // 24)]
                vote = Counter(n for g in sample for n in self.gram.get(g, ()))
                hit |= {n for n, v in vote.items() if v >= max(1, 0.7 * len(sample)) and len(x) <= 1.3 * len(self.cell[n][5]) + 4}
            self.memo[x] = hit
        return self.memo[x]

    def edge(self, x):
        """쪽이 넘어가며 잘린 짧은 칸: x 로 시작하거나 끝나는 칸"""
        return {n for n, c in enumerate(self.cell) if c[5].startswith(x) or c[5].endswith(x) or self.bare[n].startswith(x)}

    def match(self, texts, bare, edge=False):
        """칸 글들이 왼쪽부터 순서대로 든 행: (표, 행, 칸 번호들, 건너뛴 칸 수) 또는 None. 같이 주는 것은 못 찾은 칸의 자리"""
        found = [self.find(x) | (self.find(y) if y != x else set()) for x, y in zip(texts, bare)]
        if edge:
            found = [f or self.edge(x) for f, x in zip(found, texts)]
        if not all(found):
            return None, [i for i, f in enumerate(found) if not f]
        where = []                           # 칸마다 {(표, 행): [(열, 칸 번호)]}
        for f in found:
            at = defaultdict(list)
            for n in f:
                t, r, c, rs, _, _ = self.cell[n]
                for k in range(r, r + rs):
                    at[(t, k)].append((c, n))
            where.append(at)
        best = None
        for place in where[min(range(len(found)), key=lambda i: len(found[i]))]:
            last, ids = -1, []
            for at in where:
                after = [x for x in sorted(at.get(place, ())) if x[0] > last]
                if not after:
                    break
                last = after[0][0]
                ids.append(after[0][1])
            else:
                skip = sum(n not in ids for _, n in self.rows[place[0]][place[1]])
                if best is None or skip < best[3]:
                    best = (*place, ids, skip)
                if not skip:
                    break
        return best, []


def match_doc(job):
    """문서 하나: (이름, 항목별 수, 어긋난 행들, 우리 표에 없는 HWP 행들, 표마다 [쪽, 행 수, 맞은 행 수, HWP 표 번호들])"""
    doc, hwp, ours = job
    H = Index([[(*c[:4], plain(nfc(c[4]))) for c in t["cells"]] for t in hwp["tables"]])
    O = Index([cells for _, _, cells in ours])
    count, odd, per_table = Counter(), [], {}
    lines = {"".join(text(n) for _, n in row) for rows in H.rows for row in rows.values()
             for text in (lambda n: H.cell[n][5], lambda n: H.bare[n])}
    for t, (page, table_id, _) in enumerate(ours):
        rows, matched, good = O.rows[t], {}, 0
        for r in sorted(rows):
            ids = [n for _, n in rows[r]]
            texts, bare = [O.cell[n][5] for n in ids], [O.bare[n] for n in ids]
            count["row"] += 1
            hit, missing = H.match(texts, bare)
            if not hit and r in (min(rows), max(rows)):
                hit, _ = H.match(texts, bare, edge=True)
            if hit:
                count["row_ok"] += 1
                good += 1
                matched[r] = (hit, ids)
            elif "".join(texts) in lines or "".join(bare) in lines:
                count["row_ok"] += 1
                count["row_concat"] += 1
                good += 1
            else:
                i = parts = 0                # 나란히 놓인 HWP 표들: 앞에서부터 가장 길게 맞는 묶음으로 나눈다
                while i < len(texts):
                    j = next((j for j in range(len(texts), i, -1) if H.match(texts[i:j], bare[i:j])[0]), i)
                    if j == i:
                        break
                    i, parts = j, parts + 1
                kind = "row_join" if i >= len(texts) and parts <= max(1, len(texts) // 2) else "row_bad"
                count[kind] += 1
                odd.append({"page": page, "table": table_id, "row": r, "kind": kind, "cells": [x[:60] for x in texts],
                            "not_found": [texts[i][:40] for i in missing]})
        per_table[table_id] = [page, len(rows), good, sorted({hwp["tables"][hit[0]]["id"] for hit, _ in matched.values()})]
        top = {}                             # 열 -> 맨 윗칸
        for r in sorted(rows):
            for c, n in rows[r]:
                for k in range(c, c + O.cell[n][4]):
                    top.setdefault(k, n)
        edges = defaultdict(lambda: (set(), set()))      # HWP 표 -> 이 쪽에서 칸이 시작하는 (행, 열)
        for hit, _ in matched.values():
            for h in hit[2]:
                edges[hit[0]][0].add(H.cell[h][1])
                edges[hit[0]][1].add(H.cell[h][2])
        for r, (hit, ids) in matched.items():
            for n, h in zip(ids, hit[2]):
                _, r0, c, rs, cs, x = O.cell[n]
                if r0 != r:
                    continue
                _, hr, hc, hrs, hcs, _ = H.cell[h]
                if any(hr < k < hr + hrs for k in edges[hit[0]][0]):
                    count["v"] += 1
                    count["v_ok" if rs > 1 else "v_bad"] += 1
                if any(hc < k < hc + hcs for k in edges[hit[0]][1]):
                    count["h"] += 1
                    count["h_ok" if cs > 1 else "h_bad"] += 1
                if top[c] == n:
                    continue
                heads = [q for q in H.find(O.cell[top[c]][5]) if H.cell[q][0] == hit[0]]
                if heads:
                    count["col"] += 1
                    ok = any(H.cell[q][2] < hc + hcs and hc < H.cell[q][2] + H.cell[q][4] for q in heads)
                    count["col_ok" if ok else "col_bad"] += 1
                    if not ok:
                        odd.append({"page": page, "table": table_id, "row": r, "kind": "col_bad", "cells": [O.cell[top[c]][5][:40], x[:40]]})
    lost = []
    for t, table in enumerate(hwp["tables"]):
        n_rows = max((c[0] + c[2] for c in table["cells"]), default=0)
        n_cols = max((c[1] + c[3] for c in table["cells"]), default=0)
        if n_rows < 2 or n_cols < 2:
            continue
        for r, row in sorted(H.rows[t].items()):
            if len(row) < 2:
                continue
            count["hrow"] += 1
            cut = lambda x: x[:40]           # 긴 칸은 쪽이 넘어가 나뉠 수 있어 앞 40자로 찾는다
            texts, bare = [cut(H.cell[n][5]) for _, n in row], [cut(H.bare[n]) for _, n in row]
            hit, missing = O.match(texts, bare)
            if not hit:                      # 합쳐진 분류 이름이 앞 쪽에만 적힌 행: 그 칸을 빼고 다시 찾는다
                rest = [i for i, (_, n) in enumerate(row) if H.cell[n][3] == 1 or H.cell[n][1] > r]
                hit = len(rest) < len(row) and (not rest or O.match([texts[i] for i in rest], [bare[i] for i in rest])[0])
            count["hrow_ok" if hit else "hrow_bad"] += 1
            if not hit:
                lost.append({"hwp_table": table["id"], "row": r, "cells": [x[:60] for x in texts], "not_found": [texts[i] for i in missing],
                             "size": [n_rows, n_cols]})
    return doc, dict(count), odd, lost, per_table


def load_tables(path):
    """표 jsonl -> {문서: [(쪽, 표 번호, 칸 목록)]}"""
    out = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for t in map(json.loads, f):
            out[nfc(t["doc"])].append((t["page"], t["table_id"], cells_of(t["html"])))
    return out


def default_doc(path):
    """PyMuPDF find_tables 를 기본값 그대로 쓴 표 (보정 없음). 합쳐진 칸은 빈 자리(None)로 나오므로 합침 크기는 1로 둔다"""
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    out = []
    with pymupdf.open(stream=Path(path).read_bytes(), filetype="pdf") as doc:
        for no, page in enumerate(doc, 1):
            for k, t in enumerate(page.find_tables().tables, 1):
                cells = [(r, c, 1, 1, v) for r, row in enumerate(t.extract()) for c, v in enumerate(row) if v]
                out.append((no, f"p{no:04d}_t{k:02d}", cells))
    return nfc(Path(path).stem), out


def default_tables(root, docs, workers=6):
    paths = [p for p in sorted((Path(root) / "PDF").glob("*.pdf")) if nfc(p.stem) in docs]
    with ProcessPoolExecutor(workers) as ex:
        return dict(ex.map(default_doc, paths))


def compare(hwp, ours, workers=6):
    """문서별 결과 {문서: {count, odd, lost, tables}}"""
    jobs = [(d, hwp[d], ours.get(d, [])) for d in sorted(hwp)]
    with ProcessPoolExecutor(workers) as ex:
        return {d: {"count": c, "odd": o, "lost": m, "tables": t} for d, c, o, m, t in ex.map(match_doc, jobs)}


def summary(result):
    t = Counter()
    for r in result.values():
        t.update(r["count"])
    return {"표": sum(len(r["tables"]) for r in result.values()),
            "우리 행": t["row"], "HWP 행과 같음": t["row_ok"], "나란한 표를 이음": t["row_join"], "HWP 행과 다름": t["row_bad"],
            "열 판단": t["col"], "열 같음": t["col_ok"],
            "HWP 행": t["hrow"], "우리 표에 있음": t["hrow_ok"], "우리 표에 없음": t["hrow_bad"],
            "세로로 합친 칸": t["v"], "세로 합침 유지": t["v_ok"], "세로 합침 없음": t["v_bad"],
            "가로로 합친 칸": t["h"], "가로 합침 유지": t["h_ok"], "가로 합침 없음": t["h_bad"]}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ref = load_hwp(sys.argv[1])
    tables = default_tables(sys.argv[1], set(ref)) if sys.argv[2] == "--default" else load_tables(sys.argv[2])
    res = compare(ref, tables)
    for name, v in summary(res).items():
        print(f"{name}: {v:,}")
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
