# 파이프라인 실행과 개선 이력

파싱 → 파싱 검증 → 메타데이터 검증 → 청킹(기준·구조 기반) → 청킹 검증 → 임베딩 입력 전수 검증 → 이상 사례 추적 → 개선 이력 점검을 순서대로 돌리는 코드입니다. 이미 있는 실행 코드(`parsing/run_all.py`와 검증 코드, `chunking/run_chunking.py`)를 그대로 부르며 다시 구현하지 않습니다.

| 파일 | 하는 일 |
|---|---|
| `run_pipeline.py` | 진입점. 단계별 입출력 경로·시작 시각·소요 시간·건수·오류 수를 `improvement/runs/`에 JSON과 표로 남기고, 실패하면 어느 단계(원인 단계)인지 알리고 멈춤 |
| `final_validation.py` | 임베딩 입력 전수 검증(`embedding_check`, 4b단계). 청크↔레코드 id·본문 대조, 쪽(1 이상 정수)·표 ID(같은 문서)·part/n_parts·조각 묶음, 토큰 한도(tiktoken 실측, 없으면 `ESTIMATED`). 이 파일의 다른 함수는 노트북의 보조 검증용이며 API 호출·본문 출력은 없음 |
| `trace_anomalies.py` | 청킹 검증이 남긴 결과에서 이상 사례 건수를 다시 재서 `improvement/anomaly_measures.json`, `anomaly_trace.md`를 만듦 |
| `check_history.py` | `improvement/improvement_log.csv`의 수정 후 실측값이 지금 잰 값과 같은지 점검 |

```bash
python -I -X utf8 src/pipeline/run_pipeline.py                        # 저장된 파싱 결과를 읽고 검증·청킹·점검 (기본 = --mode reproduce)
python -I -X utf8 src/pipeline/run_pipeline.py --reparse [OCR 폴더]    # 원본 HWP·PDF 전체 재추출부터 (무거움)
python -I -X utf8 src/pipeline/run_pipeline.py --mode validate       # 저장된 결과에 스키마·표·품질·참조 검증과 청킹만(고정 건수·해시 대조 6단계 제외, 기록에는 SKIPPED)
python -I -X utf8 src/pipeline/run_pipeline.py --mode full --ocr-lib <OCR 폴더>   # 원본 PDF·HWP부터 전부 다시 만듦(6단계 제외, 원본 전후 해시 확인, 수십 분~1시간)
python -I -X utf8 src/pipeline/run_pipeline.py --rebuild-metadata      # 메타데이터를 파싱 결과에서 다시 만든 뒤 검증
python -I -X utf8 src/pipeline/run_pipeline.py --skip-chunking         # 청킹과 청킹에 기대는 단계(4b·5·6)는 SKIPPED 로 기록하고 건너뜀
python -I -X utf8 src/pipeline/run_pipeline.py --root <데이터 폴더>     # 코드 폴더와 데이터 폴더가 다를 때
```

원문이 든 입력·결과 폴더는 저장소에 올리지 않습니다. 실행 기록에는 상대 경로·건수·오류 수만 있습니다.

종료 코드와 기록 규칙
- 필수 단계가 실패하면 종료 코드 1이고, 실패해도 `improvement/runs/pipeline_run_<시각>_<모드>.json·.md`가 남습니다(같은 초에 두 번 돌려도 덮어쓰지 않음). 하위 프로그램의 전체 출력은 `logs/pipeline_<시각>_<모드>_<이름>.log`, 기록에는 마지막 3줄(줄당 100자, 경로 가림)만 실립니다.
- 하위 프로그램이 종료 코드 0이어도 단계의 기대 산출물 파일이 없거나 비어 있거나 이번 실행에서 갱신되지 않았으면 실패입니다.
- 필수 검증 스크립트가 없으면 실패입니다. 원문이 든 파일이라 이 저장소에 두지 않는 선택 검증(`test_parsed.py`, `test_build_metadata.py`, `audit_metadata.py`)만 기록에 `SKIPPED`로 남기고 실패로 세지 않습니다.
- `--mode full`은 단계 0에서 `PDF`·`원본` 폴더와 그 안의 PDF·HWP 파일 수를 확인합니다(없으면 그 단계가 실패로 기록됨).
