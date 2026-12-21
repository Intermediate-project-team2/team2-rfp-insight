"""노트북 보조: 크기·겹침 비교(500/100, 1000/200, 1500/300), 토큰 길이 목록, 사례 고르기.

노트북 03·04·05·06·07장의 그래프와 해석 글의 수치가 모두 이 파일의 함수에서 나온다(같은 함수를 노트북과 문서 만들기가 함께 쓴다).
원문은 돌려주지 않고 개수·길이·위치만 돌려준다.
"""
import csv
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_baseline as CB  # noqa: E402
import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402
import check_chunks as CK  # noqa: E402

SIZES = [(500, 100), (1000, 200), (1500, 300)]


def build_baseline(docs, size=1000, overlap=200):
    return [c for info, pages in docs for c in CB.chunk_doc(info, pages, size, overlap)]


def build_structure(docs, size=1000, req=1800):
    return [c for info, pages in docs for c in CS.chunk_doc(info, pages, size, req)]


def sweep(docs):
    """고정 길이 방식의 크기·겹침을 바꿔 가며 같은 검사를 돌린다. -> {(크기, 겹침): 검사 결과}"""
    out = {}
    for size, ov in SIZES:
        chunks = build_baseline(docs, size, ov)
        out[(size, ov)] = CK.check(docs, chunks, lambda c, s=size: s)
    return out


def token_counts(chunks):
    import tiktoken
    enc = tiktoken.encoding_for_model("text-embedding-3-small")
    return [len(enc.encode_ordinary(c["text"])) for c in chunks]


def body_len(c):
    return len(c["text"].split("\n", 1)[1]) if c["method"].startswith("structure") and "\n" in c["text"] else c["n_chars"]


def cut_rows(docs, chunks):
    """표 행이 어느 한 청크에도 통째로 들어 있지 않은 곳. -> [(문서, 쪽, 행 길이, 걸친 청크 수)]"""
    by = defaultdict(list)
    for c in chunks:
        by[c["doc_id"]].append(c)
    out = []
    for info, pages in docs:
        where = defaultdict(list)
        for n, c in enumerate(by[info["doc_id"]]):
            for _, p, s, e in c["spans"] + c.get("also_spans", []):
                where[p].append((n, s, e))
        for p, page in pages.items():
            for kind, lines in C.blocks_of(page["text"]):
                if kind != "table":
                    continue
                for a, b in lines:
                    if not any(x <= a and b <= y for _, x, y in where[p]):
                        out.append((info["doc_id"], p, b - a, len({n for n, x, y in where[p] if x < b and a < y}), a, b))
    return out


def touching(chunks, doc_id, page, a, b):
    """쪽 안 [a, b) 구간에 걸친 청크 번호(chunk_id) 목록."""
    return [c["chunk_id"] for c in chunks if c["doc_id"] == doc_id
            and any(p == page and x < b and a < y for _, p, x, y in c["spans"] + c.get("also_spans", []))]


def requirement_units(docs, chunks):
    """요구사항 덩어리마다 걸친 청크 수. -> [(문서, 쪽, 덩어리 길이, 걸친 청크 수, 번호 수)]"""
    by = defaultdict(list)
    for c in chunks:
        by[c["doc_id"]].append(c)
    out = []
    for info, pages in docs:
        where = defaultdict(list)
        for n, c in enumerate(by[info["doc_id"]]):
            for _, p, s, e in c["spans"] + c.get("also_spans", []):
                where[p].append((n, s, e))
        for u in CS.collect(pages, info["doc_id"]):
            if u["type"] != "requirement":
                continue
            ns = set.union(*({n for n, a, b in where[p] if a < e and s < b} for p, s, e, _ in u["rows"]))
            whole = set.intersection(*({n for n, a, b in where[p] if a <= s and e <= b} for p, s, e, _ in u["rows"]))
            out.append((info["doc_id"], u["rows"][0][0], sum(e - s for _, s, e, _ in u["rows"]), len(ns), bool(whole),
                        u["rows"][0][1], u["rows"][-1][2], u["rows"][-1][0]))
    return out


def greedy_sizes(weights, cap):
    out, cur = [], 0
    for w in weights:
        if cur and cur + w > cap:
            out.append(cur)
            cur = 0
        cur += w
    if cur:
        out.append(cur)
    return out


def balance_examples(chunks, limit=1000, k=3):
    """나뉜 표 묶음 중 앞에서부터 채우면 마지막 조각이 200자 미만이 되는 것을 찾아 고르게 나눈 결과와 비교한다."""
    groups = defaultdict(list)
    for c in chunks:
        if c.get("part") and c["chunk_type"] == "table" and c["parent_id"].split(":")[1].startswith("표"):
            groups[c["parent_id"]].append(c)
    out = []
    for pid, g in sorted(groups.items()):
        g.sort(key=lambda c: c["part"])
        count = Counter((p, s, e) for c in g for _, p, s, e in c["spans"])
        repeated = [(p, s, e) for (p, s, e), n in count.items() if n == len(g)]
        if len(g) < 2 or not repeated:
            continue
        uniq = [(p, s, e) for _, p, s, e in g[0]["spans"] if (p, s, e) not in repeated]
        rows = []
        for c in g:
            rows += [e - s + 1 for _, p, s, e in c["spans"] if (p, s, e) not in repeated]
        head_len = len(g[0]["text"].split("\n", 1)[0]) + 1
        cap = limit - head_len - sum(e - s + 1 for p, s, e in repeated)
        gs = greedy_sizes(rows, cap)
        real = [sum(e - s + 1 for _, p, s, e in c["spans"] if (p, s, e) not in repeated) for c in g]
        if len(gs) == len(real) and gs[-1] < 200 <= min(real[-1], 10 ** 9) and sum(gs) == sum(real):
            out.append({"묶음": pid, "조각 수": len(g), "앞에서 채울 때": gs, "고르게 나눈 뒤": real})
            if len(out) >= k:
                break
    return out


def header_repeat_example(chunks):
    """나뉜 표 묶음 중 조각마다 같은 첫 행(머리 행)이 되풀이되는 사례 하나."""
    groups = defaultdict(list)
    for c in chunks:
        if c.get("part") and c["chunk_type"] == "table" and c["n_parts"] in (2, 3):
            groups[c["parent_id"]].append(c)
    for pid, g in sorted(groups.items()):
        g.sort(key=lambda c: c["part"])
        firsts = {tuple(c["spans"][0][1:]) for c in g}
        if len(g) == g[0]["n_parts"] and len(firsts) == 1 and len({(p, s, e) for c in g for _, p, s, e in c["spans"]}) > 3:
            return {"묶음": pid, "조각": [{"chunk_id": c["chunk_id"], "n_chars": c["n_chars"], "쪽": c["pages"], "span 수": len(c["spans"]),
                                          "첫 span": c["spans"][0][1:]} for c in g]}
    return None


def boundary_cases(root):
    """chunk_boundary_review.csv 에서 쪽 경계 사례: 이은 곳(근거 종합도 이어짐)과, 머리 행이 되풀이되어 잇지 않은 곳."""
    rows = list(csv.DictReader(open(root / "data" / "processed" / "chunk_boundary_review.csv", encoding="utf-8-sig")))
    joined = [r for r in rows if r["자동 판정"] == "이었음" and r["근거 종합"] == "이어짐"]
    repeated = [r for r in rows if r["자동 판정"] != "이었음" and r["근거 종합"] == "이어짐" and r["머리 행 반복"] == "예"]
    return rows, joined, repeated
