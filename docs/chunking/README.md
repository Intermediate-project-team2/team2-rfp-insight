# 청크 결과

입력은 `data/parsed/final/rfp_parsed_final.jsonl` (중복 문서 R075·R098 제외, 98개 문서). **원문이 들어 있어 GitHub에 올리지 않는다.** 팀원 확인 전.

> **저장소에는 이 폴더의 `README.md`, `chunk_validation.md`, `chunk_evaluation_metrics.md`, `boundary_overrides.csv`, `baseline.json`만 올렸다.** 청크 파일은 `src/pipelines/run_pipeline.py`를 실행하면 데이터 폴더의 `data/processed/` 바로 아래에 만들어진다. 서버·색인·평가는 설정의 `[chunking] path`에 적힌 청크 버전 폴더(`processed/chunks/{청크 버전}/`)에서 읽으므로, 버전 이름을 주고 만들거나(아래 '버전 폴더에 쓰기'), 기준 자리에 만든 파일을 그 폴더로 옮겨 쓴다([실험 이름 규칙](../experiment-naming.md) 3절). `chunk_validation.md`, `chunk_evaluation_metrics.md`는 점검 스크립트를 빼기 전(커밋 `afef068`)의 코드로 만든 기록이다.

| 파일 | 내용 |
|---|---|
| `baseline_1000_200.jsonl` | **기준.** 1000자, 겹침 200자. 청크 13,260개 |
| `structure_chunks.jsonl` | **구조 기반.** 요구사항·제목·표 경계로 자름, 겹침 없음. 청크 14,563개 |
| `chunk_table_boundary_log.csv` | 쪽을 넘는 표를 이었는지 나눴는지의 기록 |
| `chunk_check.json` | 누락·길이·중복·쪽 번호·표 잘림 전수 검사 수치 |
| `version.json` | `structure_chunks.jsonl`을 무엇으로 만들었는지(아래 '청크의 출처') |

- 청크 1개 = 1줄. 공통 필드: chunk_id(`R001#0000`), doc_id, doc, file_name, org, biz, duplicate_doc_ids, duplicate_file_names, page_start, page_end, pages, table_ids, text, n_chars, method, spans(원문 쪽 위치).
- 구조 기반만 있는 필드: chunk_type(requirement·table·section·mixed), heading_path, req_codes, parent_id, part, n_parts. 구조 기반의 text 첫 줄은 `[문서 | 기관 | 사업명 | 제목 경로 | 요구사항 번호]` 머리말이다.
- 글이 똑같은 문서는 R006=R075, R017=R098. 청크는 R006·R017 것만 만들고 `duplicate_doc_ids`·`duplicate_file_names`에 R075·R098을 적었다.
- 같은 문서 안에서 글이 똑같은 청크는 하나로 합치고 합친 쪽을 `also_pages`·`also_spans`에 남겼다.
- 쪽 번호는 원본 PDF 쪽 번호(1부터)다.
- 코드: `src/chunking/` (chunk_baseline → chunk_structure → check_chunks, 공통 함수 chunk_common).
- 버전 폴더에 쓰기: `run_pipeline.py --chunk-version structure-v3` → `data/processed/chunks/structure-v3/`. 다른 파싱본으로 만들려면 `--parse-version p2 --chunk-version structure-v3` → `data/processed/chunks/p2-structure-v3/`. 버전을 주지 않으면 기준 자리(`data/processed/`)에 쓴다. 이미 있는 버전 폴더에는 쓰지 않는다.
- 길이를 바꿔 만들기: `run_pipeline.py --chunk-version structure-1500 --chunk-max 1500`. 검사도 같은 길이로 본다. 청킹 스크립트를 직접 불러도 이미 있는 버전의 파일은 덮어쓰지 않는다.
- 한계: 검색 성능 미측정. 제목 경로·요구사항 인식은 글 모양으로 추정한 값이라 정확도를 재지 않았다. 일반 표는 칸 수가 같고 머리 행이 다시 나오지 않을 때만 쪽을 넘어 잇고, 잘못 잇는 곳이 있을 수 있다. 자세한 것은 `chunk_validation.md`.

## 청크의 출처 (`version.json`)

구조 기반 청크를 만들면 같은 폴더에 `version.json`이 생긴다. 기준 자리(`data/processed/`)와 버전 폴더 모두 같다.

| 항목 | 내용 |
|---|---|
| `parse_version`, `chunk_version` | 청킹에 준 버전 이름. 주지 않았으면(기준) `null` |
| `method`, `max`, `max_req` | 방식 이름과 길이 상한 |
| `commit`, `uncommitted_changes` | 청킹 코드의 커밋과, 커밋하지 않은 수정이 있었는지. git 저장소 밖에서 돌리면(노트북) `null` |
| `inputs`, `output` | 입력 셋과 청크 파일의 해시. 항목 이름과 재는 방법은 아래 `baseline.json`과 같아 그대로 견줄 수 있다 |

- 폴더 이름만으로는 모르는 것을 남긴다. `--parse-version p2 --chunk-version structure-v3`과 `--chunk-version p2-structure-v3`은 같은 폴더에 쓰지만 `parse_version`이 다르다. 버전 없이 다시 파싱해 기준 최종본이 바뀐 것은 `parsed_pages`로 안다.
- `check_chunks.py`는 먼저 이 기록과 지금 입력을 견주고, 다르면 무엇이 다른지 알리고 멈춘다. 코드의 커밋만 다른 것은 막지 않는다. 기록이 없는 폴더(이 파일이 생기기 전에 만든 청크)는 그대로 검사한다.
- 청크 파일을 옮기거나 공유할 때는 `version.json`도 함께 옮긴다. 서버·색인·평가는 이 파일을 읽지 않는다.

## 기준 청크 고정

공유 색인이 쓰는 `structure_chunks.jsonl`(14,563개, 방식 이름 `structure_v2`)을 기준으로 고정했다. 기준의 입력과 출력 해시는 [`baseline.json`](baseline.json)에 있다.

| 기록의 항목 | 값을 재는 파일 | 기록한 값 |
|---|---|---|
| `parsed_pages` | 파싱 최종본의 쪽 파일 `rfp_parsed_final.jsonl` | 파일 해시 |
| `metadata_columns` | 메타데이터 CSV(98건) | 청킹이 읽는 열(doc_id, file_name, agency, project_name, duplicate_file_names)만의 해시. 다른 열이 바뀌어도 청크는 그대로다 |
| `boundary_overrides` | `docs/chunking/boundary_overrides.csv` | 검수 판정 파일의 해시(줄바꿈은 LF로 맞춰 계산) |
| `structure_chunks` | 청킹이 만든 `structure_chunks.jsonl` | 출력 파일 해시와 청크 수. 해시 앞 24자가 공유 색인 이름의 끝 24자다 |

기록에는 데이터 폴더 안의 경로를 적지 않았다. 앞의 두 파일이 데이터 폴더 어디에 있는지는 `src/chunking/chunk_common.py`의 `INPUT`, `META`가 정하고, 검사는 그 값을 읽는다. 폴더 이름이 바뀌어도 기록은 그대로다.

기준이 그대로 다시 만들어지는지 확인하는 명령(데이터 폴더의 청크 파일은 건드리지 않고 임시 폴더에서 청킹한다):

```bash
python -I -X utf8 src/chunking/check_baseline.py <데이터 폴더>
```

- 모두 같으면 종료 코드 0, 하나라도 다르면 어느 항목이 다른지 적고 종료 코드 1.
- 사업명(`project_name`)은 빈칸 하나, 공고 접두어 하나까지 청크 머리에 들어간다. 사업명을 다듬은 CSV를 넣으면 기준과 다른 청크가 나온다.
- 청킹 코드를 고친 뒤 이 검사가 통과하면 출력이 그대로인 변경이다. 통과하지 않는 변경(규칙을 바꾸는 실험)은 기준에 넣지 않고, 방식 이름(`method`)과 청크 파일을 따로 둔다.
