# 파이프라인 실행

`run_pipeline.py` 하나로 파싱(선택)과 청킹을 돌립니다. 단계가 실패하면 거기서 멈추고 종료 코드 1입니다.

```bash
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더>             # 파싱 최종본 → 청크 2종 → 전수 검사 → 특수기호 후처리
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse   # 원본 HWP·PDF 부터 전부 (약 1시간)
```

## 데이터 폴더에 필요한 입력

| 실행 | 입력 |
|---|---|
| 기본 | `파싱_최종본/rfp_parsed_final.jsonl`, `공유자료/최종/메타데이터_98건.csv` |
| `--reparse` | `PDF/`, `원본/`, `문서목록_메타데이터.csv`, 아래 보조 파일 3개 |

`--reparse` 보조 파일(`공유자료/`). 손으로 작성·확인한 값이며 저장소에는 없습니다. 하나라도 없으면 시작할 때 멈춥니다.

| 파일 | 내용 |
|---|---|
| `키워드_100건.csv` | 문서별 분류·키워드·분야·기술 태그 |
| `g2b_값.csv` | 나라장터 공고 조회 값. 문서에서 읽은 값은 덮지 않습니다 |
| `교정_값.csv` | 원문을 읽고 고친 값. 사업명을 고친 행(R006, R011, R014, R085, R086 등)이 들어 있는 판을 씁니다 |

`structure_chunks_cleaned.jsonl`의 `embedding_text`는 아직 색인에 쓰지 않습니다. 색인은 `structure_chunks.jsonl`의 `text`를 읽습니다.

검색 색인·검색 실행 코드는 `rag/build_index.py`, `rag/search.py`입니다.
