"""청킹 공통 부분: 입력 읽기, 문서 선택, 표 ID 연결, 원문 위치(span) 다루기, 저장.

- 입력: 파싱_최종본/rfp_parsed_final.jsonl, 공유자료/최종/메타데이터_98건.csv
- duplicate_of 가 있는 문서(R075, R098)는 청크를 만들지 않고, 원본 문서의 청크에 중복 번호·파일명을 남긴다.
- 청크 글은 원문 조각(span)을 이어 붙여 만든다. span = (앞 구분자, 쪽, 시작, 끝)
  그래서 검사 스크립트가 청크 글이 원문 어디에서 왔는지 그대로 확인할 수 있다.
"""
import csv
import json
import os
import re
import statistics
from difflib import SequenceMatcher
from collections import Counter
from pathlib import Path

INPUT = "파싱_최종본/rfp_parsed_final.jsonl"
META = "공유자료/최종/메타데이터_98건.csv"
OUT = Path("data") / "processed"          # 청크와 검사 결과를 쓰는 곳(프로젝트 루트 기준)
SMALL = 200                               # 본문이 이보다 짧은 조각은 따로 두지 않는다(길이를 다시 맞추거나 이웃 조각에 붙인다)


def load(root: Path):
    """[(문서 정보, {쪽: 쪽 기록})] — 중복 문서는 뺀다."""
    with open(root / META, encoding="utf-8-sig", newline="") as f:
        meta = {r["doc_id"]: r for r in csv.DictReader(f)}
    docs, alias = {}, {}
    with open(root / INPUT, encoding="utf-8") as f:
        for r in map(json.loads, f):
            if r.get("duplicate_of"):
                alias.setdefault(r["duplicate_of"], {})[r["doc_id"]] = r["doc"]
            else:
                docs.setdefault(r["doc_id"], {})[r["page"]] = r
    out = []
    for doc_id, pages in sorted(docs.items()):
        m = meta[doc_id]                                   # 메타데이터에 없는 문서가 있으면 멈춘다
        dup = alias.get(doc_id, {})
        names = [x.strip() for x in m["duplicate_file_names"].split(";") if x.strip()]
        info = {"doc_id": doc_id, "doc": next(iter(pages.values()))["doc"], "file_name": m["file_name"],
                "org": m["agency"], "biz": m["project_name"],
                "duplicate_doc_ids": sorted(dup), "duplicate_file_names": names or [dup[k] for k in sorted(dup)]}
        out.append((info, dict(sorted(pages.items()))))
    return out


# ---------- 쪽 글의 덩어리와 표 ID ----------

def blocks_of(text: str):
    """쪽 글 -> [(종류, [(시작, 끝) 줄 …])]. 연속한 '|' 줄은 표 1개, 그 밖은 빈 줄로 나눈 문단."""
    out, cur, kind, pos = [], [], None, 0
    for line in text.split("\n"):
        k = None if not line.strip() else ("table" if line.startswith("|") else "text")
        if k != kind and cur:
            out.append((kind, cur))
            cur = []
        kind = k
        if k:
            cur.append((pos, pos + len(line)))
        pos += len(line) + 1
    if cur:
        out.append((kind, cur))
    return out


def squeeze(s: str) -> str:
    """공백을 모두 뺀 글 (줄바꿈·띄어쓰기 차이를 무시하고 비교할 때)."""
    return "".join(s.split())


def bare(s: str) -> Counter:
    return Counter(c for c in s if c.isalnum())


def ordered(s: str) -> str:
    return "".join(c for c in s if c.isalnum())


def table_links(page: dict, blocks: list) -> list[tuple[str, int, float, bool]]:
    """[(표 ID, 이은 덩어리 번호, 일치도, 동점 여부)]. HTML 표의 글자가 가장 많이 들어 있는 마크다운 표에 잇는다.
    일치도 = HTML 표 글자(글자·숫자) 중 그 마크다운 표에 있는 비율. 맞은 글자 수(정수)가 같으면 글자 순서가 더 비슷한 쪽(SequenceMatcher), 그래도 같으면 순서가 가까운 쪽을 고른다.
    동점 여부 = 맞은 글자 수가 같고 글자 순서의 비슷함도 0.01 이내로 같아 순서로만 정한 연결."""
    where = [i for i, (k, _) in enumerate(blocks) if k == "table"]
    if not where:
        return []
    texts = {i: " ".join(page["text"][s:e] for s, e in blocks[i][1]).replace("<br>", " ") for i in where}
    have = {i: bare(texts[i]) for i in where}
    out = []
    for n, t in enumerate(page["tables"]):
        html = re.sub(r"<[^>]+>", " ", t["html"])
        want = bare(html)
        total = sum(want.values()) or 1
        hit = {i: sum((have[i] & want).values()) for i in where}   # 같은 HTML 표에서는 분모가 같으므로 맞은 글자 수(정수)로 비교한다
        top = max(hit.values())
        close = [i for i in where if hit[i] == top]
        seq = {i: 0.0 for i in close}
        if len(close) > 1:
            w = ordered(html)
            seq = {i: SequenceMatcher(None, w, ordered(texts[i]), autojunk=False).ratio() for i in close}
        best = max(close, key=lambda i: (round(seq[i], 2), -abs(where.index(i) - n)))
        tie = len(close) > 1 and sum(seq[i] >= seq[best] - 0.01 for i in close) > 1
        out.append((t["table_id"], best, round(hit[best] / total, 3), tie))   # 반올림은 출력할 때만
    return out


def table_ids(page: dict, blocks: list) -> dict[int, list[str]]:
    """덩어리 번호 -> 표 ID 목록 (table_links 의 결과를 덩어리별로 모은 것)."""
    out: dict[int, list[str]] = {}
    for tid, best, _, _ in table_links(page, blocks):
        out.setdefault(best, []).append(tid)
    return out


# ---------- span ----------

def size(segs: list) -> int:
    return sum(len(sep) + e - s for sep, _, s, e in segs) - (len(segs[0][0]) if segs else 0)


def render(pages: dict, segs: list) -> str:
    return "".join((sep if i else "") + pages[p]["text"][s:e] for i, (sep, p, s, e) in enumerate(segs))


SEPARATORS = ["\n\n", "\n", "<br>", " ", ""]      # 재귀 분할 구분자(큰 단위부터)


def recursive_cut(text: str, s: int, e: int, limit: int) -> list[tuple[int, int]]:
    """[s, e) 를 재귀 분할기(RecursiveCharacterTextSplitter)로 limit 이하 조각의 원문 위치로 나눈다. 겹침 없음."""
    if e - s <= limit:
        return [(s, e)] if e > s else []
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    splitter = RecursiveCharacterTextSplitter(chunk_size=limit, chunk_overlap=0, separators=SEPARATORS,
                                              add_start_index=True)
    out = []
    for doc in splitter.create_documents([text[s:e]]):
        a, part = doc.metadata["start_index"], doc.page_content
        if a < 0 or text[s + a:s + a + len(part)] != part:
            raise ValueError("재귀 분할 조각의 원문 위치를 찾지 못함")
        out.append((s + a, s + a + len(part)))
    return out


def cut_span(text: str, s: int, e: int, limit: int, even: bool = False, small: int = SMALL,
             recursive: bool = False) -> list[tuple[int, int]]:
    """[s, e) 를 limit 이하 조각으로 나눈다. 줄바꿈 > <br> > 빈칸 > 글자 수 순으로 자를 곳을 고른다.
    even=True 이면 앞에서 채우는 방식의 마지막 조각이 small 보다 짧을 때, 같은 조각 수 안에서 한도를 낮춰 마지막 조각이 짧지 않도록 다시 자른다."""
    def cut_all(lim: int) -> list[tuple[int, int]]:
        if recursive:
            return recursive_cut(text, s, e, lim)
        out, a = [], s
        while e - a > lim:
            cut = -1
            for mark in ("\n", "<br>", " "):
                k = text.rfind(mark, a + lim // 2, a + lim)
                if k > a:
                    cut = k
                    break
            if cut < 0:
                cut = a + lim
            out.append((a, cut))
            a = cut
            while a < e and text[a].isspace():
                a += 1
        if e > a:
            out.append((a, e))
        return out

    out = cut_all(limit)
    if even and len(out) >= 2 and out[-1][1] - out[-1][0] < small:
        n = len(out)
        for lim in range(limit - 10, -(-(e - s) // n) - 1, -10):       # 같은 조각 수를 지키는 가장 큰 한도부터 낮춰 본다
            cand = cut_all(lim)
            if len(cand) == n and cand[-1][1] - cand[-1][0] >= small:
                return cand
    return out


def record(info: dict, pages: dict, segs: list, extra: dict) -> dict:
    used = sorted({p for _, p, _, _ in segs})
    return {**info, "page_start": used[0], "page_end": used[-1], "pages": used, **extra,
            "spans": [[sep, p, s, e] for sep, p, s, e in segs]}


REMOVED = Counter()          # 중복이라 합친 청크 수(처리 기록용)


def replace_file(path: Path, data: str, encoding: str = "utf-8", newline: str | None = None) -> None:
    """같은 폴더의 임시 파일에 다 쓴 뒤 한 번에 바꾼다. 중간에 멈추면 원래 파일이 그대로 남는다."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "w", encoding=encoding, newline=newline) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def dedup(chunks: list) -> list:
    """문서 안에서 본문과 맥락(제목 경로·요구사항 번호)이 똑같은 청크만(나뉜 표·요구사항의 조각은 제외) 하나로 합치고, 나온 쪽과 위치를 남긴다.
    본문이 같아도 제목 경로나 요구사항 번호가 다르면 합치지 않는다(맥락이 사라지지 않게). chunks = [(본문, 기록)]"""
    seen: dict[tuple, dict] = {}
    for body, c in chunks:
        key = (squeeze(body), tuple(c.get("heading_path", ())), tuple(c.get("req_codes", ())),
               c.get("parent_id"), c.get("part"), c.get("n_parts"))        # 나뉜 조각은 합치지 않아 조각 번호가 끊기지 않는다
        first = seen.get(key)
        if first is None:
            seen[key] = c
            continue
        REMOVED["중복 합침"] += 1
        first["also_pages"] = sorted({*first.get("also_pages", ()), *c["pages"]})
        first["also_spans"] = first.get("also_spans", []) + c["spans"]
        first["table_ids"] = sorted({*first["table_ids"], *c["table_ids"]})
    return list(seen.values())


def write(path: Path, chunks: list) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    # 줄바꿈을 CRLF 로 고정한다: 이미 넘긴 청크 파일(윈도우에서 만듦)과 리눅스에서 만든 파일이 바이트까지 같아야 색인이 같은 입력으로 본다
    replace_file(path, "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in chunks), newline="\r\n")
    n = [c["n_chars"] for c in chunks]
    return (f"{path.name}: 청크 {len(n):,}개 | 길이 평균 {statistics.mean(n):.0f}, 중앙값 {statistics.median(n):.0f}, "
            f"최소 {min(n)}, 최대 {max(n)}")
