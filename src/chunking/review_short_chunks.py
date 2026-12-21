"""본문이 짧은(200자 미만) 구조 기반 청크를 유형별로 나누어 목록으로 남긴다.

분류: 실제로 나뉘었는지(part·n_parts 가 있고 n_parts>1)와 청크 유형(본문·표·요구사항·혼합)을 곱한 것.
  나뉘지 않은 요구사항도 parent_id 를 가지므로 parent_id 유무로는 나뉨을 판단하지 않는다.
  '합칠 수 있음' = 같은 문서·같은 제목 경로의 옆 본문 청크(나뉘지 않음)와 합쳐도 1000자 이하. 의미·경계는 판단하지 않는다.
사용: python -I -X utf8 src/chunking/review_short_chunks.py <프로젝트 루트>
출력: data/processed/chunk_short_chunks.csv (문서·쪽·유형·제목 깊이·길이·분류, 본문·제목 글 인용 없음), data/processed/chunk_short_chunks.md
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

KIND = {"section": "본문", "table": "표", "requirement": "요구사항", "mixed": "본문·표 혼합"}
LIMIT = 1000
SMALL = 200


def body(c: dict) -> str:
    t = c["text"]
    return t[t.find("\n") + 1:] if t.startswith("[") else t


def main(root: Path) -> dict:
    chunks = [json.loads(x) for x in (root / "data" / "processed" / "structure_chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    rows, kinds = [], Counter()
    for i, c in enumerate(chunks):
        n = len(body(c).strip())
        if n >= SMALL:
            continue
        split = c["part"] is not None and c["n_parts"] is not None and c["n_parts"] > 1          # parent_id 만으로는 나뉜 것인지 알 수 없다(나뉘지 않은 요구사항도 parent_id 가 있음)
        near = [chunks[j] for j in (i - 1, i + 1) if 0 <= j < len(chunks) and chunks[j]["doc_id"] == c["doc_id"]]
        same = [o for o in near if o["heading_path"] == c["heading_path"] and o["chunk_type"] == "section" and not o["parent_id"]]
        can_merge = c["chunk_type"] == "section" and any(c["n_chars"] + len(body(o)) + 2 <= LIMIT for o in same)
        if split and c["part"] == c["n_parts"]:
            kind = f"나뉜 {KIND[c['chunk_type']]}의 마지막 조각"
        elif split:
            kind = f"나뉜 {KIND[c['chunk_type']]}의 앞·가운데 조각"
        elif c["chunk_type"] == "section" and can_merge:
            kind = "독립 본문(같은 제목의 옆 본문과 합칠 수 있음)"
        else:
            kind = f"독립 {KIND[c['chunk_type']]}"
        kinds[kind] += 1
        rows.append({"문서": c["doc_id"], "쪽": f'{c["page_start"]}-{c["page_end"]}', "유형": c["chunk_type"], "제목 깊이": len(c["heading_path"]),
                     "본문 길이": n, "분류": kind, "청크": c["chunk_id"]})
    with open(root / "data" / "processed" / "chunk_short_chunks.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["문서"])
        w.writeheader()
        w.writerows(rows)
    lines = ["# 짧은 청크(본문 200자 미만) 분류", "",
             f"구조 기반 청크 {len(chunks):,}개 중 본문이 200자 미만인 것은 {len(rows)}개입니다(`chunk_short_chunks.csv`). 합쳐 버리면 제목·표·요구사항 경계가 흐려지므로, 합쳐도 상한을 지키는 후보만 따로 셉니다.",
             "", "| 분류 | 수 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in kinds.most_common()]
    lines += ["", f"같은 문서·같은 제목 경로의 나뉘지 않은 옆 본문과 합쳐도 1000자 이하인 독립 본문은 {kinds['독립 본문(같은 제목의 옆 본문과 합칠 수 있음)']}개입니다. 나뉜 조각은 마지막 조각을 앞 조각과 길이를 맞춘 뒤에도 200자 미만인 경우이고, 독립 요구사항·표는 번호나 표 하나의 길이가 짧은 것이라 합치지 않습니다. 길이는 글자 수이고 토큰 수는 재지 않았습니다."]
    (root / "data" / "processed" / "chunk_short_chunks.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(dict(kinds))
    return dict(kinds)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
