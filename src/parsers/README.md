# 데이터 파트: RFP 파싱

HWP·PDF 공고문에서 쪽별 본문과 HTML 표를 뽑고, 형식을 검사하는 코드입니다.

원본 문서와 추출 결과는 공개 저장소에 올리지 않습니다.

## 필요한 것

- `pip install -r requirements-data.txt` (노트북을 실행하려면 `requirements-dev.txt`)
- 윈도우·리눅스에서 같이 돈다. HWP → PDF 변환은 들어 있지 않으므로 `PDF/`가 있어야 함

## 데이터 폴더

```
<데이터 폴더>/       (Git 제외)
├─ 원본/             HWP 원본
├─ PDF/              변환한 PDF
├─ 문서목록_메타데이터.csv
├─ 공유자료/         doc_id 대조표, 메타데이터 입력 파일
├─ parsed/           중간 결과 (자동 생성)
├─ 파싱_최종본/      최종 결과 (자동 생성)
└─ data/processed/   청크 (자동 생성)
```

## 실행

```bash
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse
```

```
본문 추출 → 머리말·꼬리말 제거 → OCR → 표 추출 → 그림 OCR → HWP 원본 기준 보정 → 형식 검사 → 최종본 → 메타데이터 → 청킹
```

- 결과: `파싱_최종본/rfp_parsed_final.jsonl` (1줄 = 1쪽: `doc_id`, `doc`, `page`, `text`, `tables`)
- OCR은 설치된 `rapidocr`를 씀. 다른 폴더의 것을 쓰려면 `--ocr-lib <폴더>`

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
