# Child MMR 설정과 검색 평가

[Parent-Child 검색](retrieval.md#child-mmr) · [검색 성능 평가](retrieval-evaluation.md)

MMR(Maximal Marginal Relevance)은 질문과 관련성이 높으면서 이미 고른 청크와 내용이 덜 겹치는 후보를 선택한다. 현재는 **Parent로 묶기 전 Child를 고르는 단계**에서만 지원한다.

## TOML 설정

기존 Parent-Child 설정 파일을 복사하고 다음 섹션을 추가한다. 예를 들어 [08번 설정](../../configs/08-parent-child-top-k.toml)은 Child 20개를 골라 Parent를 최대 4개 반환한다. 아래 설정을 추가하면 Dense 상위 100개 중에서 그 20개를 고른다.

```toml
[mmr]
enabled = true
stage = "child"
fetch_k = 100
lambda_mult = 0.7
```

| 설정 | 의미 | 허용값 |
|---|---|---|
| `mmr.enabled` | MMR 사용 여부 | `true` 또는 `false` |
| `mmr.stage` | MMR 적용 단계 | `"child"` |
| `mmr.fetch_k` | Chroma에서 가져올 Dense 후보 수 | 활성화 시 `candidate_k` 이상인 정수 |
| `mmr.lambda_mult` | 질문 관련도에 주는 가중치 λ | 0~1 |
| `parent_child.candidate_k` | Parent로 묶기 전에 고를 Child 수 | `top_k` 이상, 최대 100 |
| `retrieval.top_k` | 최종 반환할 고유 Parent 수의 상한 | 1~20 |

MMR을 켜려면 `[parent_child]`가 필요하다. 끄려면 `[mmr]` 전체를 생략하거나 네 항목을 모두 둔 채 `enabled = false`로 바꾼다. 파일 이름에 `mmr`이 들어가도 설정이 없으면 기본 Dense 검색을 쓴다.

## 선택 과정

1. 질문마다 Chroma에서 상위 `fetch_k`개 Child의 본문, 메타데이터, 거리, 임베딩 벡터를 한 번에 가져온다. 요청 간에 벡터를 캐시하지 않는다.
2. Dense 점수(`1 − 코사인 거리`)가 가장 높은 Child를 먼저 고른다. 이후 아래 점수가 가장 높은 후보를 하나씩 골라 최대 `candidate_k`개를 채운다. 동점이면 Dense 순위가 앞선 후보를 고른다.
3. 고른 Child를 원래 Dense 순서로 복원하고 같은 Parent를 하나로 합친다. Parent의 `RetrievedChunk.score`에는 선정된 Child 중 가장 높은 Dense 점수를 넣는다.
4. 고유 Parent를 최대 `top_k`개 반환한다. 후보가 부족해도 추가 검색하지 않는다.

```text
MMR 점수 = λ × Dense 점수 − (1 − λ) × 이미 고른 Child와의 최대 코사인 유사도
```

λ가 1이면 관련도만 고려한다. 0이면 첫 선택 이후에는 중복도가 가장 낮은 후보를 고른다. `fetch_k`와 `candidate_k`가 같으면 모든 후보를 선택한 뒤 Dense 순서를 복원하므로 λ를 바꿔도 최종 결과가 같다.

## 적용 전후 비교

[색인 준비](embedding-indexing.md)를 마친 뒤 같은 Child 색인, Parent 파일, 질문셋과 K를 사용해 두 조건을 비교한다. MMR 설정만 바꿀 때는 재색인이 필요 없다.

1. [08번 설정](../../configs/08-parent-child-top-k.toml)을 두 파일로 복사한다. 아래 53, 54는 예시 번호다. [실험 이름 규칙](../experiment-naming.md)에 따라 사용하지 않은 번호를 고르고 파일 상단 설명도 수정한다.
2. 두 파일에 위 `[mmr]` 섹션을 추가한다. `53-child-mmr-off.toml`에서는 `enabled = false`, `54-child-mmr-on.toml`에서는 `enabled = true`로 둔다.
3. 프로젝트 루트에서 아래 명령을 실행한다. 08번 설정은 OpenAI 임베딩을 사용하므로 `OPENAI_API_KEY`가 필요하고 질문 임베딩 비용이 발생한다.

```bash
RFP_CONFIG_FILE=configs/53-child-mmr-off.toml python -m evaluation.retrieval.experiment --configs-provider --question-set V0 --tokens
RFP_CONFIG_FILE=configs/54-child-mmr-on.toml python -m evaluation.retrieval.experiment --configs-provider --question-set V0 --tokens
```

결과는 각각 `{RFP_DATA_DIR}/runs/{설정 파일명에서 .toml을 뺀 이름}/retrieval/`에 저장된다. `k4/per_question.jsonl`에서 같은 문항의 검색 결과와 필수 근거 확보 여부를 대조하고, `records.jsonl`의 `context_tokens`로 문맥 길이도 비교한다. V1은 [질문셋 준비 방법](retrieval-evaluation.md#입력과-실행)을 확인하고 두 조건 모두 새 결과 경로에서 실행한다.

추가 실험에서는 한 번에 한 설정만 바꾼다. 관련도와 다양성의 균형은 `lambda_mult`, 초기 후보 수는 `fetch_k`, Child 선정 수는 `candidate_k`로 조절한다. 최종 Parent 수만 비교하려면 두 명령 모두에 `--k 4 10`을 붙여 같은 실행에서 K별 결과를 얻는다.

## 관련 코드

- [mmr.py](../../src/retrieval/mmr.py)에서 벡터를 정규화하고 MMR 선택 순서를 계산한다.
- [mmr_retriever.py](../../src/retrieval/mmr_retriever.py)에서 Chroma를 조회하고 Dense 순위를 복원한다.
- [factory.py](../../src/retrieval/factory.py)에서 설정에 맞는 Child 검색기를 ParentChildRetriever에 연결한다.
- [config.py](../../src/config.py)에서 TOML 값과 후보 수 제약을 검증한다.
