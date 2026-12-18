# 파이프라인 실행과 개선 이력

파싱 → 파싱 검증 → 메타데이터 검증 → 청킹(기준·구조 기반) → 청킹 검증 → 이상 사례 추적 → 개선 이력 점검을 순서대로 돌리는 코드입니다. 이미 있는 실행 코드(`parsing/run_all.py`와 검증 코드, `chunking/run_chunking.py`)를 그대로 부르며 다시 구현하지 않습니다.

| 파일 | 하는 일 |
|---|---|
| `run_pipeline.py` | 진입점. 단계별 입출력 경로·시작 시각·소요 시간·건수·오류 수를 `improvement/runs/`에 JSON과 표로 남기고, 실패하면 어느 단계(원인 단계)인지 알리고 멈춤 |
| `trace_anomalies.py` | 청킹 검증이 남긴 결과에서 이상 사례 건수를 다시 재서 `improvement/anomaly_measures.json`, `anomaly_trace.md`를 만듦 |
| `check_history.py` | `improvement/improvement_log.csv`의 수정 후 실측값이 지금 잰 값과 같은지 점검 |
| `draw_flow.py` | 피드백 루프 흐름도 PNG |

```bash
python -I -X utf8 src/pipeline/run_pipeline.py                        # 저장된 파싱 결과를 읽고 검증·청킹·점검 (기본)
python -I -X utf8 src/pipeline/run_pipeline.py --reparse [OCR 폴더]    # 원본 HWP·PDF 전체 재추출부터 (무거움)
python -I -X utf8 src/pipeline/run_pipeline.py --rebuild-metadata      # 메타데이터를 파싱 결과에서 다시 만든 뒤 검증
python -I -X utf8 src/pipeline/run_pipeline.py --skip-chunking         # 파싱·메타데이터 검증만
python -I -X utf8 src/pipeline/run_pipeline.py --root <데이터 폴더>     # 코드 폴더와 데이터 폴더가 다를 때
```

원문이 든 입력·결과 폴더는 저장소에 올리지 않습니다. 실행 기록에는 상대 경로·건수·오류 수만 있습니다.
