# 청크 결과

입력은 `파싱_최종본/rfp_parsed_final.jsonl` (중복 문서 R075·R098 제외, 98개 문서). **원문이 들어 있어 GitHub에 올리지 않는다.** 팀원 확인 전.

> **저장소에는 이 폴더의 `README.md`, `chunk_validation.md`, `chunk_evaluation_metrics.md`, `boundary_overrides.csv`만 올렸다.** 아래 표의 나머지 파일은 `run_chunking.py`를 실행하면 데이터 폴더의 `chunks/`에 만들어진다. 임베딩 담당용 설명은 `notebooks/parsing_chunking_embedding_handoff.ipynb`에 있다.

| 파일 | 내용 |
|---|---|
| `baseline_1000_200.jsonl` | **기준.** 1000자, 겹침 200자. 청크 13,260개 |
| `structure_chunks.jsonl` | **구조 기반.** 요구사항·제목·표 경계로 자름, 겹침 없음. 청크 14,564개 |
| `chunk_input_check.md` | 파싱 최종본이 청킹에 넣을 수 있는 모양인지(JSON·필드·쪽 번호·표 ID·빈 쪽·깨진 글자) |
| `chunk_rule_check.json` | 쪽을 넘는 표, 표 나눔, 중복 문서, 파일과 방식의 대응을 센 값 |
| `chunk_type_samples.json` | 문단·요구사항·여러 쪽 표·긴 표·긴 행 유형별 표본 10개씩과 코드 검사 결과 |
| `chunk_run_log.md` | 실행 시간·경고·방식과 파일의 대응 |
| `chunk_validation.md` | 전수 검사 결과(누락·길이·중복·쪽 번호·표 잘림)와 해시, 한계 |
| `chunk_schema_validation.md` | 청크 필드 형식 검사 (Pydantic) |
| `chunk_sample_check.md`, `chunk_sample_check.json` | 시드 고정 표본 100쪽 대조와 눈으로 본 결과 |
| `chunk_manual_review_notes.md` | 눈으로 읽은 청크와 이상한 점 (코드 검사와 구분) |
| `chunk_review_list.csv` | 사람이 볼 청크 목록 (번호·쪽·길이만, 원문 없음) |
| `chunk_review_sample.md` | **눈으로 검사용.** 표본 쪽의 청크 전문. 원문이 있다 |
| `chunk_check.json` | 검사 수치 (다른 문서가 이 값을 읽는다) |
| `_수정전/` | 예전 청크. 쓰지 않는다 |

- 청크 1개 = 1줄. 공통 필드: chunk_id(`R001#0000`), doc_id, doc, file_name, org, biz, duplicate_doc_ids, duplicate_file_names, page_start, page_end, pages, table_ids, text, n_chars, method, spans(원문 쪽 위치).
- 구조 기반만 있는 필드: chunk_type(requirement·table·section·mixed), heading_path, req_codes, parent_id, part, n_parts. 구조 기반의 text 첫 줄은 `[문서 | 기관 | 사업명 | 제목 경로 | 요구사항 번호]` 머리말이다.
- 글이 똑같은 문서는 R006=R075, R017=R098. 청크는 R006·R017 것만 만들고 `duplicate_doc_ids`·`duplicate_file_names`에 R075·R098을 적었다.
- 같은 문서 안에서 글이 똑같은 청크는 하나로 합치고 합친 쪽을 `also_pages`·`also_spans`에 남겼다.
- 쪽 번호는 원본 PDF 쪽 번호(1부터)다.
- 코드: `src/chunking/` (check_input → chunk_baseline → chunk_structure → check_chunks → check_rules → sample_check → write_docs, 공통 함수 chunk_common). 한 번에 실행: `python -I -X utf8 src/chunking/run_chunking.py`
- 한계: 검색 성능 미측정. 제목 경로·요구사항 인식은 글 모양으로 추정한 값이라 정확도를 재지 않았다. 일반 표는 칸 수가 같고 머리 행이 다시 나오지 않을 때만 쪽을 넘어 잇고, 잘못 잇는 곳이 있을 수 있다. 자세한 것은 `chunk_validation.md`.
