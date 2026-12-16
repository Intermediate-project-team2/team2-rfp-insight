"""청킹 전체 실행: 기준선 → 구조 기반 → 검사 → 검증 문서. 파싱 최종본이 바뀌면 이것만 다시 실행한다.

사용(프로젝트 루트에서): python -I -X utf8 src/chunking/run_chunking.py
출력: chunks/baseline_1000_200.jsonl, structure_chunks.jsonl, 청킹_검사.json, 청킹_검증.md
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_chunks  # noqa: E402
import chunk_baseline  # noqa: E402
import chunk_common as C  # noqa: E402
import chunk_structure  # noqa: E402

DOC = """# 청킹 검증

만든 시각 {now} · 입력 `{input}` ({stamp} 판) · 다시 만들기: `python -I -X utf8 src/chunking/run_chunking.py`

## 방식

| 항목 | 기준(1000/200) `baseline_1000_200.jsonl` | 구조 기반 `structure_chunks.jsonl` |
|---|---|---|
| 자르는 곳 | 문단을 1000자까지 채우고 끝 200자를 겹침 | 요구사항 번호, 제목, 표 경계. 겹침 없음 |
| 길이 상한 | 1000자 | 1000자, 요구사항 1800자 (머리말 포함) |
| 표 | 따로 다루지 않음 | 상한을 넘을 때만 행 단위로 나누고 머리 행을 반복 |
| 긴 요구사항 | 따로 다루지 않음 | 번호·명칭 행을 조각마다 반복, `parent_id`로 묶음 |
| 청크 머리말 | 없음 | 문서번호, 기관, 사업명, 제목 경로, 요구사항 번호 |

- 문서 98건. R075·R098은 청크를 만들지 않고 R006·R017 청크의 `duplicate_doc_ids`, `duplicate_file_names`에 남긴다.
- 청크 필드: `chunk_id`, `doc_id`, `doc`, `file_name`, `org`, `biz`, `pages`, `page_start`, `page_end`, `table_ids`, `text`, `n_chars`, `method`, `spans`(원문 위치).
  구조 기반은 `chunk_type`, `heading_path`, `req_codes`, `parent_id`, `part`, `n_parts`도 있다.
- 본문이 200자 미만인 제목·도입 문장은 상한 안에서 옆 청크에 붙인다.

## 실측값

{table}

## 읽는 법

- 누락 글자는 빈칸을 뺀 원문 글자 중 어느 청크의 위치(`spans`)에도 없는 수다. '원문과 다른 청크'는 청크 본문이 그 위치의 원문과 다른 수다.
- 기준 원문은 파싱 최종본이다. 파싱이 PDF에서 놓친 글은 여기서 잡히지 않는다.
- '겹침·반복 비율'은 청크 본문 글자 합이 원문보다 얼마나 많은지다. 기준 방식은 겹침, 구조 기반은 반복한 머리 행이 원인이다.

## 남은 한계

- **검색 성능 미측정.** 임베딩·검색은 담당 범위 밖이라 두 방식 중 어느 쪽이 답을 더 잘 찾는지는 모른다.
- 제목 경로는 줄 앞 번호(Ⅰ., 1.)로 추정한다. 번호 목록의 한 항목이 제목으로 잡힌 곳이 있고, 정확도는 재지 않았다.
- 요구사항 인식은 '요구사항 번호/고유번호/ID' 행이 있는 표만 대상이다. 그 밖의 형식은 일반 표로 처리된다. 사람이 원문과 대조한 정확도는 없다.
- 쪽을 넘긴 요구사항 표는 '다음 쪽이 표로 시작하면 이어짐'으로 판단한다.
- 상한보다 긴 표는 나뉜다. 첫 행이 250자를 넘는 표는 그 행을 머리 행으로 반복하지 않는다. 상한보다 긴 행은 행 안에서 잘린다.
- 머리말이 길면 800자에 가까운 표도 나뉠 수 있다.
- 길이는 글자 수다. 토큰 수는 재지 않았다.
"""


def main(root: Path) -> None:
    chunk_baseline.main(root)
    chunk_structure.main(root)
    result = check_chunks.main(root)
    names = list(result)
    keys = list(dict.fromkeys(k for v in result.values() for k in v))
    table = ["| 항목 | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    table += [f"| {k} | " + " | ".join(f"{result[n].get(k, 0):,}" for n in names) + " |" for k in keys]
    stamp = time.strftime("%m-%d %H:%M", time.localtime((root / C.INPUT).stat().st_mtime))
    (root / "chunks" / "청킹_검증.md").write_text(
        DOC.format(now=time.strftime("%m-%d %H:%M"), input=C.INPUT, stamp=stamp, table="\n".join(table)), encoding="utf-8")


if __name__ == "__main__":
    main(Path(__file__).resolve().parents[2] / "data" / "raw")
