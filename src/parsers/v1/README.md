# 데이터 파트: RFP 파싱 V1

지금 청킹과 서버가 쓰는 기준 파싱입니다. 두 버전의 차이는 [../README.md](../README.md)에 있습니다.

HWP·PDF 공고문에서 쪽별 본문과 HTML 표를 뽑고, 형식을 검사하는 코드입니다.

원본 문서와 추출 결과는 공개 저장소에 올리지 않습니다.

## 필요한 것

- `pip install -r requirements-data.txt` (노트북을 실행하려면 `requirements-dev.txt`)
- 윈도우·리눅스에서 같이 돈다. HWP → PDF 변환은 들어 있지 않으므로 `data/raw/PDF/`에 변환한 PDF가 있어야 함

## 데이터 폴더

데이터는 모두 데이터 폴더의 `data/` 아래에 둡니다. 데이터 폴더는 실행기의 `--root`이고, 생략하면 저장소 루트입니다. 폴더는 만든 단계별로 나뉩니다.

```
<데이터 폴더>/data/
├─ raw/          입력. 사람이 둔다
│  ├─ originals/    HWP·PDF 원본
│  ├─ PDF/          변환한 PDF (서버도 여기서 읽는다)
│  └─ *.csv         문서 번호표 doc_ids.csv, 문서 목록 document_list.csv. 있으면 쓰는 keywords_100.csv, g2b_values.csv, corrections.csv
├─ parsed/       파싱이 만든 것 전부
│  ├─ final/        다음 단계가 읽는 결과 (최종본, 메타데이터)
│  └─ …             중간 결과, 기록
└─ processed/    청킹이 만든 것 전부 (청크, 검사 결과)
```

파일마다 무엇이고 어디에 쓰는지는 아래 [산출물](#산출물)에 있습니다.

2026-12-26 이전에는 폴더·파일 이름이 한글이었습니다. 옛 이름으로 받은 자료는 아래 표대로 옮깁니다. 내용은 그대로이고 이름만 다릅니다.

| 옛 이름 | 지금 이름 |
|---|---|
| `원본/` | `data/raw/originals/` |
| `PDF/` | `data/raw/PDF/` |
| `문서목록_메타데이터.csv` | `data/raw/document_list.csv` |
| `parsed/` | `data/parsed/` |
| `공유자료/doc_id_대조표.csv` | 옮기지 않음. 공유받은 `data/raw/doc_ids.csv`를 씀 (아래 [문서 번호표](#문서-번호표)) |
| `공유자료/키워드_100건.csv`, `g2b_값.csv`, `교정_값.csv` | `data/raw/keywords_100.csv`, `g2b_values.csv`, `corrections.csv` |
| `공유자료/메타데이터_100건.csv` | `data/parsed/metadata_draft.csv` |
| `공유자료/최종/메타데이터_98건.csv`, `메타데이터_100건.csv` (`.xlsx` 포함) | `data/parsed/final/metadata_98.csv`, `metadata_100.csv` |
| `파싱_최종본/` | `data/parsed/final/` |
| `추출요약.csv`, `추출실패.csv` | `extract_summary.csv`, `extract_failures.csv` |
| `정제_제거줄.csv`, `정제_삭제상세.csv` | `removed_lines.csv`, `removed_lines_detail.csv` |
| `OCR_적용쪽.csv`, `OCR_그림쪽.csv`, `그림도형쪽_목록.csv` | `ocr_pages.csv`, `ocr_figure_pages.csv`, `graphic_pages.csv` |
| `띄어쓰기_복원.csv`, `원본_칸배치.csv` | `spacing_restored.csv`, `hwp_cell_layout.csv` |
| `스키마검증.md`, `스키마_실패.csv` | `schema_validation.md`, `schema_failures.csv` |

## 문서 번호표

문서 번호(`doc_id`)와 표 번호(`table_id`)는 `data/raw/doc_ids.csv`에 적힌 번호를 씁니다. 평가 정답과 서버 DB가 이 번호로 문서를 찾으므로, 파싱은 번호를 매기지 않고 읽기만 합니다.

- 데이터 담당자가 공유한 파일을 받아 그대로 둡니다. 엑셀로 열어 저장하면 내용이 달라져 쓸 수 없습니다.
- `--reparse`는 번호표가 팀이 정한 것이고(`data_paths.py`의 `DOC_IDS_SHA256`), 목록의 원본과 PDF가 모두 있고, 원본이 그때 그 파일일 때만 시작합니다. 어긋나면 무엇이 다른지 알리고 멈춥니다.
- 저장된 최종본으로 청킹만 할 때는 번호표가 없어도 됩니다.

문서를 추가할 때(담당자):

1. 원본을 `data/raw/originals/`에, PDF를 `data/raw/PDF/`에 넣고 `python -I -X utf8 src/parsers/v1/make_doc_ids.py <데이터 폴더>`를 실행합니다. 새 문서만 다음 번호를 받습니다. 빠진 파일이 있거나 번호표가 팀이 정한 것(가장 최근 공유본)이 아니면 고치지 않습니다.
2. 찍힌 해시를 `DOC_IDS_SHA256`에 적어 커밋하고, 새 번호표를 공유합니다.

## 실행

```bash
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse
```

```
본문 추출 → 머리말·꼬리말 제거 → OCR → 표 추출 → 그림 OCR → HWP 원본 기준 보정 → 형식 검사 → 최종본 → 메타데이터 → 청킹
```

- 결과: `data/parsed/final/rfp_parsed_final.jsonl` (1줄 = 1쪽: `doc_id`, `doc`, `page`, `text`, `tables`)
- OCR은 설치된 `rapidocr`를 씀. 다른 폴더의 것을 쓰려면 `--ocr-lib <폴더>`
- `--ocr-min-chars <수>`: 글자가 이보다 적은 쪽에 OCR을 씀. 생략하면 30
- `--parse-version <이름>`: 파싱본의 버전. 최종본과 거기서 뽑은 메타데이터를 `data/parsed/<이름>/`에 쓰고 청킹은 거기서 읽음. 기준 최종본(`data/parsed/final/`)을 덮어쓰지 않고 파싱을 바꿔 볼 때 씀. 이 값만 주면 메타데이터까지만 만들고 청킹은 하지 않음. 시작할 때 그렇게 알림
- `--chunk-version <이름>`: 청크의 버전. 청크와 검사 결과를 `data/processed/chunks/<이름>/`에 씀. `--parse-version`과 함께 주면 폴더 이름이 `<파싱 버전>-<청킹 버전>`이 됨(예: `p2-structure-v3`)
- `--chunk-max <MAX> [MAX_REQ]`: 구조 기반 청크의 길이 상한(일반 청크, 요구사항 청크). 생략하면 1000, 1800. 청킹과 검사에 같은 값을 넘김. `--chunk-version`과 함께만 받음(기준 청크는 기본 길이로만 만듦)
- 버전을 주지 않으면 기준 자리를 읽고 씀. 이미 파일이 있는 버전 폴더에는 쓰지 않고 멈춤. 폴더 규칙은 `data_paths.py`의 `final_dir`, `chunk_dir`

### 파싱 버전의 메타데이터

`--reparse --parse-version p2`는 `data/parsed/p2/`에 `metadata_draft.csv`, `metadata_98.csv`, `metadata_100.csv`도 만듭니다. 새 파싱본을 서버에 쓰려면 이 폴더의 `metadata_100.csv`를 적재합니다.

- 기준 초안(`data/parsed/metadata_draft.csv`)에서 사람이 `verified`를 채운 행은 새 버전으로 가져옵니다. 행 전체를 지키므로 그 문서는 새로 읽은 값으로 바뀌지 않습니다.
- `keywords_100.csv`, `g2b_values.csv`, `corrections.csv`가 `data/raw/`에 없으면 키워드, 공고 번호, 입찰 마감일 같은 값이 비고, 시작할 때와 메타데이터를 만들 때 경고합니다. 서버에 넣을 메타데이터는 세 파일을 받아 둔 뒤 만듭니다.
- 파싱은 다시 하지 않고 메타데이터만 다시 만들 때(세 파일을 나중에 받았거나 `verified`를 채웠을 때). 기관명·사업명은 청크에도 들어가므로, 이 둘을 고쳤으면 새 청킹 버전으로 청킹도 다시 합니다:

```bash
python -I -X utf8 src/parsers/v1/build_metadata.py <데이터 폴더> data/parsed/p2
```

```bash
python -I -X utf8 src/parsers/v1/apply_team_decisions.py <데이터 폴더> data/parsed/p2
```

## 산출물

파싱이 만드는 파일은 모두 `data/parsed/` 아래에 있습니다. 다음 단계가 읽는 것은 `final/`의 굵게 표시한 두 파일입니다.

**`data/parsed/final/` — 결과**

| 파일 | 만드는 파일 | 내용 | 쓰임 |
|---|---|---|---|
| **`rfp_parsed_final.jsonl`** | `build_final.py` | 1줄 = 1쪽. 정제한 글과 그 쪽의 표, 문서 번호(R001) | 청킹이 읽음 |
| **`metadata_98.csv`** | `apply_team_decisions.py` | 글이 같은 문서를 합친 문서 목록 | 청킹이 읽음 |
| `metadata_100.csv` | `apply_team_decisions.py` | 합치기 전 전체 문서 목록 | 서버의 공고 적재(`load-documents --file`)에 넣음 |
| `metadata_98.xlsx`, `metadata_100.xlsx` | `apply_team_decisions.py` | 위 두 CSV와 같은 내용 | 사람이 열어 봄 |
| `tables.jsonl` | `build_final.py` | 표만 따로. 번호는 R001 형식 | 읽는 코드 없음 |
| `README.md` | `build_final.py` | 쪽·문서·표 수와 파일 설명 | 사람이 확인 |
| `pages_clean.jsonl`, `schema_validation.md`, `ocr_pages.csv`, `ocr_figure_pages.csv`, `removed_lines.csv` | `build_final.py` | `data/parsed/`에 있는 같은 파일의 사본 | 최종본을 폴더째 전달할 때의 근거 자료 |

**`data/parsed/` — 중간 결과** (뒤 단계가 읽는다)

| 파일 | 만드는 파일 | 내용 | 쓰임 |
|---|---|---|---|
| `pages.jsonl` | `extract_pdf.py` | PDF에서 읽은 쪽별 본문 | 머리말·꼬리말 제거의 입력 |
| `pages_clean.jsonl` | `clean_pages.py` | 머리말·꼬리말을 뺀 본문. OCR, 띄어쓰기 복원, 행 나누기가 이 파일을 고쳐 쓴다 | 최종본의 재료 |
| `tables.jsonl` | `build_tables_html.py` | HTML 표. 띄어쓰기 복원, 행 나누기가 이 파일을 고쳐 쓴다 | 최종본의 재료 |
| `hwp_reference.jsonl` | `hwp_reference.py` | HWP 원본에서 꺼낸 글과 표 | 띄어쓰기 복원, 행 나누기의 기준 |
| `graphic_pages.csv` | `audit_graphics.py` | 그림·도형이 있는 쪽 목록 | 그림 OCR의 입력 |
| `metadata_draft.csv` | `build_metadata.py` | 문서에서 뽑은 메타데이터. 사람이 `verified`를 채운 행은 다시 만들 때 지킨다. 다른 파싱 버전의 것은 그 버전 폴더에 있다 | 팀 결정 반영의 입력 |
| `pages_clean_pdf_only.jsonl`, `tables_pdf_only.jsonl` | `run_pipeline.py` | HWP로 고치기 전의 사본 | 고치기 전후 비교 |

**`data/parsed/` — 기록** (코드는 읽지 않는다. 사람이 결과를 확인할 때 본다)

| 파일 | 만드는 파일 | 내용 |
|---|---|---|
| `extract_summary.csv`, `extract_failures.csv` | `extract_pdf.py` | 문서별 추출 요약, 읽지 못한 문서(있을 때만 생김) |
| `removed_lines.csv`, `removed_lines_detail.csv` | `clean_pages.py` | 지운 머리말·꼬리말 줄의 요약과 상세 |
| `ocr_raw.jsonl`, `ocr_pages.csv` | `ocr_empty_pages.py` | 글자가 거의 없는 쪽의 OCR 원문, OCR을 쓴 쪽 목록 |
| `ocr_figures_raw.jsonl`, `ocr_figure_pages.csv` | `ocr_figures.py` | 그림 쪽의 OCR 원문, OCR을 쓴 쪽 목록 |
| `spacing_restored.csv` | `restore_spacing.py` | 띄어쓰기를 고친 곳 |
| `hwp_cell_layout.csv` | `split_rows.py` | HWP 기준으로 표의 행을 고친 곳 |
| `schema_validation.md`, `schema_failures.csv` | `validate_schema.py` | 형식 검사 요약, 검사에 걸린 레코드 |

청킹이 만드는 파일은 `data/processed/`에 있고 [docs/chunking/README.md](../../../docs/chunking/README.md)에 적혀 있습니다.

## 노트북

전체 흐름(파싱 → 청킹 → 검증)은 [`notebooks/pipeline/pipeline_end_to_end.ipynb`](../../../notebooks/pipeline/pipeline_end_to_end.ipynb) 하나에서 봅니다. 실행 방법은 노트북 0절에 있습니다.

## 파일

단계 파일은 실행 순서대로이고, 하나가 `python <파일> <데이터 폴더>`로 따로 돕니다.

| 단계 파일 | 하는 일 |
|---|---|
| `extract_pdf.py` | PDF에서 쪽 단위 글을 뽑음 |
| `clean_pages.py` | 여러 쪽에 반복되는 머리말·꼬리말 줄을 지움 |
| `ocr_empty_pages.py` | 글자가 거의 없는 쪽에 OCR을 씀 |
| `build_tables_html.py` | 표를 HTML로 저장함 |
| `audit_graphics.py` | 글자로 뽑히지 않는 그림·도형이 있는 쪽을 찾음 |
| `ocr_figures.py` | 그림 영역만 OCR해서 본문에 덧붙임 |
| `hwp_reference.py` | HWP 원본에서 문단과 표를 꺼냄 |
| `restore_spacing.py` | HWP 원본을 보고 띄어쓰기·줄바꿈·기호를 되돌림 |
| `split_rows.py` | 선이 모자라 흐트러진 표를 HWP 원본을 보고 바로잡음 |
| `validate_schema.py` | 결과의 형식을 검사함 |
| `make_doc_ids.py` | 문서 번호표를 읽고, 쪽·표의 번호를 대조하고(`--check`), 새 문서에 번호를 줌 |
| `build_final.py` | 최종본을 한 폴더에 모음 |
| `build_metadata.py` | 최종본에서 공고 단위 메타데이터를 뽑음 |
| `apply_team_decisions.py` | 팀 결정(중복 문서 합치기 등)을 메타데이터에 반영함 |

표 복원은 아래 순서로 쌓여 있고, 아래 파일이 위 파일만 부릅니다. 본문 추출(`extract_pdf.py`)과 표 추출(`build_tables_html.py`)이 같은 격자를 씁니다.

| 표 복원 파일 | 하는 일 |
|---|---|
| `table_cell_text.py` | 칸 안의 글을 읽고 넘어간 줄을 이음 |
| `table_lines.py` | 쪽의 선·점선·시간 축을 읽음 |
| `table_schedule.py` | 일정표의 막대와 색칠 칸을 읽음 |
| `table_finder.py` | 표 찾기(PyMuPDF)에 넘길 도형을 고름 |
| `table_repair.py` | 찾은 표를 잇고, 나누고, 표가 아닌 것을 가려냄 |
| `table_grid.py` | 쪽의 표를 찾아 격자로 만듦 (`page_tables`) |
| `table_render.py` | 격자를 HTML 표와 본문용 글로 적음 |

| 함께 쓰는 파일 | 하는 일 |
|---|---|
| `../data_paths.py` | 단계가 읽고 쓰는 폴더·파일 이름 |
| `glyphs.py`, `glyph_shape.py` | 깨져 나오는 기호를 보통 글자로 바꿈 |
| `ocr_common.py` | OCR 엔진 설정 |

## 함께 있는 것

- 파싱·검증 보고서: [`docs/parsing/parsing_validation_report.md`](../../../docs/parsing/parsing_validation_report.md)
- 청킹 코드: `src/chunking/` (`<데이터 폴더>`는 위와 같음)

## 알려진 한계

- 모든 쪽을 사람이 확인하지 않았으므로 정확도를 수치로 말하지 않음
- 검수 상태: 팀원 확인 전
- PyMuPDF는 AGPL-3.0 또는 상용 라이선스
