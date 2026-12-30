# CE Reranking 실험 53~60

완료된 여덟 조건에 53~60번을 붙였다. Baseline 2개, Child CE 2개, Parent CE 2개, Child+Parent RRF 2개이며 LLM 실험은 포함하지 않는다. 번호 등록 과정에서 검색·모델 추론·API 호출·평가를 재실행하지 않았다.

## 파일과 원본 보존

실험 이름은 설정 파일·Notebook·로컬 결과 폴더 이름과 일치한다. 공통 실행 구현은 [`reranking-preparation.ipynb`](../../notebooks/reranking-preparation.ipynb)에 보존한다. 번호별 Notebook은 저장된 집계만 읽는 결과 확인용이다. 공통 TOML 스키마는 CE/RRF 옵션을 지원하지 않으므로 재정렬 정책은 Notebook 코드와 원래 `run_identity.json`에 기록한다. **일반 Retrieval CLI에 이 TOML만 지정하면 CE/RRF 실험을 재현할 수 없다.**

| 번호 | 실험명 | 설정 | Notebook |
|---|---|---|---|
| 53 | `53-ce-baseline-k20` | [53-ce-baseline-k20.toml](../../configs/53-ce-baseline-k20.toml) | [결과](../../notebooks/53-ce-baseline-k20.ipynb) |
| 54 | `54-ce-baseline-k40` | [54-ce-baseline-k40.toml](../../configs/54-ce-baseline-k40.toml) | [결과](../../notebooks/54-ce-baseline-k40.ipynb) |
| 55 | `55-ce-child-k20` | [55-ce-child-k20.toml](../../configs/55-ce-child-k20.toml) | [결과](../../notebooks/55-ce-child-k20.ipynb) |
| 56 | `56-ce-child-k40` | [56-ce-child-k40.toml](../../configs/56-ce-child-k40.toml) | [결과](../../notebooks/56-ce-child-k40.ipynb) |
| 57 | `57-ce-parent-k20` | [57-ce-parent-k20.toml](../../configs/57-ce-parent-k20.toml) | [결과](../../notebooks/57-ce-parent-k20.ipynb) |
| 58 | `58-ce-parent-k40` | [58-ce-parent-k40.toml](../../configs/58-ce-parent-k40.toml) | [결과](../../notebooks/58-ce-parent-k40.ipynb) |
| 59 | `59-ce-child-parent-k20` | [59-ce-child-parent-k20.toml](../../configs/59-ce-child-parent-k20.toml) | [결과](../../notebooks/59-ce-child-parent-k20.ipynb) |
| 60 | `60-ce-child-parent-k40` | [60-ce-child-parent-k40.toml](../../configs/60-ce-child-parent-k40.toml) | [결과](../../notebooks/60-ce-child-parent-k40.ipynb) |

로컬 결과는 `{RFP_DATA_DIR}/runs/{실험명}/`에 복사 등록했다. 번호 미정 결과인 `reranking-control/results/_provisional_full_fp16/{기존 조건}/`는 수정하지 않았다. `original_setting.toml`과 `run_identity.json`, 각 `retrieval/{v0,v1}/config.json`은 실제 실행 당시 내용·커밋·해시를 보존한다. 새 `setting.toml`은 번호·설명 주석만 정리했으며 TOML 파싱 값은 원본과 동일하다. 원본 조건과 번호 연결·설정 해시는 `registration.json`에 별도로 기록했다. 따라서 실행 당시 식별자나 설정 해시가 번호 등록 후 파일과 다른 것은 재실행을 뜻하지 않는다.

공개 Git에는 코드·설정·수치 요약만 포함한다. 원본 질문·검색 본문·상세 결과·모델 가중치는 포함하지 않는다. 원본 상세 보고서와 실행 출력·그래프를 보존한 `ce_full_results.ipynb`는 `reranking-control/results/_provisional_full_fp16/`에 있다. 결과의 Drive 업로드는 이 커밋·푸시 작업에 포함되지 않는다.

## 공통 조건과 평가

- V0/V1 각 30문항, 각 버전의 F/S/M 각 10문항. 두 버전을 개선 전후로 비교하지 않는다.
- 검색 범위는 두 버전 모두 기존 39번과 동일한 전체 98문서. 현재 기본 평가 범위와 다를 수 있으므로 다른 실험과 단순 비교하지 않는다.
- Child 후보 K=20 또는 40, 최종 Parent K=4. 39번 과거 결과를 현재 대조군으로 대체하지 않고 저장 후보의 현재 대조군 53·54번을 사용한다.
- CE 모델 `BAAI/bge-reranker-v2-m3`, revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`, FP16, MPS, batch2, padding multiple32, 최대8192토큰. 네 CE 조건의 절단은 0건이다. FP32 부분 결과와 스모크는 본실험에 섞지 않았다.
- 질문과 기존 청크 본문만 입력한다. 별도 기관명·사업명 추가, Metadata Filtering, dense 점수와 CE 점수의 fusion은 없다. 원래 dense 점수는 분석용으로 보존한다.
- Child는 CE 순위를 Parent에 매핑하고 중복 Parent는 최고 Child 순위로 대표한다. Parent는 전체 고유 Parent 후보를 점수화한다.
- RRF는 두 전체 Parent 순위를 `1/(60+child_rank)+1/(60+parent_rank)`로 결합한다. 동일 가중치, 1부터 시작, 중간 선별 없음. 동점은 원래 dense Parent 순위, parent_id 순. 기존 전체 CE 순위 캐시만 사용했다.
- 기존 `match_results` / `score_question` 공식 평가를 사용했다. Recall은 필수 근거 그룹 충족률의 문항 평균, Hit는 공식 정답 근거 hit 유무의 평균, MRR은 최초 공식 hit의 역순위 평균이다. 전체 근거는 모든 필수 그룹을 확보한 문항 수이다. 개선·유지·악화는 동일 문항의 공식 Recall 차이를 기준으로 한다.
- LLM Listwise·답변 생성·생성 채점은 수행하지 않았다. 설정의 `[llm]`은 기존 스키마 호환용이다.

## 저장 결과 요약

Recall·Hit 단위는 %, MRR은 0~1, 전체 근거는 문항 수이다. 각 행은 30문항이며 오류 0건이다. 아래 수치는 기존 실행의 `ce_full_analysis_with_rrf.json` 중 `type=all`과 일치한다. 유형별 F/S/M 표는 각 번호별 Notebook의 저장 출력에 포함했다.

| 번호 | 버전 | Recall@4 | Hit@4 | MRR@4 | 전체 근거 |
|---|---|---:|---:|---:|---:|
| 53 | V0 | 58.8889 | 73.3333 | 0.516667 | 13/30 |
| 53 | V1 | 68.1111 | 73.3333 | 0.550000 | 19/30 |
| 54 | V0 | 58.8889 | 73.3333 | 0.516667 | 13/30 |
| 54 | V1 | 68.1111 | 73.3333 | 0.550000 | 19/30 |
| 55 | V0 | 57.2222 | 70.0000 | 0.558333 | 13/30 |
| 55 | V1 | 67.2778 | 76.6667 | 0.663889 | 18/30 |
| 56 | V0 | 66.6667 | 76.6667 | 0.602778 | 17/30 |
| 56 | V1 | 71.7222 | 86.6667 | 0.772222 | 18/30 |
| 57 | V0 | 60.5556 | 70.0000 | 0.608333 | 15/30 |
| 57 | V1 | 72.2778 | 83.3333 | 0.752778 | 19/30 |
| 58 | V0 | 68.3333 | 76.6667 | 0.675000 | 18/30 |
| 58 | V1 | 80.0556 | 96.6667 | 0.800000 | 20/30 |
| 59 | V0 | 58.8889 | 70.0000 | 0.608333 | 14/30 |
| 59 | V1 | 70.6111 | 80.0000 | 0.700000 | 19/30 |
| 60 | V0 | 68.3333 | 76.6667 | 0.675000 | 18/30 |
| 60 | V1 | 78.3889 | 93.3333 | 0.780556 | 20/30 |

K40 Parent 단독(58번)이 V0 Recall 68.3333%, V1 80.0556%, 전체 근거 38/60으로 여덟 조건 중 가장 높다. RRF K40(60번)은 V0 평균 Recall이 같지만 V1은 78.3889%로 Parent 단독보다 1.6667%p 낮다. 전체 근거 수는 두 조건 모두 38/60이다. 따라서 이번 c=60·동일 가중치 RRF가 Parent 단독보다 좋다고 결론내릴 수 없다. 동일 평균도 개별 문항에서 동일 순위·근거를 뜻하지 않는다.

이번 결과는 고정된 60문항과 저장 후보에 대한 관측이다. 통계적 유의성 검정, 생성 품질 검증, 다른 장치·정밀도 재실험은 수행하지 않았다. 수치가 높은 조건도 누락된 후보 자체를 복원하지는 못한다.
