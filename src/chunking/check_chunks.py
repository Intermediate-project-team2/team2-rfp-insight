"""청크 검사: 길이 상한, 누락, 원문에 없는 글, 중복, 쪽 번호, 문서 번호, 표·요구사항 잘림.

원문(파싱 최종본)을 다시 읽어, 청크에 적힌 위치(spans)와 대조한다. 검색 성능은 재지 않는다.
사용: python -I -X utf8 src/chunking/check_chunks.py <데이터 폴더> [MAX=1000] [MAX_REQ=1800] [--parse-version 이름] [--chunk-version 이름]
      파싱 버전, MAX, MAX_REQ 는 chunk_structure.py 에 준 값과 같아야 한다. 청크 폴더의 version.json 과 다르거나
      그 뒤에 파싱본이 바뀌었으면 무엇이 다른지 알리고 멈춘다. 다른 원문과 대조한 수치는 뜻이 없기 때문이다
출력: data/processed/chunk_check.json (원문 인용 없음. --chunk-version 을 주면 data/processed/chunks/<버전>/)
"""
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_baseline as CB  # noqa: E402
import chunk_common as C  # noqa: E402
from chunk_structure import codes_in  # noqa: E402
import chunk_structure as CS  # noqa: E402


def methods(mx: int = CS.MAX, mx_req: int = CS.MAX_REQ) -> dict:
    """방식 이름 -> (청크 파일, 청크 하나의 길이 상한). mx, mx_req = 구조 기반 청킹에 준 길이(기본은 청킹 스크립트의 상수).
    기준선 청크는 비교용이라 길이가 고정이다."""
    return {f"기준({CB.SIZE}/{CB.OVERLAP})": (C.P.BASELINE_CHUNKS, lambda c: CB.SIZE),
            "구조 기반": (C.P.STRUCTURE_CHUNKS, lambda c: mx_req if c["chunk_type"] == "requirement" else mx)}


squeeze = lambda s: "".join(s.split())


def tail_table(text: str) -> tuple:
    """쪽의 마지막 덩어리가 표면 그 (시작, 끝), 아니면 (0, 0)."""
    blocks = C.blocks_of(text)
    return (blocks[-1][1][0][0], blocks[-1][1][-1][1]) if blocks and blocks[-1][0] == "table" else (0, 0)


def check_records(r: Counter, info: dict, pages: dict, mine: list, limit) -> tuple[dict, dict]:
    """청크 하나하나: 길이 상한, 원문 대조, 쪽 번호, 순서. -> (쪽 -> 청크가 덮은 자리, 쪽 -> [(청크 순번, 시작, 끝)])"""
    covered = {p: bytearray(len(page["text"])) for p, page in pages.items()}
    where = defaultdict(list)
    texts = Counter()
    prev = None
    for n, c in enumerate(mine):
        head, body = c["text"].split("\n", 1) if c["method"].startswith("structure") else ("", c["text"])
        r["길이 상한 초과"] += len(c["text"]) > limit(c)
        r["번호·파일명 불일치"] += any(c[k] != v for k, v in info.items())
        r["원문과 다른 청크"] += squeeze(body) != squeeze("".join(pages[p]["text"][s:e] for _, p, s, e in c["spans"]))
        used = sorted({p for _, p, _, _ in c["spans"]})
        r["쪽 번호가 틀린 청크"] += c["pages"] != used or (c["page_start"], c["page_end"]) != (used[0], used[-1])
        texts[squeeze(c["text"])] += 1                # 구조 기반은 머리(제목 경로·번호)까지 같아야 같은 청크
        pos = [(p, s) for _, p, s, _ in c["spans"]]
        r["청크 안 원문 위치가 거꾸로인 청크"] += any(a >= b for a, b in zip(pos, pos[1:]))
        r["앞 청크보다 시작 위치가 앞서는 청크"] += prev is not None and pos[0] < prev
        prev = pos[0]
        for _, p, s, e in c["spans"] + c.get("also_spans", []):
            covered[p][s:e] = b"\1" * (e - s)
            where[p].append((n, s, e))
        r["청크 본문 글자"] += len(squeeze(body))
    r["문서 안 똑같은 청크"] += sum(v - 1 for v in texts.values())
    return covered, where


def starts_with_code(pages: dict, chunk: dict) -> bool:
    """청크의 어느 조각이 요구사항 번호 행으로 시작하는가."""
    return any(codes_in(pages[q]["text"][a:b].split("\n")[0]) for _, q, a, b in chunk["spans"])


def check_page_table(r: Counter, pages: dict, mine: list, where: dict, p: int, lines: list, first_block: bool) -> None:
    """쪽 안의 표 하나(쪽마다 따로 센다): 한 청크에 들었는가, 행이 잘렸는가, 조각에 머리 행·번호 행이 있는가."""
    text = pages[p]["text"]
    s, e = lines[0][0], lines[-1][1]
    near = defaultdict(list)                          # 이 표에 닿은 청크 순번 -> [표 안에서 덮은 (시작, 끝)]
    for n, a, b in where[p]:
        if a < e and s < b:
            near[n].append((max(a, s), min(b, e)))
    whole = any(sum(len(squeeze(text[a:b])) for a, b in v) >= len(squeeze(text[s:e]))
                and min(a for a, _ in v) == s and max(b for _, b in v) == e for v in near.values())
    r["표"] += 1
    r["한 청크에 든 표"] += whole
    short = e - s <= 800
    r["800자 이하 표"] += short
    by_code = not whole and len({code for a, b in lines for code in codes_in(text[a:b])}) > 1
    r["한 표에 요구사항이 여럿이라 번호별로 나눈 표"] += by_code and short
    r["800자 이하인데 잘린 표(번호별 분리 제외)"] += short and not whole and not by_code
    for a, b in lines:
        row_whole = any(x <= a and b <= y for _, x, y in where[p])
        r["표 행"] += 1
        r["중간에서 잘린 표 행"] += not row_whole
        r["700자 이하인데 잘린 표 행"] += not row_whole and b - a <= 700
    if not whole:
        first = lines[0]
        r["잘린 표 조각"] += len(near)
        for n, v in near.items():
            if any(a <= first[0] and first[1] <= b for a, b in v) or starts_with_code(pages, mine[n]):
                continue
            # 앞 쪽에서 이어진 표: 같은 청크에 앞 쪽 표의 첫 행(머리 행)이 들어 있으면 머리 행이 있는 것으로 센다
            if mine[n]["method"].startswith("structure") and p - 1 in pages and first_block and any(
                    q == p - 1 and a < tail_end and tail_start < b for _, q, a, b in mine[n]["spans"]
                    for tail_start, tail_end in [tail_table(pages[p - 1]["text"])]):
                continue
            r["머리 행·번호 행 없는 표 조각"] += 1
            r["그중 첫 행이 250자 이하"] += first[1] - first[0] <= 250
    for a, b in lines:
        for code in codes_in(text[a:b]):
            r["요구사항 번호 행"] += 1
            r["청크에 없는 요구사항 번호"] += not any(code in squeeze(mine[n]["text"]) for n in near)


def check_pages(r: Counter, pages: dict, mine: list, covered: dict, where: dict) -> None:
    """쪽마다: 청크에 빠진 글자, 표 ID, 쪽 안의 표."""
    table_seen = {t for c in mine for t in c["table_ids"]}
    for p, page in pages.items():
        text = page["text"]
        r["원문 글자"] += len(squeeze(text))
        r["누락 글자"] += sum(not ch.isspace() and not covered[p][i] for i, ch in enumerate(text))
        r["표 ID"] += len(page["tables"])
        r["청크에 없는 표 ID"] += sum(t["table_id"] not in table_seen for t in page["tables"])
        for i, (kind, lines) in enumerate(C.blocks_of(text)):
            if kind == "table":
                check_page_table(r, pages, mine, where, p, lines, first_block=i == 0)


def check_table_units(r: Counter, pages: dict, mine: list, where: dict, units: list) -> None:
    """표 단위(쪽을 이어 붙인 표 전체, 요구사항 표는 번호마다)로 본 잘림: 쪽마다 따로 세는 check_page_table 과 달리 이어 붙인 표를 한 덩어리로 본다.
    두 방식 모두 같은 단위(구조 기반 규칙이 정한 표 덩어리)로 센다."""
    for u in units:
        if u["type"] not in ("table", "requirement"):
            continue
        rows = u["rows"]
        pieces = set().union(*({n for n, a, b in where[p] if a < e0 and s0 < b} for p, s0, e0, _ in rows))            # 이 표에 닿은 청크
        together = set.intersection(*({n for n, a, b in where[p] if a <= s0 and e0 <= b} for p, s0, e0, _ in rows))   # 모든 행을 통째로 담은 청크
        r["표 단위(이은 표 전체)"] += 1
        r["표 단위 중 한 청크에 든 것"] += bool(together)
        if together:
            continue
        r["표 단위 중 여러 청크로 나뉜 것"] += 1
        r["그중 800자 이하"] += sum(e0 - s0 for _, s0, e0, _ in rows) <= 800
        p0, a0, b0, _ = rows[1 if u.get("lead") else 0]        # 안내 줄은 머리 행이 아니다
        for n in pieces:
            r["나뉜 표 단위의 조각"] += 1
            has = any(a <= a0 and b0 <= b for m, a, b in where[p0] if m == n) or starts_with_code(pages, mine[n])
            r["그중 표 머리 행·번호 행이 없는 조각"] += not has
            r["그중 머리 행이 250자 이하인데 없는 조각"] += not has and b0 - a0 <= 250


def check(docs, chunks, limit, rules: CS.Rules | None = None):
    """청크 파일 하나를 원문과 대조한 결과. limit = 청크 하나의 길이 상한을 돌려주는 함수.
    rules = 표 단위를 셀 때 쓰는 표 경계 판정. 청킹에 쓴 것과 같아야 같은 표 덩어리로 센다."""
    by_doc = defaultdict(list)
    for c in chunks:
        by_doc[c["doc_id"]].append(c)
    r = Counter()
    expected = {info["doc_id"]: info for info, _ in docs}
    r["빠진 문서"] = len(expected.keys() - by_doc.keys())
    r["넣으면 안 되는 문서"] = len(by_doc.keys() - expected.keys())
    r["청크 번호 중복"] = len(chunks) - len({c["chunk_id"] for c in chunks})
    for info, pages in docs:
        mine = by_doc[info["doc_id"]]
        covered, where = check_records(r, info, pages, mine, limit)
        check_pages(r, pages, mine, covered, where)
        check_table_units(r, pages, mine, where, CS.collect(pages, info["doc_id"], rules))
        for c in mine:                                # 요구사항 조각마다 번호가 있는가
            if c.get("chunk_type") == "requirement" and c["n_parts"]:
                r["나뉜 요구사항 조각"] += 1
                r["번호 없는 요구사항 조각"] += not any(code in squeeze(c["text"]) for code in c["req_codes"])

    size = sorted(c["n_chars"] for c in chunks)

    def q(f: float) -> int:
        return size[int((len(size) - 1) * f)]

    bodies = [len(c["text"].split("\n", 1)[1]) if c["method"].startswith("structure") else c["n_chars"] for c in chunks]
    out = {"청크": len(chunks), "문서": len(by_doc),
           "길이 평균": round(statistics.mean(size)), "길이 중앙값": q(.5), "길이 10%": q(.1), "길이 90%": q(.9),
           "길이 최소": size[0], "길이 최대": size[-1], "본문 50자 미만 청크": sum(n < 50 for n in bodies),
           "본문 200자 미만 청크": sum(n < 200 for n in bodies),
           **r}
    out["겹침·반복 비율(%)"] = round((r["청크 본문 글자"] / r["원문 글자"] - 1) * 100, 1)
    return out


def main(root: Path, parse_version: str | None = None, chunk_version: str | None = None, override_file: Path | None = None,
         mx: int = CS.MAX, mx_req: int = CS.MAX_REQ) -> dict:
    """parse_version = 청킹이 읽은 파싱본, chunk_version = 청크가 있는 버전 폴더, override_file = 판정 파일,
    mx, mx_req = 구조 기반 청크의 길이 상한. 모두 청킹에 준 것과 같아야 한다."""
    folder = C.out_dir(root, parse_version, chunk_version)
    rules = CS.load_rules(override_file, require_overrides=False)
    problems = C.record_problems(folder, root, parse_version, {"max": mx, "max_req": mx_req}, rules.file)
    if problems:
        sys.exit(f"청크를 만들 때와 다르다({folder / C.P.CHUNK_RECORD}). 검사하지 않았다:\n  " + "\n  ".join(problems))
    docs = C.load(root, parse_version)
    result = {}
    for name, (file, limit) in methods(mx, mx_req).items():
        with open(folder / file, encoding="utf-8") as f:
            chunks = [json.loads(line) for line in f]
            result[name] = check(docs, chunks, limit, rules)
    (folder / C.P.CHUNK_CHECK).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    keys = list(dict.fromkeys(k for v in result.values() for k in v))
    print("항목 |", " | ".join(result))
    for k in keys:
        print(k, *(f"{v.get(k, 0):,}" for v in result.values()), sep=" | ")
    return result


if __name__ == "__main__":
    a = C.arguments(__doc__, "mx", "mx_req")
    main(a.root, parse_version=a.parse_version, chunk_version=a.chunk_version, override_file=CS.configured_override_file(),
         **{k: v for k, v in (("mx", a.mx), ("mx_req", a.mx_req)) if v is not None})
