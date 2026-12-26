# 청크 결과

입력은 `data/parsed/final/rfp_parsed_final.jsonl` (중복 문서 R075·R098 제외, 98개 문서). **원문이 들어 있어 GitHub에 올리지 않는다.** 팀원 확인 전.

> **저장소에는 이 폴더의 `README.md`, `chunk_validation.md`, `chunk_evaluation_metrics.md`, `boundary_overrides.csv`만 올렸다.** 청크 파일은 `src/pipelines/run_pipeline.py`를 실행하면 데이터 폴더의 `data/processed/`에 만들어진다. `chunk_validation.md`, `chunk_evaluation_metrics.md`는 점검 스크립트를 빼기 전(커밋 `afef068`)의 코드로 만든 기록이다.

| 파일 | 내용 |
|---|---|
| `baseline_1000_200.jsonl` | **기준.** 1000자, 겹침 200자. 청크 13,260개 |
| `structure_chunks.jsonl` | **구조 기반.** 요구사항·제목·표 경계로 자름, 겹침 없음. 청크 14,563개 |
| `chunk_table_boundary_log.csv` | 쪽을 넘는 표를 이었는지 나눴는지의 기록 |
| `chunk_check.json` | 누락·길이·중복·쪽 번호·표 잘림 전수 검사 수치 |

- 청크 1개 = 1줄. 공통 필드: chunk_id(`R001#0000`), doc_id, doc, file_name, org, biz, duplicate_doc_ids, duplicate_file_names, page_start, page_end, pages, table_ids, text, n_chars, method, spans(원문 쪽 위치).
- 구조 기반만 있는 필드: chunk_type(requirement·table·section·mixed), heading_path, req_codes, parent_id, part, n_parts. 구조 기반의 text 첫 줄은 `[문서 | 기관 | 사업명 | 제목 경로 | 요구사항 번호]` 머리말이다.
- 글이 똑같은 문서는 R006=R075, R017=R098. 청크는 R006·R017 것만 만들고 `duplicate_doc_ids`·`duplicate_file_names`에 R075·R098을 적었다.
- 같은 문서 안에서 글이 똑같은 청크는 하나로 합치고 합친 쪽을 `also_pages`·`also_spans`에 남겼다.
- 쪽 번호는 원본 PDF 쪽 번호(1부터)다.
- 코드: `src/chunking/` (chunk_baseline → chunk_structure → check_chunks, 공통 함수 chunk_common).
- 버전 폴더에 쓰기: `run_pipeline.py --chunk-version structure-v3` → `data/processed/chunks/structure-v3/`. 다른 파싱본으로 만들려면 `--parse-version p2 --chunk-version structure-v3` → `data/processed/chunks/p2-structure-v3/`. 버전을 주지 않으면 기준 자리(`data/processed/`)에 쓴다. 이미 있는 버전 폴더에는 쓰지 않는다.
- 길이를 바꿔 만들기: `run_pipeline.py --chunk-version structure-1500 --chunk-max 1500`. 검사도 같은 길이로 본다. 청킹 스크립트를 직접 불러도 이미 있는 버전의 파일은 덮어쓰지 않는다.
- 한계: 검색 성능 미측정. 제목 경로·요구사항 인식은 글 모양으로 추정한 값이라 정확도를 재지 않았다. 일반 표는 칸 수가 같고 머리 행이 다시 나오지 않을 때만 쪽을 넘어 잇고, 잘못 잇는 곳이 있을 수 있다. 자세한 것은 `chunk_validation.md`.
