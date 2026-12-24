# 구조 기반 청킹 실험 구현 로드맵

목표는 동일한 문서와 질문에서 Structure V2의 분할기, 요구사항 상한, 오버랩만 바꿔 검색 및 답변 품질과 비용을 비교하는 것이다. [실험 가이드](docs/chunking/experiment_implementation.md)를 따르되 생성 평가까지 연결하고 Parent-Child는 노트북 주석으로 남긴다.

## 역할 분담

- TOML에서 실험 조건을 선택한다. 기존 baseline의 임베딩·LLM·필터 설정을 상속하고 최종 설정을 저장한다.
- src에서 구조 경계, 분할, 오버랩, 품질 검사 및 실행을 관리한다. 기존 임베딩 입력 변환과 Chroma 색인 코드를 재사용한다.
- evaluation에서 기존 근거 평가와 생성 채점을 사용하고 조건별 결과를 비교한다.
- 노트북에서 조건 선택, 청크 확인, 비용 검토, 단계별 실행과 시각화를 진행한다. 팀원은 동일한 커밋과 입력으로 각자 그룹을 실행한다.

## 실험 순서

1. 기존 E0의 본문·경계·spans를 보존한다. 본문과 표는 1000자, 요구사항은 A 1800자 또는 B 1000자로 설정한다.
2. 각 그룹에서 기존 분할기 O와 재귀 분할기 R에 0·10·20·30%를 적용한다. A-O00은 E0로만 관리한다. 필수 헤더와 구조 경계, 표 행 보존을 우선한다.
3. API 호출 없이 16조건을 검사한다. 원문 누락, 길이, 실제 겹침, 토큰과 예상 비용을 확인하고 오류가 있으면 색인을 중단한다.
4. 승인 후 실행별 chunks.jsonl과 독립 컬렉션을 연결한다. 기존 공유 색인을 유지하고 색인과 원문 평가에 같은 파일을 사용한다.
5. V1 F·S·M의 동일 문항으로 Evidence Recall/Hit/MRR@4와 반환 토큰을 비교한다. 그룹별 8조건이 모두 완료되면 Recall 내림차순, 색인 토큰 오름차순, ID 오름차순으로 선정한다.
6. E0와 그룹 승자부터 서비스 검색 결과의 순서와 본문을 복원하여 답변을 생성하고 기존 평가기로 채점한다. 필요하면 16조건으로 확대한다.
7. 실행별 설정, 입력 해시, 품질, 검색·생성 결과를 보존하고 노트북에서 비교한다. 원문과 색인, 민감한 결과는 커밋하지 않는다.

## 실행 방법

[전용 노트북](notebooks/chunking/structure_v2_experiments.ipynb)에서 SOURCE에 파싱 데이터 루트, GROUP에 A 또는 B, FIRST_NUMBER에 팀에서 확인한 연속 번호 8개의 시작값을 지정한다. 원본 노트북은 별도로 보존한다. 기본적으로 실행 목록이 비어 있다. 노트북은 Jupyter 이벤트 루프와 독립된 프로세스로 아래 CLI를 실행한다.

[조건표](configs/experiments/chunking/matrix.toml)는 서버용 설정과 별도로 읽는다. 서버의 엄격한 TOML 검증을 유지하기 위해 RFP_CONFIG_FILE에는 configs/01-baseline.toml을 사용한다. 공통 설정은 본문과 표 1000자, full 검색 K=4, 임베딩 text-embedding-3-small이다. 각 조건의 분할기와 오버랩은 조건표에서 읽고 ID와 대조한다. 비용은 검증된 USD 단가와 기준일을 함께 입력할 때만 계산한다.

아래 번호 31은 사용 예시다. 팀의 configs와 공유 runs에서 사용하지 않은 번호를 확인한다. 같은 번호와 ID의 dry-run 결과를 덮어쓰지 않는다. 재실행은 새 번호를 쓴다.

```bash
python -m src.pipelines.chunking_experiment validate
python -m src.pipelines.chunking_experiment dry-run --id A-R20 --number 31 --root /path/to/source
```

입력 루트에는 파싱_최종본/rfp_parsed_final.jsonl과 공유자료/최종/메타데이터_98건.csv가 있어야 한다. 기본 판정은 docs/chunking/boundary_overrides.csv를 사용한다. 검색 및 생성용 V1 질문, 체크섬, 검색 라벨은 RFP_DATA_DIR/evaluation/v1에 둔다. 청킹 dry-run은 외부 모델이나 Chroma를 사용하지 않는다. tiktoken 캐시가 비어 있으면 최초에 사전 다운로드가 필요하다.

품질, 토큰 수와 비용 검토 후 승인된 조건에 한해 다음 단계를 실행한다. index와 direct는 실제 임베딩을 호출할 수 있다. generate는 기존 검색 결과를 사용하여 답변을 생성한다. estimate는 채점 비용을 계산하고 score는 실제 채점을 수행한다.

```bash
python -m src.pipelines.chunking_experiment index --id A-R20 --number 31
python -m src.pipelines.chunking_experiment direct --id A-R20 --number 31
python -m src.pipelines.chunking_experiment generate --id A-R20 --number 31
python -m evaluation.generation estimate --run 31-chunk-a-r20
python -m evaluation.generation score --run 31-chunk-a-r20
```

그룹 선정은 노트북의 SAVE_SELECTION 또는 CLI의 select --group A --runs 뒤에 8개 실행 이름과 --output 결과경로를 지정한다. 실행별 RFP_DATA_DIR/runs/31-chunk-a-r20 안에 setting.toml, resolved_config.toml, chunks.jsonl, manifest.json, quality.json, retrieval, metrics.json, generation이 단계별로 생성된다. 실제 컬렉션명은 실행 접두사에 기존 Chroma 코드가 모델과 입력 해시를 붙인다. 그룹 결과는 summary.json과 selection.json이다.

## 기존 문서와의 호환성 검토

| 검토 문서 | 적용한 사항 |
|---|---|
| API.md | 문서 ID 및 1부터 시작하는 출처 페이지를 유지한다. |
| ARCHITECTURE.md | 서버 설정과 실행 환경을 분리하고 기존 RAG 모듈을 재사용한다. |
| BACKLOG.md | 검색 계약과 점수를 유지하고 임의로 하위 결과를 제거하지 않는다. |
| EXPERIMENT.md | 기준 설정과 입력을 고정하고 실험마다 독립된 결과를 저장한다. |
| development.md | 기존 processed/structure_chunks.jsonl과 공유 Chroma 볼륨을 변경하지 않는다. |
| environment-inspection.md | Python 3.12 환경에서 실행하고 requirements 파일의 해시를 남긴다. |
| experiment-naming.md | 논리 ID와 소문자 실행 이름을 분리한다. 실험 전용 조건표에서 실행별 설정 사본을 생성하며 팀 공용 설정 번호는 미리 점유하지 않는다. |
| generation-baseline.md | 기존 프롬프트와 답변 형식을 유지한다. 청킹 실험에서는 full 검색 결과를 재사용하고 해당 실행의 문항만 채점한다. |
| local-models.md | 로컬 서버 설정은 바꾸지 않는다. 이 실험의 토큰 집계는 기존 소형 임베딩 모델에 맞춰 고정한다. |

## 해석상 주의점

- 재귀 분할은 Python 문자열 인덱스를 유지한다. 이중 줄바꿈, 줄바꿈, HTML 줄바꿈, 마침표와 공백, 공백, 문자 순으로 분할하며 구분자는 앞 조각에 남긴다. 일반 표는 기존 행 정책을 유지한다.
- 실제 겹침은 같은 단위의 인접 조각에서 반복 머리 행과 항목명을 제외한 원문 구간 교집합이다. 표는 행을 통째로 넣을 수 없으면 목표에 미달할 수 있다.
- 기존 평가기의 full 시나리오만 선정과 생성에 쓴다. 필터·진단 결과는 retrieval/k4에 보존한다. 오류나 검토 대기로 근거 점수 분모가 줄어든 조건은 자동 선정하지 않는다.
- 50개 V1 중 기존 F·S·M 후보는 30개다. 실제 분모는 정답 문서 포함 여부에 따라 달라지며 제외 사유와 문항 목록은 retrieval/cohort.json에 기록한다. 전체 V1 점수와 직접 비교하지 않는다.
- Parent-Child는 아직 실행하지 않는다. 실제 청구 토큰은 제공자 응답에서 수집하지 않으므로 미측정으로 둔다.
