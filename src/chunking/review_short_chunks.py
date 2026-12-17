"""본문이 짧은(200자 미만) 구조 기반 청크를 유형별로 나누어 목록으로 남긴다.

분류(위에서부터 먼저 맞는 것):
  - 조각 묶음의 마지막 조각 : 긴 표·긴 글을 나눈 뒤의 꼬리(나누기 규칙이 길이를 맞추려 했으나 더 못 맞춘 것)
  - 조각 묶음의 다른 조각   : 긴 행을 행 안에서 자른 조각 등
  - 요구사항 청크           : 요구사항 표 한 건이 짧은 것
  - 표 청크(짧은 표)        : 표 한 개가 짧은 것
  - 글 청크(합칠 후보 있음) : 앞 또는 뒤 청크와 합쳐도 상한(1000자)을 넘지 않는 것 -> 병합 후보
  - 글 청크(단독 유지)      : 앞뒤 청크와 합치면 상한을 넘거나 제목·표·요구사항 경계라서 따로 둔 것
사용: python -I -X utf8 src/chunking/review_short_chunks.py <프로젝트 루트>
출력: chunks/청킹_짧은청크.csv (문서·쪽·유형·제목 깊이·길이·분류, 본문·제목 글 인용 없음), chunks/청킹_짧은청크.md
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

LIMIT = 1000
SMALL = 200


def body(c: dict) -> str:
    t = c["text"]
    return t[t.find("\n") + 1:] if t.startswith("[") else t


def main(root: Path) -> dict:
    chunks = [json.loads(x) for x in (root / "chunks" / "structure_chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    rows, kinds = [], Counter()
    for i, c in enumerate(chunks):
        n = len(body(c).strip())
        if n >= SMALL:
            continue
        near = [chunks[j] for j in (i - 1, i + 1) if 0 <= j < len(chunks) and chunks[j]["doc_id"] == c["doc_id"]]
        can_merge = any(c["n_chars"] + len(body(o)) + 2 <= LIMIT and o["chunk_type"] in ("section", "mixed") for o in near)
        if c["parent_id"] and c["part"] == c["n_parts"]:
            kind = "조각 묶음의 마지막 조각"
        elif c["parent_id"]:
            kind = "조각 묶음의 다른 조각"
        elif c["chunk_type"] == "requirement":
            kind = "요구사항 청크"
        elif c["chunk_type"] == "table":
            kind = "표 청크(짧은 표)"
        elif can_merge:
            kind = "글 청크(합칠 후보 있음)"
        else:
            kind = "글 청크(단독 유지)"
        kinds[kind] += 1
        rows.append({"문서": c["doc_id"], "쪽": f'{c["page_start"]}-{c["page_end"]}', "유형": c["chunk_type"], "제목 깊이": len(c["heading_path"]),
                     "본문 길이": n, "분류": kind, "청크": c["chunk_id"]})
    with open(root / "chunks" / "청킹_짧은청크.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["문서"])
        w.writeheader()
        w.writerows(rows)
    lines = ["# 짧은 청크(본문 200자 미만) 분류", "",
             f"구조 기반 청크 {len(chunks):,}개 중 본문이 200자 미만인 것은 {len(rows)}개입니다(`청킹_짧은청크.csv`). 합쳐 버리면 제목·표·요구사항 경계가 흐려지므로, 합쳐도 상한을 지키는 후보만 따로 셉니다.",
             "", "| 분류 | 수 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in kinds.most_common()]
    lines += ["", "'합칠 후보 있음'은 앞 또는 뒤의 글·혼합 청크와 합쳐도 1000자를 넘지 않는다는 뜻이며, 합쳐도 되는지(의미·제목 경계)는 판단하지 않았습니다. 길이는 글자 수이고 토큰 수는 재지 않았습니다."]
    (root / "chunks" / "청킹_짧은청크.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(dict(kinds))
    return dict(kinds)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
