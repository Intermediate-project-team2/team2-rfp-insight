# 데이터 파트: RFP 파싱

HWP·PDF 공고문에서 쪽별 본문과 HTML 표를 뽑고, 형식과 원본 일치를 점검하는 코드입니다.

원본 문서와 추출 결과는 공개 저장소에 올리지 않습니다.

## 필요한 것

- `pip install -r requirements.txt`
- HWP 변환·대조(`hwp_to_pdf.py`, `ole.py`, `hwp_reference.py`)는 Windows와 한컴오피스 환경 전용
- OCR 단계는 RapidOCR이 설치된 폴더 경로를 인수로 받음 (생략하면 OCR을 건너뜀)

## 데이터 폴더

```
data/raw/            <- <데이터 폴더> (Git 제외)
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

- 단계별 노트북: [`notebooks/파싱_단계별.ipynb`](../../notebooks/파싱_단계별.ipynb) (실행 출력에 원문이 담기므로 커밋 전 삭제)
- 설계 문서: [`docs/data/`](../../docs/data/)
- 파싱·검증 보고서: [`docs/data/RFP_파싱_검증_보고서.md`](../../docs/data/RFP_파싱_검증_보고서.md)
- 비교·청킹·대조 코드: `src/compare/`, `src/chunking/`, `src/review/` (`<데이터 폴더>`는 위와 같음)
- 노트북: `notebooks/01_hwp_direct_extraction.ipynb`, `02_pdf_direct_extraction.ipynb`, `03_hwp_pdf_comparison.ipynb` (출력 삭제본)

## 알려진 한계

- 모든 쪽을 사람이 확인하지 않았으므로 정확도를 수치로 말하지 않음
- 검수 판정은 AI가 했고 팀원 확인 전
- PyMuPDF는 AGPL-3.0 또는 상용 라이선스
