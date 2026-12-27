# RFP 파싱

HWP·PDF 공고문에서 글과 표를 뽑는 코드입니다. 버전마다 폴더가 따로 있습니다.

| | [`v1/`](v1/README.md) | [`v1_trim/`](v1_trim/README.md) |
|---|---|---|
| 쓰임 | 기준 파싱. 지금 청킹과 서버가 이 결과를 씀 | 실험용. 검색 점수를 재고 쓸지 정함 |
| 입력 | 한컴 PDF(한글 프로그램으로 만든 PDF)를 읽고 HWP 원본으로 보정함 | V1의 결과와 HWP 원본 |
| 하는 일 | 쪽마다 글과 표를 뽑음 | 목차와 빈칸 서식을 빼고, 일정표를 `작업 \| 기간`으로 바꾸고, 줄마다 HWP의 몇 번 표인지 적음([V1과 비교](../../notebooks/v1_trim_changes.ipynb)) |
| 쪽번호 | 한컴 PDF의 쪽 | V1과 같음 |
| 결과 | 1줄 = 1쪽인 `rfp_parsed_final.jsonl` | 같은 형식에 `line_tables`를 더함 |
| 실행 | `python -X utf8 src/pipelines/run_pipeline.py --reparse` | `python -X utf8 -m src.parsers.v1_trim` |
| 결과 폴더 | `data/parsed/final/` | `data/parsed/v1-trim/`. 그림의 글을 새로 읽은 것은 `data/parsed/v1-trim-ocr/` |

`data_paths.py`는 데이터 폴더 안의 폴더·파일 이름표입니다. 두 버전과 청킹, 실행기가 함께 읽어서 버전 폴더 밖에 둡니다.
