# 데이터 파트: RFP 파싱

HWP·PDF 공고문에서 쪽별 본문과 HTML 표를 뽑고, 형식을 검사하는 코드입니다.

원본 문서와 추출 결과는 공개 저장소에 올리지 않습니다.

## 필요한 것

- `pip install -r requirements-data.txt` (노트북을 실행하려면 `requirements-dev.txt`)
- 윈도우·리눅스에서 같이 돈다. HWP → PDF 변환은 들어 있지 않으므로 `data/raw/PDF/`에 변환한 PDF가 있어야 함

## 데이터 폴더

데이터는 모두 데이터 폴더의 `data/` 아래에 둡니다. 데이터 폴더는 실행기의 `--root`이고, 생략하면 저장소 루트입니다. 놓는 곳은 세 군데입니다.

```
<데이터 폴더>/data/
├─ raw/          입력. 사람이 둔다
│  ├─ originals/    HWP·PDF 원본
│  ├─ PDF/          변환한 PDF (서버도 여기서 읽는다)
│  └─ *.csv         문서 목록 document_list.csv. 있으면 쓰는 keywords_100.csv, g2b_values.csv, corrections.csv
├─ parsed/       파싱의 중간 결과와 기록. 자동 생성되고, 지워도 다시 만들어진다
└─ processed/    결과. 다음 단계가 읽는다
   ├─ parsed_final/   파싱 최종본 (rfp_parsed_final.jsonl 과 근거 파일)
   ├─ *.csv, *.xlsx   문서 번호 doc_ids.csv, 메타데이터 metadata_98, metadata_100, metadata_draft
   └─ *.jsonl         청크
```

2026-12-26 이전에는 폴더·파일 이름이 한글이었습니다. 옛 이름으로 받은 자료는 아래 표대로 옮깁니다. 내용은 그대로이고 이름만 다릅니다.

| 옛 이름 | 지금 이름 |
|---|---|
| `원본/` | `data/raw/originals/` |
| `PDF/` | `data/raw/PDF/` |
| `문서목록_메타데이터.csv` | `data/raw/document_list.csv` |
| `parsed/` | `data/parsed/` |
| `공유자료/doc_id_대조표.csv` | `data/processed/doc_ids.csv` |
| `공유자료/키워드_100건.csv`, `g2b_값.csv`, `교정_값.csv` | `data/raw/keywords_100.csv`, `g2b_values.csv`, `corrections.csv` |
| `공유자료/메타데이터_100건.csv` | `data/processed/metadata_draft.csv` |
| `공유자료/최종/메타데이터_98건.csv`, `메타데이터_100건.csv` (`.xlsx` 포함) | `data/processed/metadata_98.csv`, `metadata_100.csv` |
| `파싱_최종본/` | `data/processed/parsed_final/` |
| `추출요약.csv`, `추출실패.csv` | `extract_summary.csv`, `extract_failures.csv` |
| `정제_제거줄.csv`, `정제_삭제상세.csv` | `removed_lines.csv`, `removed_lines_detail.csv` |
| `OCR_적용쪽.csv`, `OCR_그림쪽.csv`, `그림도형쪽_목록.csv` | `ocr_pages.csv`, `ocr_figure_pages.csv`, `graphic_pages.csv` |
| `띄어쓰기_복원.csv`, `원본_칸배치.csv` | `spacing_restored.csv`, `hwp_cell_layout.csv` |
| `스키마검증.md`, `스키마_실패.csv` | `schema_validation.md`, `schema_failures.csv` |

## 실행

```bash
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse
```

```
본문 추출 → 머리말·꼬리말 제거 → OCR → 표 추출 → 그림 OCR → HWP 원본 기준 보정 → 형식 검사 → 최종본 → 메타데이터 → 청킹
```

- 결과: `data/processed/parsed_final/rfp_parsed_final.jsonl` (1줄 = 1쪽: `doc_id`, `doc`, `page`, `text`, `tables`)
- OCR은 설치된 `rapidocr`를 씀. 다른 폴더의 것을 쓰려면 `--ocr-lib <폴더>`
- `--ocr-min-chars <수>`: 글자가 이보다 적은 쪽에 OCR을 씀. 생략하면 30
- `--final-dir <폴더>`: 파싱 최종본을 다른 폴더에 씀. 기준 최종본을 덮어쓰지 않고 파싱을 다시 해 볼 때 씀. 메타데이터와 청킹은 기준 최종본만 읽으므로 이 값을 주면 최종본까지만 만들고 멈춤

## 노트북

전체 흐름(파싱 → 청킹 → 검증)은 [`notebooks/pipeline/pipeline_end_to_end.ipynb`](../../notebooks/pipeline/pipeline_end_to_end.ipynb) 하나에서 봅니다. 실행 방법은 노트북 0절에 있습니다.

## 파일


## 함께 있는 것

- 파싱·검증 보고서: [`docs/parsing/parsing_validation_report.md`](../../docs/parsing/parsing_validation_report.md)
- 청킹 코드: `src/chunking/` (`<데이터 폴더>`는 위와 같음)

## 알려진 한계

- 모든 쪽을 사람이 확인하지 않았으므로 정확도를 수치로 말하지 않음
- 검수 상태: 팀원 확인 전
- PyMuPDF는 AGPL-3.0 또는 상용 라이선스
