"""04 문서의 함수 실행 예시. 가짜 입력으로 순수 함수를 실행하고, 실제 데이터는 개수만 출력한다(읽기 전용, API 호출 없음).

사용(저장소 루트에서): python -I -X utf8 scripts/handoff_examples.py <데이터 폴더>
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src" / "chunking"))
sys.path.insert(0, str(REPO / "src" / "parsers"))
import chunk_baseline as B  # noqa: E402
import chunk_common as C  # noqa: E402
import chunk_structure as S  # noqa: E402
import embedding_input as E  # noqa: E402

root = Path(sys.argv[1])
show = lambda label, v: print(f"{label}\n  -> {v!r}")

print("## chunk_common (가짜 입력)")
page = {"doc_id": "R999", "page": 1, "text": "Ⅲ. 제안요청\n\n본문 문단 가\n본문 문단 나\n\n| 구분 | 내용 |\n| 가 | 나 |",
        "tables": [{"table_id": "R999_p001_t01", "bbox": [0, 0, 1, 1], "n_rows": 2, "n_cols": 2,
                    "html": "<table><tr><td>구분</td><td>내용</td></tr><tr><td>가</td><td>나</td></tr></table>"}]}
blocks = C.blocks_of(page["text"])
show("blocks_of(page['text'])", blocks)
show("table_links(page, blocks)", C.table_links(page, blocks))
show("table_ids(page, blocks)", C.table_ids(page, blocks))
show("cut_span('가나다라 마바사 아자차카 타파하', 0, 15, 8)", C.cut_span("가나다라 마바사 아자차카 타파하", 0, 15, 8))
segs = [("", 1, 0, 6), ("\n\n", 1, 8, 14)]
show("size(segs) / render(pages, segs)", (C.size(segs), C.render({1: {"text": "0123456789abcdef"}}, segs)))
show("dedup([('가 나', {...}), ('가나', {...})])  # 공백 뺀 본문과 맥락이 같으면 합침",
     [(c["pages"], c.get("also_pages")) for c in C.dedup([
         ("가 나", {"pages": [1], "spans": [["", 1, 0, 3]], "table_ids": [], "heading_path": [], "req_codes": []}),
         ("가나", {"pages": [2], "spans": [["", 2, 0, 2]], "table_ids": [], "heading_path": [], "req_codes": []})])])

print("## chunk_structure (가짜 입력)")
show("codes_in('| 요구사항 고유번호 | SFR-001 |')", S.codes_in("| 요구사항 고유번호 | SFR-001 |"))
show("codes_in('| 구분 | SFR-001 |')  # 라벨 없음", S.codes_in("| 구분 | SFR-001 |"))
show("header(info, ['Ⅲ. 제안요청', '2. 기능'], ['SFR-001'])",
     S.header({"doc_id": "R999", "org": "가나다기관", "biz": "테스트 시스템 구축 사업 "}, ["Ⅲ. 제안요청", "2. 기능"], ["SFR-001"]))
show("balanced([300, 300, 300, 300, 300], cap=700, groups=3)", S.balanced([300] * 5, 700, 3))
show("balanced([900, 900], cap=700, groups=2)  # 불가능", S.balanced([900, 900], 700, 2))
show("next_code('QUR-001', 'QUR-002')", S.next_code("| QUR-001 |", "| QUR-002 |"))
show("load_overrides(없는 경로)", S.load_overrides(Path("없는경로.csv")))

print("## embedding_input (가짜 입력)")
fake = [{"chunk_id": "R999#0000", "doc_id": "R999", "text": "[R999 | 기관 | 사업 | -]\n본문", "parent_id": "R999:표0001", "part": 2},
        {"chunk_id": "R999#0001", "doc_id": "R999", "text": "  ", "parent_id": "R999:표0001", "part": 1},
        {"chunk_id": "R999#0002", "doc_id": "R999", "text": "본문", "parent_id": "R999:표0001", "part": 1}]
recs = E.to_records(fake)
show("to_records(fake)  # 빈 text는 건너뜀", [(r["id"], sorted(r["metadata"])[:3]) for r in recs])
show("to_records(fake, skip_empty=False) 개수", len(E.to_records(fake, skip_empty=False)))
show("[len(b) for b in batches(list(range(7)), 3)]", [len(b) for b in E.batches(list(range(7)), 3)])
show("parent_group(fake) -> {parent_id: [chunk_id…]}", {k: [c["chunk_id"] for c in v] for k, v in E.parent_group(fake).items()})
try:
    E.to_records([{"text": "x"}])
except KeyError as e:
    show("to_records([{'text': 'x'}])  # chunk_id 없음", f"KeyError({e})")
try:
    E.read_chunks("없는경로.jsonl")
except FileNotFoundError as e:
    show("read_chunks(없는 파일)", "FileNotFoundError")

print("## 실제 데이터 (개수만)")
docs = C.load(root)
info, pages = docs[0]
show("load(root) 문서 수 / 첫 문서 info 키 / 첫 문서 쪽 수", (len(docs), sorted(info), len(pages)))
S.OVERRIDES.clear()
S.OVERRIDES.update(S.load_overrides(REPO / "docs" / "chunking" / "boundary_overrides.csv"))
sc = S.chunk_doc(info, pages)
bc = B.chunk_doc(info, pages, 1000, 200)
show("structure.chunk_doc(첫 문서) 청크 수 / 키 수 / 첫 chunk_id", (len(sc), len(sc[0]), sc[0]["chunk_id"]))
show("baseline.chunk_doc(첫 문서, 1000, 200) 청크 수 / 키 수 / 최대 길이", (len(bc), len(bc[0]), max(c["n_chars"] for c in bc)))
recs = E.to_records(E.read_chunks(root / "chunks" / "structure_chunks.jsonl"))
show("to_records(read_chunks(structure_chunks.jsonl)) 개수 / metadata 키", (len(recs), list(recs[0]["metadata"])))
