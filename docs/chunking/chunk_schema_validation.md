# 청크 스키마 검증

도구: Pydantic v2 (extra=forbid, strict). 형식 검사이며 내용 정확성은 보장하지 않음. 내용 대조는 `chunk_validation.md`(전수)와 `chunk_sample_check.md`(표본).

| 파일 | 레코드 | 형식 통과 |
|---|---|---|
| baseline_1000_200.jsonl | 13,260 | 13,260 |
| structure_chunks.jsonl | 14,568 | 14,568 |

형식 실패 항목: **0건**

교차 검사:

| 항목 | 기준(1000/200) | 구조 기반 |
|---|---|---|
| chunk_id 중복 | 0 | 0 |
| 문서 수가 98이 아님 | 0 | 0 |
| 문서 안 청크 번호가 0부터 이어지지 않는 문서 | 0 | 0 |
| 표 ID 가 파싱 표 목록에 없음 | 0 | 0 |
| 쪽이 문서 쪽 수를 넘음 | 0 | 0 |
| 조각 번호가 1..n 으로 이어지지 않는 묶음 | - | 0 |

검사 항목: 필수 필드·자료형·예상 밖 필드, chunk_id·doc_id·table_id 형식, chunk_id 의 문서 번호와 doc_id 일치, page_start≤page_end와 pages 정렬·범위,
n_chars=글자 수, spans 범위, also_pages·also_spans 짝, (구조) chunk_type 값, part≤n_parts, 요구사항 청크에 번호, 머리말 형식,
chunk_id 유일·문서별 0부터 연속, 표 ID 가 `파싱_최종본/tables.jsonl` 에 있음, 쪽이 문서 쪽 수 이내, 조각 번호 연속.

검사하지 않은 것: 글 내용의 정확성(별도 검사), 제목 경로가 맞는지, 검색 성능.
