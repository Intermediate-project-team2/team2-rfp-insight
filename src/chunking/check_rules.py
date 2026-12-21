"""청킹 규칙 확인: 설명한 규칙이 코드와 결과에서 실제로 보이는지 센다.

check_chunks.py 가 '틀린 것이 있는가'를 본다면, 여기서는 '규칙이 실제로 작동했는가'를 본다.
- 어느 파일이 어느 방식의 결과인가 (method 값과 줄 수)
- 쪽을 넘는 표: 요구사항 표는 이어 붙이고, 일반 표는 칸 수가 같고 새 표의 시작 신호가 없을 때만 이어 붙인다 (코드 chunk_structure.collect·new_table_start 의 동작) -> 몇 건인지
- 긴 표의 행 단위 나눔과 머리 행 반복, 너무 긴 행을 행 안에서 자른 수
- 중복 문서 처리 (R006·R017에 기록, R075·R098 청크 없음)
사용: python -I -X utf8 src/chunking/check_rules.py <프로젝트 루트>
출력: data/processed/chunk_rule_check.json (원문 인용 없음)
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402

FILES = {"기준(1000/200)": ("baseline_1000_200.jsonl", "baseline_1000_200_v2"), "구조 기반": ("structure_chunks.jsonl", "structure_v2")}


def main(root: Path) -> dict:
    out = {}
    docs = C.load(root)
    chunks = {}
    for name, (file, method) in FILES.items():
        rows = C.read_jsonl(root / "data" / "processed" / file)
        chunks[name] = rows
        out[name] = {"파일": file, "줄 수": len(rows), "method 값": dict(Counter(c["method"] for c in rows)),
                     "method 가 기대와 같은 줄": sum(c["method"] == method for c in rows)}

    s = chunks["구조 기반"]
    by_doc = defaultdict(list)
    for c in s:
        by_doc[c["doc_id"]].append(c)

    # 쪽을 넘는 표
    r = Counter()
    for info, pages in docs:
        units = CS.collect(pages, info["doc_id"])
        for u in units:
            if u["type"] == "requirement" and len({p for p, *_ in u["rows"]}) > 1:
                r["쪽을 넘어 이어 붙인 요구사항 표(덩어리)"] += 1
        ends_table = {}                     # 쪽 -> (마지막 덩어리가 표면 그 줄 범위)
        starts_table = {}
        for p, page in pages.items():
            blocks = C.blocks_of(page["text"])
            if blocks and blocks[-1][0] == "table":
                ends_table[p] = (blocks[-1][1][0][0], blocks[-1][1][-1][1])
            if blocks and blocks[0][0] == "table":
                starts_table[p] = (blocks[0][1][0][0], blocks[0][1][-1][1])
        for p in starts_table:
            if p - 1 not in ends_table:
                continue
            r["앞 쪽이 표로 끝나고 이 쪽이 표로 시작하는 곳"] += 1
            (a, b), (c, d) = ends_table[p - 1], starts_table[p]
            same = any(any(q == p - 1 and s0 < b and a < e0 for _, q, s0, e0 in k["spans"]) and
                       any(q == p and s0 < d and c < e0 for _, q, s0, e0 in k["spans"]) for k in by_doc[info["doc_id"]])
            r["그중 한 청크에 함께 든 곳"] += same
            has_code = any(CS.codes_in(pages[p]["text"][x:y]) for x, y in [starts_table[p]])
            r["그중 이 쪽 표에 요구사항 번호가 있어 새 요구사항으로 시작"] += has_code
            if not same and not has_code:
                r["그중 한 청크로 이어지지 않았고 번호도 없는 곳"] += 1
                last_row = pages[p - 1]["text"][a:b].split("\n")[-1]
                first_row = pages[p]["text"][c:d].split("\n")[0]
                if last_row.count("|") == first_row.count("|"):
                    r["그중 칸 수가 앞 쪽 표의 마지막 행과 같음(이어진 표일 가능성, 사람이 판단해야 함)"] += 1
    r["그중 한 청크로 이어지지 않은 곳"] = r["앞 쪽이 표로 끝나고 이 쪽이 표로 시작하는 곳"] - r["그중 한 청크에 함께 든 곳"]
    out["쪽을 넘는 표"] = dict(r)

    # 표 ID 연결 일치도: HTML 표의 글자 중 이은 마크다운 표에 있는 비율
    links = [x for _, pages in docs for page in pages.values() for x in C.table_links(page, C.blocks_of(page["text"]))]
    sc = sorted(x[2] for x in links)
    weak = Counter()                         # 일치도가 0.9 미만이거나 동점인 연결이 '쪽의 표 순서대로 짝지은 것'과 같은지
    for _, pages in docs:
        for page in pages.values():
            blocks = C.blocks_of(page["text"])
            order = [i for i, (k, _) in enumerate(blocks) if k == "table"]
            lk = C.table_links(page, blocks)
            if lk:
                best_all = [x[1] for x in lk]
                weak["표가 있는 쪽"] += 1
                weak["쪽 안에서 서로 다른 HTML 표가 같은 마크다운 표를 고른 쪽"] += len(set(best_all)) < len(best_all)
                weak["이어지지 않은 마크다운 표(개)"] += len(set(order) - set(best_all))
                weak["HTML 표 수와 마크다운 표 수가 다른 쪽"] += len(order) != len(page["tables"])
            for n, (_, best, score, tie) in enumerate(lk):
                if score < 0.9 or tie:
                    weak["낮은 일치도·동점 연결"] += 1
                    weak["그중 쪽의 HTML 표 수와 마크다운 표 수가 같음"] += len(order) == len(page["tables"])
                    weak["그중 n번째 HTML 표를 n번째 마크다운 표에 이은 것과 같음"] += n < len(order) and order[n] == best
    out["표 ID 연결 일치도"] = {"표 ID": len(links), "최저": sc[0], "0.9 미만": sum(v < 0.9 for v in sc), "0.8 미만": sum(v < 0.8 for v in sc),
                          "1·2위 동점": sum(x[3] for x in links), "일치도 1.0": sum(v == 1.0 for v in sc), **weak}

    # 긴 표·긴 행
    t = Counter()
    for c in s:
        if c["chunk_type"] in ("table", "requirement") and c["part"]:
            t[f"{c['chunk_type']} 조각 청크"] += 1
            if c["part"] > 1:
                t[f"{c['chunk_type']} 둘째 이후 조각"] += 1
    t["나뉜 묶음(parent_id)"] = len({c["parent_id"] for c in s if c["parent_id"] and c["part"]})
    t["조각이 있는 section·mixed 청크(parent_id 없음)"] = sum(1 for c in s if c["part"] and not c["parent_id"])
    out["표·요구사항 나눔"] = dict(t)

    # 중복 문서
    d = Counter()
    for name in FILES:
        for c in chunks[name]:
            d[f"{name}: R075·R098 청크"] += c["doc_id"] in ("R075", "R098")
            if c["doc_id"] in ("R006", "R017"):
                d[f"{name}: R006·R017 청크"] += 1
                d[f"{name}: 중복 문서 번호가 적힌 청크"] += bool(c["duplicate_doc_ids"]) and bool(c["duplicate_file_names"])
    out["중복 문서"] = dict(d)

    # 청크 유형과 머리말
    out["구조 기반 유형"] = dict(Counter(c["chunk_type"] for c in s))
    out["제목 경로 깊이"] = dict(Counter(len(c["heading_path"]) for c in s))
    out["머리말이 있는 청크"] = sum(c["text"].startswith(f"[{c['doc_id']} | ") for c in s)
    out["여러 쪽에 걸친 요구사항 청크"] = sum(1 for c in s if c["chunk_type"] == "requirement" and c["page_end"] > c["page_start"])

    (root / "data" / "processed" / "chunk_rule_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in out.items():
        print(k, v)
    return out


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
