# RFP 파싱

HWP·PDF 공고문에서 글과 표를 뽑는 코드입니다. 버전마다 폴더가 따로 있습니다.

| | [`v1/`](v1/README.md) | [`v2/`](v2/README.md) |
|---|---|---|
| 쓰임 | 기준 파싱. 지금 청킹과 서버가 이 결과를 씀 | 새 파싱. 아직 청킹에 연결하지 않음 |
| HWP | 한컴 PDF(한글 프로그램으로 만든 PDF)를 읽고 HWP 원본으로 보정함 | rhwp로 HWP를 바로 읽음 |
| HWP를 여는 도구 | olefile. 글과 표만 꺼내 보정의 기준으로 씀 | rhwp. 글, 표, 그림, 쪽을 모두 얻음([비교](../../notebooks/parsing_v2_evidence.ipynb) 4장) |
| 결과 | 1줄 = 1쪽인 `rfp_parsed_final.jsonl` | 문서마다 블록 목록인 JSON과 마크다운 |
| 실행 | `python -X utf8 src/pipelines/run_pipeline.py --reparse` | `python -X utf8 -m src.parsers.v2` |
| 결과 폴더 | `data/parsed/final/` | `data/parsed/v2/` |

`data_paths.py`는 데이터 폴더 안의 폴더·파일 이름표입니다. 두 버전과 청킹, 실행기가 함께 읽어서 버전 폴더 밖에 둡니다.

실행기(`run_pipeline.py`)의 `--parse-version`은 V1을 바꿔 볼 때 쓰는 이름입니다. V2를 돌리는 옵션이 아니므로 `v2`라는 이름을 주지 않습니다. 그 자리는 V2 결과 폴더입니다.
