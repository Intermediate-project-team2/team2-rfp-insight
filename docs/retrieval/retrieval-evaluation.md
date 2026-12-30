# 3. 검색 성능 평가

[임베딩과 저장](embedding-indexing.md) · [검색 흐름](retrieval.md) · [Child MMR 적용 전후 비교](mmr.md#적용-전후-비교)

질문셋 50문항(기본 V0, `--question-set V1`로 변경) 중 단순 사실(F), 단일 문서(S), 복수 문서(M) 각 10문항에서 **상위 4개 청크가 필수 근거를 얼마나 찾았는지** 측정한다. 정보 부재(N)와 대화형(C)은 이번 집계에서 제외한다.

## 입력과 실행

[구조 청크](embedding-indexing.md)와 함께 고른 질문셋의 파일을 준비한다.

- V0: [v0_questions_50.json](../../data/evaluation/v0/v0_questions_50.json)과 같은 폴더의 [v0_retrieval_labels.json](../../data/evaluation/v0/v0_retrieval_labels.json), `v0_questions_50.sha256`이 필요하다. 모두 저장소에 있다. 라벨을 만든 기준은 [V0 설명](../../data/evaluation/v0/README.md#검색-라벨)에 있다. 필터가 없어 필터 검색은 하지 않는다.
- V1: [v1_questions_50.json](../../data/evaluation/v1/v1_questions_50.json)과 같은 폴더의 `v1_retrieval_labels.json`, `v1_questions_50.sha256`이 필요하다. `v1_retrieval_labels.json`과 `v1_questions_50.sha256`은 같은 버전으로 별도 전달받는다. 각각 검색 라벨과 질문 파일 검증에 사용한다.

프로젝트 루트에서 아래 명령 중 하나를 실행한다. 먼저 [색인 CLI](embedding-indexing.md)로 같은 모델과 구조 청크를 색인한다. 평가 실행기는 기존 색인을 HTTP로 열며 새로 만들지 않는다.

설정 파일에 `[parent_child]`가 있으면 [근거 지표만 잰다](#parent-child-검색의-평가).

```bash
# 로컬 임베딩으로 실행 흐름 확인 → {RFP_DATA_DIR}/runs/_demo/
python -m evaluation.retrieval.experiment

# 실제 성능 측정 · OPENAI_API_KEY 필요, 유료 → {RFP_DATA_DIR}/runs/03-chunk-structure-v3/retrieval/
RFP_CONFIG_FILE=configs/03-chunk-structure-v3.toml python -m evaluation.retrieval.experiment --openai

# 설정 파일의 [embedding] provider(openai 또는 local)로 측정
RFP_CONFIG_FILE=configs/03-chunk-structure-v3.toml python -m evaluation.retrieval.experiment --configs-provider
```

기본 질문셋은 V0다. V1로 측정하려면 `--question-set V1`을 붙인다. 문항과 근거가 다르므로 **V0와 V1의 점수를 서로 비교하지 않는다.** 어떤 질문셋이었는지는 `config.json`의 `question_set`에 남는다. 실험 하나의 `retrieval/`에는 질문셋 하나의 결과만 있으므로, 다른 질문셋으로도 재려면 `--output`으로 폴더를 따로 준다.

실험 이름은 `RFP_CONFIG_FILE`이 가리키는 실험설정 파일 이름이다. 같은 실험의 결과가 이미 있거나, 실험설정 파일이 처음 실행 때 복사해 둔 `setting.toml`과 다르면 시작하지 않는다. 결과 폴더 규칙은 [evaluation/README.md](../../evaluation/README.md), 이름 규칙은 [experiment-naming.md](../experiment-naming.md)를 따른다.

서비스 K는 `RFP_CONFIG_FILE`로 선택한 TOML의 `retrieval.top_k`다. 기본 설정은 4다. 평가 K는 서비스 K를 따르며, `--k 4 5`를 추가하면 서비스 K 기록은 유지하고 같은 색인에서 4와 5를 비교한다.

`RFP_DATA_DIR` 아래에서 TOML의 `[chunking] path`에 적은 청크 파일과 `evaluation/v0/`(또는 `v1/`)을 읽는다. 색인은 전체 문서로 만든 것을 쓰고, V0는 그중 문서 10건에서만 찾는다(`evaluation/corpus.py`). 검색한 범위는 `config.json`의 `search_doc_ids`에 남는다. 청크 파일은 명령줄 옵션으로 바꿀 수 없고, 다른 파일을 평가하려면 `path`를 바꾼 새 번호의 실험설정을 만든다.

## 메타데이터 필터 평가 기준

[베이스라인](../../configs/01-baseline.toml)은 `retrieval.metadata_similarity_threshold = 1.0`을 사용한다. 기관명·사업명을 정규화한 뒤 필터 문자열이 해당 필드에 포함되면 일치로 판정한다. 예를 들어 `서울`은 `서울시청`과 일치하지만 `서울시장`은 `서울시청`과 일치하지 않는다. 이 기준은 전체 검색이나 벡터 유사도 점수에 영향을 주지 않는다.

Advanced RAG 실험에서는 같은 색인과 K를 유지하고 임계값을 0.75 등으로 낮춰 유사한 표기까지 허용했을 때 필터 검색의 근거 Recall과 오탐 사례가 어떻게 달라지는지 비교한다. 실행별 적용값은 `config.json`의 `metadata_similarity_threshold`에서 확인한다.

## 검색 라벨 필드

질문과 라벨을 `qid`로 연결한다. V0와 V1의 라벨 형식은 같다. 아래 필드는 라벨의 `retrieval` 객체 안에 있다.

| 필드 | 용도 |
|---|---|
| `evaluation_mode` | 원본 `category`는 질문 유형이다. 이 필드는 일반·복수 문서·대화형·정보 부재·검색 불필요 중 평가 방식을 표시한다. |
| `relevant_doc_ids` | 문서 검색 성공 여부를 판정할 정답 문서 ID 목록 |
| `evidence_groups` | 답변에 필요한 사실별 인용 묶음. 각 그룹의 `group_id`와 `description`으로 근거를 구분한다. |
| `filters` | 검색 범위를 좁힐 기관명, 사업명 또는 문서 ID |
| `filter_source` | 사용자·질문·대화 이력·정답 중 필터의 출처. 정답에서 얻은 조건은 진단용으로만 쓴다. |
| `standalone_question` | 후속 질문을 독립적인 문장으로 바꾼 값. 향후 대화형 검색 비교에 사용한다. |
| `retrieval_tags` | 표, 숫자, 페이지 경계 등 실패 유형별 분석을 위한 태그 |

그룹의 `evidence_indices`는 원본 질문의 `evidence` 배열을 0부터 참조한다. 예를 들어 `[0, 1]`에서 `match_type`이 `any`이면 두 인용 중 하나, `all`이면 둘 다 찾아야 해당 근거를 확보한 것으로 센다.

## 평가 흐름과 관련 파일

```text
질문 + 라벨 → dataset.py에서 qid로 연결 ─┐
구조 청크 → experiment.py에서 색인 검증 ─┴→ evaluate.py에서 문항별 검색
                                              ├─ 상위 K개 → 원본 청크 조회 → 근거 대조
                                              └─ 후보 50개 → 고유 문서 순위 계산
                                                           ↓
                                             지표 집계 → 결과 저장 및 실패 분석
```

1. [dataset.py](../../evaluation/retrieval/dataset.py)가 질문 해시와 라벨을 검사한다. [experiment.py](../../evaluation/retrieval/experiment.py)가 기존 색인의 원본 해시, 모델과 저장 건수를 검증한다.
2. [evaluate.py](../../evaluation/retrieval/evaluate.py)와 [baseline.py](../../evaluation/retrieval/baseline.py)가 전체 검색과 필터 검색을 구분한다. 근거 평가용 상위 4개와 문서 순위용 후보 50개를 별도로 검색한다.
3. [chunk_lookup.py](../../evaluation/retrieval/chunk_lookup.py)가 원본 청크를 찾고 [matching.py](../../evaluation/retrieval/matching.py)가 문서·페이지·본문을 인용과 대조한다. V0 인용은 PDF에서 옮겨 적은 글자라서, 청크의 표 구분선·`<br>`·HTML 문자 차이는 무시하고 비교한다.
4. [scoring.py](../../evaluation/retrieval/scoring.py)가 문항별 점수를 계산하고 [analysis.py](../../evaluation/retrieval/analysis.py)가 비교표와 실패 목록을 만든다.

| 지표 모듈 | 담당 기능 |
|---|---|
| [metrics/evidence.py](../../evaluation/retrieval/metrics/evidence.py) | 근거 Recall, Hit, 첫 근거 순위의 역수(RR)를 계산한다. 문항별 RR의 평균이 MRR이다. |
| [metrics/document.py](../../evaluation/retrieval/metrics/document.py) | 고유 문서 상위 K개에 정답 문서가 있는지 판정한다. |
| [metrics/latency.py](../../evaluation/retrieval/metrics/latency.py) | 검색 시간을 측정하고 평균, P50, P95를 집계한다. |

서비스 검색과 문서 후보 검색을 순차적으로 실행하며, 각 검색에서 [ChromaRetriever.retrieve()](../../src/retrieval/chroma_retriever.py)를 호출한다. 검색 소요 시간은 세 단계로 나누어 측정한다.

- `filter` — 검색 조건에 따라 대상 문서 ID 목록을 결정한다.
- `embedding_and_search` — 질문을 임베딩하고 벡터 검색을 수행한 뒤 결과를 `RetrievedChunk`로 변환한다.
- `formatting` — 서비스 검색 결과에 출처를 추가한다.

이전 구현에서는 `RetrievedChunk` 변환 시간을 `formatting`에 포함했다. 현재는 `embedding_and_search`에 포함하므로 버전 간 단계별 소요 시간을 비교할 때 이 차이를 고려해야 한다.

## parent-child 검색의 평가

설정 파일에 `[parent_child]`가 있으면 [parent-child 검색](retrieval.md#parent-child-검색)이 돌려준 parent 상위 K개를 parent 청크 파일로 채점한다. **근거 지표만 재고 문서 지표는 비워 둔다.** parent-child 검색은 child `candidate_k`개에서 나온 parent만 돌려주므로, 청크 50개로 잰 다른 실험의 문서 순위와 조건이 다르다. parent-child 조건을 비교한 실험(`feat/chunking-experiment-b`의 `notebooks/04-chunk-pc-run-all.ipynb`)도 같은 방식으로 쟀다.

- `comparison.csv`의 `document_hit_at_1`, `document_hit_at_5`는 빈칸이고 `document_count`는 0이다. `records.jsonl`의 `document_candidates`와 `document_ranks`, `config.json`의 `document_candidates`는 `null`이다.
- `failures.csv`에 `정답 문서 미검색@5`가 나오지 않는다. 정답 문서가 상위 K개에 없으면 모두 `서비스 K 내 정답 문서 누락`이다.
- `config.json`의 `parent_child`에 parent 파일의 경로와 해시, `candidate_k`가 남는다. 쓰지 않은 실험은 `null`이다.
- `--k`는 `candidate_k` 이하여야 한다.

## 결과 읽기

`{RFP_DATA_DIR}/runs/{실험 이름}/retrieval/`에서 **`comparison.csv`** 를 먼저 확인한다. 아래는 2026-12-20에 **V1** 전체 검색 30문항으로 잰 기존 측정값이다. V0 점수와 비교하지 않는다.

| 지표 | 의미 | 결과 |
|---|---|---:|
| Evidence Recall@4 | 질문별 필수 근거 확보 비율의 평균 | 63.67% |
| Evidence Hit Rate@4 | 근거를 하나 이상 찾은 질문 비율 | 73.33% |
| Evidence MRR@4 | 첫 근거 확보 순위 역수의 평균 | 0.5306 |
| Document Hit Rate@1 / @5 | 고유 문서 상위 1개 / 5개에 정답 문서가 포함된 비율 | 96.67% / 100% |
| 검색 지연 시간 | 평균 / P50 / P95 (ms) | 322.61 / 301.83 / 447.26 |

문서 지표는 서비스 성능이 아니라 검색이 맞는 공고를 가리키는지 보는 진단용이다. K가 청크가 아닌 고유 공고 수라서, 서비스의 `top_k`와 상관없이 청크 50개를 찾아 센다.

실패 사례는 `failures.csv`, 문항별 검색 기록은 `records.jsonl`, 실제 사용한 모델명·메타데이터 유사도 기준·입력 해시·색인 건수·실험설정 파일 지문(`setting_sha256`)은 `config.json`에서 확인한다. 2026-12-22 이전 결과는 저장소 안 `evaluation/results/`에 있다.

## 평가 테스트

[tests/evaluation/](../../tests/evaluation/)에서 데이터셋 로딩, 원본 조회, 근거 매칭, 지표 계산과 실험 실행을 검증한다. 아래 명령은 평가 전용 테스트 설정을 사용한다. 로컬 V1 라벨이 없으면 해당 라벨을 확인하는 테스트는 건너뛴다.

```bash
python -m pytest -q --confcutdir=tests/evaluation tests/evaluation
```
