"""청킹 입력 점검: 파싱 최종본(rfp_parsed_final.jsonl)이 청킹에 넣을 수 있는 모양인지 확인한다.

읽기 순서·표 내용이 원본과 맞는지는 이 파일이 아니라 파싱 쪽 검수(검수용_md_pdf)의 범위다. 여기서는 형식과 숫자만 본다.
사용: python -I -X utf8 src/chunking/check_input.py <프로젝트 루트>
출력: data/processed/chunk_input_check.md (원문 인용 없음)
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

FIELDS = {"doc_id": str, "duplicate_of": (str, type(None)), "doc": str, "page": int, "text": str, "tables": list}
BROKEN = {"U+FFFD(깨진 글자)": "�", "U+F000대 사용자 영역 글자": None}
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
PUA = re.compile(r"[-]")


def main(root: Path) -> dict:
    path = root / C.INPUT
    r = Counter()
    rows, bad_json = [], 0
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                bad_json += 1
    r["줄 수"] = len(rows) + bad_json
    r["JSON이 아닌 줄"] = bad_json
    keys = Counter(tuple(sorted(x)) for x in rows)
    r["필드 구성 종류"] = len(keys)
    r["필드·자료형이 다른 줄"] = sum(any(k not in x or not isinstance(x[k], t) for k, t in FIELDS.items()) for x in rows)
    r["예상 밖 필드가 있는 줄"] = sum(bool(set(x) - set(FIELDS)) for x in rows)

    by_doc = defaultdict(list)
    for x in rows:
        by_doc[x["doc_id"]].append(x)
    r["문서 수(중복 포함)"] = len(by_doc)
    dup = {d for d, v in by_doc.items() if v[0].get("duplicate_of")}
    r["중복 문서(duplicate_of 있음)"] = len(dup)
    r["중복 문서가 가리키는 원본"] = ", ".join(f"{d}→{by_doc[d][0]['duplicate_of']}" for d in sorted(dup))
    r["duplicate_of 가 쪽마다 같은 문서"] = sum(len({y["duplicate_of"] for y in v}) == 1 for v in by_doc.values())
    use = {d: v for d, v in by_doc.items() if d not in dup}
    r["청킹 대상 문서"] = len(use)
    r["전체 쪽(중복 문서 포함)"] = len(rows)
    r["청킹 대상 쪽"] = sum(len(v) for v in use.values())
    r["쪽 번호가 1..N 으로 이어지지 않는 문서"] = sum([y["page"] for y in sorted(v, key=lambda y: y["page"])] != list(range(1, len(v) + 1)) for v in by_doc.values())
    r["(문서, 쪽) 중복"] = len(rows) - len({(x["doc_id"], x["page"]) for x in rows})

    # 빈 쪽·짧은 쪽·반복 쪽
    sq = lambda s: "".join(s.split())
    r["빈 쪽(공백 제외 0자)"] = sum(not sq(x["text"]) for x in rows)
    r["30자 미만 쪽"] = sum(0 < len(sq(x["text"])) < 30 for x in rows)
    same = 0
    for v in use.values():
        seen = Counter(sq(y["text"]) for y in v if len(sq(y["text"])) >= 100)
        same += sum(c - 1 for c in seen.values())
    r["같은 문서 안에서 글이 똑같은 쪽(100자 이상)"] = same
    r["제어문자가 있는 쪽"] = sum(bool(CONTROL.search(x["text"])) for x in rows)
    r["U+FFFD 가 있는 쪽"] = sum("�" in x["text"] for x in rows)
    r["사용자 영역 글자(U+E000~F8FF)가 있는 쪽"] = sum(bool(PUA.search(x["text"])) for x in rows)

    # 표
    ids = [t["table_id"] for x in rows for t in x["tables"]]
    r["표 수(tables 항목)"] = len(ids)
    r["table_id 중복"] = len(ids) - len(set(ids))
    r["table_id 형식이 R###_p###_t## 이 아닌 것"] = sum(not re.fullmatch(r"R\d{3}_p\d{3}_t\d{2}", i) for i in ids)
    md_tables = sum(len(C.table_ids(x, C.blocks_of(x["text"]))) for x in rows)
    r["글 속 마크다운 표 덩어리 중 표 ID가 붙은 것"] = md_tables
    r["표가 있는 쪽"] = sum(bool(x["tables"]) for x in rows)
    with open(root / C.META, encoding="utf-8-sig", newline="") as f:
        meta = {m["doc_id"] for m in csv.DictReader(f)}
    r["메타데이터(98건)와 대상 문서가 같음"] = set(use) == meta

    lines = ["# 청킹 입력 점검", "",
             f"대상 파일: `{C.INPUT}` — **쪽 1개 = 1줄**. 문서 수와 쪽 수는 아래처럼 다르다. 메타데이터의 '98건'은 **문서 수**이고 쪽 수가 아니다.", "",
             "| 항목 | 값 |", "|---|---|"]
    lines += [f"| {k} | {v:,} |" if isinstance(v, int) and not isinstance(v, bool) else f"| {k} | {v} |" for k, v in r.items()]
    lines += ["", "## 읽는 법", "",
              "- 중복 문서(R075·R098)는 글이 R006·R017과 똑같아 청킹에서 뺀다. 청킹 대상은 문서 98개, 쪽 수는 '청킹 대상 쪽'이다.",
              "- 이 점검은 형식과 숫자만 본다. **읽기 순서, 표 안 글자가 원본과 맞는지, 깨진 글자의 원인**은 보지 않는다. 그것은 파싱 쪽 검수(`파싱_최종본/검수용_md_pdf`, `검증보고서.md`)의 범위다.",
              "- 같은 글이 되풀이되는 쪽은 표지·빈 서식처럼 원래 같은 쪽일 수 있다. 개수만 세고 원인은 확인하지 않았다.",
              "- 사용자 영역 글자는 HWP·PDF에서 기호가 들어간 자리일 수 있다. 개수만 세고 하나씩 보지 않았다."]
    (root / "data" / "processed" / "chunk_input_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for k, v in r.items():
        print(k, v)
    return dict(r)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
