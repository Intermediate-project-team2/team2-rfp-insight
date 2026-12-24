# 파이프라인 실행

`run_pipeline.py` 하나로 파싱(선택)과 청킹을 돌립니다. 단계가 실패하면 거기서 멈추고 종료 코드 1입니다.

```bash
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더>             # 파싱 최종본 → 청크 2종 → 전수 검사 → 특수기호 후처리
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse   # 원본 HWP·PDF 부터 전부 (약 1시간)
```

`structure_chunks_cleaned.jsonl`의 `embedding_text`는 아직 색인에 쓰지 않습니다. 색인은 `structure_chunks.jsonl`의 `text`를 읽습니다.

검색 색인·검색 실행 코드는 `rag/build_index.py`, `rag/search.py`입니다.
