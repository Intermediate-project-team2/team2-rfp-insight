# 파싱·청킹 입출력 명세 (임베딩 담당용)

파싱과 청킹이 무엇을 받아 무엇을 내놓는지, 임베딩 전에 어떤 함수로 어떻게 읽으면 되는지 정리했음. 예시 값은 설명용임. 청크·파싱 파일에는 RFP 원문이 들어 있어서 깃에는 없음.

## 1. 전체 흐름

```
원본 RFP(HWP·PDF) → [파싱] → 쪽 단위 JSONL + 표 JSONL → [청킹] → 청크 JSONL → (임베딩 입력으로 변환) → 임베딩 → 검색
                      └ 문서 메타데이터 CSV ─────────────────────────────────────┘ (doc_id로 연결)
```

임베딩 호출·벡터 저장·검색은 파싱·청킹 범위 밖임.

## 2. 파싱

| 구분 | 내용 |
|---|---|
| 인풋 | 원본 RFP 파일(HWP, PDF) 100개(중복 2개 포함), 문서 정보(doc_id 대조표) |
| 실행 | `python -I -X utf8 src/parsers/run_all.py <프로젝트 루트> <RapidOCR 라이브러리 폴더>` (단계별 코드는 `src/parsers/README.md`) |
| 아웃풋 1 | `rfp_parsed_final.jsonl` — 한 줄이 한 쪽, 9,455줄 |
| 아웃풋 2 | `tables.jsonl` — 한 줄이 표 하나, 11,401개 |
| 아웃풋 3 | `메타데이터_100건.csv` — 한 줄이 문서 하나 (`src/parsers/build_metadata.py`, 규칙 기반) |

쪽 한 줄(`rfp_parsed_final.jsonl`)의 항목과 타입

| 항목 | 타입 | 뜻 |
|---|---|---|
| `doc_id` | str | 문서 ID (예: R001) |
| `duplicate_of` | str 또는 null | 중복 문서면 원본 문서 ID |
| `doc` | str | 문서명 |
| `page` | int | 쪽 번호 |
| `text` | str | 쪽 글 (표는 마크다운 표 형태로 들어 있음) |
| `tables` | list | 이 쪽의 표 정보 |

표 한 줄(`tables.jsonl`)의 항목과 타입

| 항목 | 타입 | 뜻 |
|---|---|---|
| `table_id` | str | 표 ID (예: R001_p016_t01) |
| `doc`, `page` | str, int | 문서명, 쪽 번호 |
| `bbox` | list(4) | 표 위치 |
| `n_rows`, `n_cols` | int | 행·열 수 |
| `html` | str | 표 HTML |
| `text` | str | 표 글 |
| `method` | str | 표를 뽑은 방식 |

## 3. 청킹

| 구분 | 내용 |
|---|---|
| 인풋 | `rfp_parsed_final.jsonl` (중복 2건을 뺀 98개 문서, 9,276쪽), `tables.jsonl` |
| 실행 | `python -I -X utf8 src/chunking/run_chunking.py` (프로젝트 루트에서 실행, API 호출 없음) |
| 아웃풋 | `structure_chunks.jsonl`(구조 기반 14,564개), `baseline_1000_200.jsonl`(기준 13,260개) |
| 핵심 함수 | `chunk_structure.chunk_doc(info, pages, mx=1000, mx_req=1800)`, `chunk_baseline.chunk_doc(info, pages, limit, overlap)` |
| 보조 함수 | `chunk_common.load`, `blocks_of`, `table_ids`, `read_jsonl`, `write` |

청크 한 줄의 항목과 타입

| 항목 | 타입 | 뜻 |
|---|---|---|
| `chunk_id` | str | 청크 ID (예: R001#0000), 벡터 저장소 키로 사용 |
| `doc_id`, `doc`, `org`, `biz` | str | 문서 ID, 문서명, 기관, 사업명 |
| `pages` | list[int] | 청크가 걸친 쪽 |
| `page_start`, `page_end` | int | 시작·끝 쪽 |
| `chunk_type` | str | requirement / table / section / mixed |
| `heading_path` | list[str] | 장·절 제목 경로 |
| `req_codes` | list[str] | 요구사항 번호 |
| `parent_id`, `part`, `n_parts` | str/int 또는 null | 나뉜 조각의 원래 덩어리와 순서 |
| `table_ids` | list[str] | 청크에 든 표 ID |
| `text` | str | 청크 내용 (구조 기반은 맨 앞에 출처 꼬리표) |
| `n_chars`, `method`, `spans` | int, str, list | 글자 수, 청킹 방식, 원문 위치 기록 |

## 4. 임베딩 전 변환 함수 (`src/chunking/embedding_input.py`)

API를 호출하지 않고, 청크를 임베딩 입력으로 바꾸는 것까지만 함.

| 함수 | 입력 → 출력 |
|---|---|
| `read_chunks(path)` | 청크 JSONL 경로 → `list[dict]` |
| `to_records(chunks)` | `list[dict]` → `[{"id": str, "text": str, "metadata": dict}]` |
| `batches(records, size)` | records → size개씩 묶은 목록을 차례로 돌려줌 |
| `parent_group(chunks)` | `list[dict]` → `{parent_id: 순서대로 정렬한 조각 목록}` |

```python
from embedding_input import read_chunks, to_records, batches

records = to_records(read_chunks("structure_chunks.jsonl"))
for batch in batches(records, 100):
    texts = [r["text"] for r in batch]       # 임베딩 모델에 넣을 글
    ids = [r["id"] for r in batch]           # 벡터 저장소 키
    metas = [r["metadata"] for r in batch]   # 벡터와 함께 저장할 값
```

확인한 결과: 구조 기반 14,564개가 모두 `chunk_id`를 가졌고, 빈 글은 0개였음. 100개씩 묶으면 146묶음임.

## 5. 임베딩 쪽에서 정해야 하는 것

- 임베딩 모델: 정해지지 않았음. 토큰 길이는 `cl100k_base`로 잰 예비 값(구조 기반 평균 634, 최대 1,724)이라 모델이 정해지면 다시 재야 함
- 어느 청크 파일을 쓸지: 구조 기반이 구조 지표에서 낫다는 것만 확인했고, 검색 성능은 비교하지 못했음
- 꼬리표를 임베딩 글에 포함할지: 정하지 않았음
- 벡터 저장소에 `list` 타입 메타데이터(`pages`, `heading_path`, `req_codes`, `table_ids`)를 넣을 수 없으면 문자열로 합쳐서 저장해야 함
- 문서 메타데이터 연결: 청크의 `doc_id`는 `R001`, 메타데이터 CSV의 `doc_id`는 `001` 형식이라 맞춰야 함

## 6. 한계

- 청크가 파싱 결과와 같은지는 검사했음(누락 글자 0, 다른 청크 0). 파싱 단계에서 빠진 글자는 이 검사로 잡히지 않음
- 파싱 결과에서 PDF보다 글자가 모자란 후보 쪽 18쪽은 사람이 확인하지 못했음
- 쪽을 넘는 표를 이을지 판단이 애매한 곳 31곳은 규칙 판정 그대로임
- 팀원 확인 전임
