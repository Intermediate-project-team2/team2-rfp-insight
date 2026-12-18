# 데이터 파트: RFP 파싱

HWP·PDF 공고문에서 쪽별 본문과 HTML 표를 뽑고, 형식과 원본 일치를 점검하는 코드입니다.

원본 문서와 추출 결과는 공개 저장소에 올리지 않습니다.

## 필요한 것

- `pip install -r requirements.txt` (노트북을 실행하려면 커널이 든 `requirements-dev.txt`)
- HWP 변환·대조(`hwp_to_pdf.py`, `ole.py`, `hwp_reference.py`)는 Windows와 한컴오피스 환경 전용
- OCR 단계는 RapidOCR이 설치된 폴더 경로를 인수로 받음 (생략하면 OCR을 건너뜀)

## 데이터 폴더

```
data/raw/            <- <데이터 폴더> (Git 제외)
├─ data_list.csv     문서 목록 (노트북 01)
├─ 변환검사표.csv    HWP→PDF 변환 검사 결과 (노트북 02·03)
├─ 원본/             HWP 원본
├─ PDF/              변환한 PDF
├─ 공유자료/         doc_id 대조표, 메타데이터 입력 파일
├─ parsed/           중간 결과 (자동 생성)
└─ 파싱_최종본/      최종 결과 (자동 생성)
```

## 실행

```bash
python -I -X utf8 src/parsers/run_all.py <데이터 폴더> [RapidOCR 폴더]
```

```
본문 추출 → 머리말·꼬리말 제거 → (OCR) → 표 추출 → HWP 원본 기준 보정 → 검증 → 검수용 md → 최종본
```

- HWP 원본 기준 보정은 Windows·한컴오피스가 있어야 함
- 고친 오류의 회귀 시험 파일은 원문이 들어 있어 저장소에 올리지 않음 (없으면 그 단계를 건너뜀)
- 결과: `파싱_최종본/rfp_parsed_final.jsonl` (1줄 = 1쪽: `doc_id`, `doc`, `page`, `text`, `tables`)

## 노트북 실행 순서

`01 → 02 → 03`. 위 데이터 폴더의 비공개 입력이 있어야 하며, 저장소에는 없습니다.

| 노트북 | 필요한 것 | 만드는 것 |
|---|---|---|
| `01_hwp_direct_extraction.ipynb` | HWP 원본, `data_list.csv` | `data/processed/hwp_direct.jsonl` |
| `02_pdf_direct_extraction.ipynb` | PDF, 원본, `변환검사표.csv`, `공유자료/doc_id_대조표.csv`, OCR 폴더 | `data/raw/notebooks/중간결과/02_pdf/` |
| `03_hwp_pdf_comparison.ipynb` | 01·02의 결과, `파싱_최종본/` | 비교 수치와 요약 |

- OCR 폴더: 환경 변수 `RAPIDOCR_LIB`에 `rapidocr` 패키지가 들어 있는 폴더를 지정 (그 안의 `rapidocr/models/`에 `korean_PP-OCRv5_rec_mobile.onnx`가 있어야 함)
- `01` 노트북은 팀원이 작성한 HWP 직접 추출 노트북이고, 데이터 파트가 저장소에 함께 올렸습니다

## 본체 노트북(`parsing_step_by_step.ipynb`) 실행

저장된 결과를 읽기만 하며 추출을 다시 돌리지 않습니다. 입력은 팀이 승인한 방법으로 받아 `data/raw/`(Git 제외)에 두며, 저장소에는 없습니다.

생성 순서는 `파서 실행(run_all.py)` → `02` → `03` → `표_HTML_결과_확인.ipynb` → 본체입니다. `변환검사표.csv`는 HWP→PDF 변환 단계의 별도 산출물이고, `parsed/`의 추출 직후 파일(`pages.jsonl`, `tables.jsonl`)은 OCR·HWP 보정 전 판본입니다(최종본과 판본이 다름).

| 입력(`data/raw/` 기준) | 만드는 곳 |
|---|---|
| `파싱_최종본/rfp_parsed_final.jsonl` | 파서 실행 마지막 단계 |
| `parsed/pages.jsonl`, `tables.jsonl`, `추출요약.csv` | 파서: 본문·표 추출 직후 |
| `parsed/정제_삭제상세.csv`, `OCR_적용쪽.csv`, `OCR_그림쪽.csv`, `표검증.*`, `스키마검증.md` | 파서: 정제·OCR·검증 |
| `변환검사표.csv` | HWP→PDF 변환 단계 |
| `notebooks/중간결과/02_pdf/결과/02_문서별_집계.csv` | 노트북 02 |
| `notebooks/중간결과/03_비교/*.csv` | 노트북 03 |
| `notebooks/중간결과/표본대조/표본_판정.csv` | 표_HTML_결과_확인 노트북 |
| `공유자료/최종/검수표_쪽단위.csv`, `검증_결과.md` | 검수 기록(로컬) |
| `PDF/` | 비교 셀이 PDF 기본 추출을 직접 읽음 |

첫 셀들이 입력의 단계, 수정 시각, sha256과 없는 파일을 한 번에 표시합니다. 입력 판본이 바뀌면 본문의 고정 값 검사(assert)가 멈추며, 이는 같은 판본에서 숫자가 달라졌는지 보는 회귀 검사입니다. 새 판본의 값은 검사 값을 갱신한 뒤 해석을 다시 읽어야 합니다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `extract_pdf.py`, `build_tables_html.py`, `glyphs.py`, `glyph_shape.py` | 본문·표 추출, 병합 칸 복원, 특수 글자 처리 |
| `clean_pages.py` | 반복 머리말·꼬리말 제거 |
| `ocr_empty_pages.py`, `ocr_figures.py` | 글자 없는 쪽·그림 OCR |
| `hwp_reference.py`, `restore_spacing.py`, `split_rows.py` | HWP 원본 기준 보정 |
| `validate_schema.py`, `validate_tables.py`, `verify_all.py` | 점검 |
| `build_metadata.py`, `apply_team_decisions.py` | 공고 메타데이터 추출(규칙 기반), 팀 결정 반영 |
| `audit_graphics.py` | 그림 속 글자 OCR 대상 쪽 찾기 |
| `build_final.py`, `export_review_md.py`, `make_doc_ids.py` | 결과 묶기, 검수용 파일, 문서 번호 |

## 함께 있는 것

- 단계별 노트북: [`notebooks/parsing_step_by_step.ipynb`](../../notebooks/parsing_step_by_step.ipynb) (실행 출력에 원문이 담기므로 커밋 전 삭제)
- 청킹 노트북: [`notebooks/chunking_step_by_step.ipynb`](../../notebooks/청킹_단계별.ipynb) (기준·구조 기반 청킹을 한 문서씩 실행하고 두 방식을 비교, 입력은 `data/raw`)
- 설계 문서: [`docs/data/`](../../docs/data/)
- 파싱·검증 보고서: [`docs/parsing/parsing_validation_report.md`](../../docs/parsing/parsing_validation_report.md)
- 비교·청킹·대조 코드: `src/compare/`, `src/chunking/`, `src/review/` (`<데이터 폴더>`는 위와 같음)
- 노트북: `notebooks/01_hwp_direct_extraction.ipynb`, `02_pdf_direct_extraction.ipynb`, `03_hwp_pdf_comparison.ipynb` (출력 삭제본)

## 알려진 한계

- 모든 쪽을 사람이 확인하지 않았으므로 정확도를 수치로 말하지 않음
- 검수 판정은 AI가 했고 팀원 확인 전
- PyMuPDF는 AGPL-3.0 또는 상용 라이선스
