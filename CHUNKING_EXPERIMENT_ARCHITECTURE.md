# 청킹 실험 설정과 파일 구조

[실험 조건표](configs/experiments/chunking/matrix.toml) · [실행 노트북](notebooks/chunking/structure_v2_experiments.ipynb) · [단계별 실행 방법](CHUNKING_EXPERIMENT_ROADMAP.md) · [전체 프로젝트 구조](docs/ARCHITECTURE.md)

**처음 실험할 때는 단가와 날짜를 주석으로 두고 실험 ID만 선택해도 된다.** 16개 조건의 토큰 수와 검색 성능을 비교하거나 승자를 선정하는 데 달러 단가는 필요하지 않다. 실제 임베딩·생성·채점 호출에는 설정 여부와 관계없이 비용이 발생할 수 있다.

## 1. matrix.toml 읽는 법

`[common]`은 16개 조건이 공유하는 값이고, `[conditions.A-R20]`은 A-R20 한 조건에 적용되는 값이다. 실행기는 [01-baseline.toml](configs/01-baseline.toml)에서 임베딩 모델, 검색 설정, 생성 모델 등을 읽고 실험 조건을 결합한다. `RFP_CONFIG_FILE`은 기준 설정을 가리킨다. 실험 조건표는 [matrix()](src/chunking/experiment.py)가 별도로 읽는다.

### 공통 설정

| 변수 | 현재 값 | 의미와 실제 동작 |
|---|---|---|
| `body_max_chars` | `1000` | 일반 본문 청크의 최대 문자 수. 출처 머리말과 구분자를 포함한다. |
| `table_max_chars` | `1000` | 일반 표 청크의 최대 문자 수. 반복되는 표 머리 행도 길이에 포함한다. |
| `mode` | `"direct"` | 색인한 청크 자체를 검색 결과로 돌려준다. 현재 허용하는 유일한 검색 방식이다. |
| `context_source` | `"retrieval_results"` | 생성할 때 저장해 둔 검색 순위와 청크 ID를 사용해 같은 본문을 복원한다. 현재 이 값만 허용한다. |
| `usd_per_million` | 주석 처리 | 문서 임베딩 입력 **100만 토큰당 미국 달러 가격**. 0 이상의 유한한 숫자로 입력한다. |
| `price_date` | 주석 처리 | 위 가격을 확인한 기준일. 따옴표로 감싼 `"YYYY-MM-DD"` 문자열로 입력한다. |

**현재 구현에서 앞의 네 값은 실험을 고정하기 위한 검증 항목이다.** 본문과 일반 표에는 `chunk_doc()`의 같은 기본 상한 `mx=1000`이 적용된다. 둘을 독립적으로 조절하거나 다른 검색 방식으로 전환하려면 검증 규칙과 구현을 함께 변경해야 한다.

### 단가를 언제 확인할까?

문서 전체를 색인하기 전에 예상 비용을 달러로 보고 싶을 때, 기준 설정의 임베딩 모델과 실제 사용하는 요금제에 맞는 입력 가격을 공급자 가격표에서 확인한다. 현재 기준 모델은 `text-embedding-3-small`이다. 코드는 가격을 자동 조회하지 않는다.

아래는 **계산 설명용 가상 가격과 날짜**다. 실제 견적에는 확인한 두 값을 기존 `[common]` 안에 함께 넣는다.

```toml
usd_per_million = 0.10
price_date = "2026-01-15"
```

- 250,000토큰이면 예상 문서 색인 비용은 `250,000 × 0.10 ÷ 1,000,000 = 0.025 USD`다.
- `price_date`는 나중에 어느 시점의 가격으로 계산했는지 확인하는 기록이다. 계산식이나 실행 날짜, 모델 선택에는 영향을 주지 않는다.
- 둘 다 생략하면 `quality.json`에 `index_tokens`는 기록되고 `estimated_usd`는 `null`로 남는다. 하나만 설정하면 검증에 실패한다. 미확인 가격에 0을 넣으면 무료로 계산된다.
- 예상액은 문서 임베딩만 포함한다. 질문 임베딩, 답변 생성, 채점 비용은 별도다. `billed_tokens`는 실제 청구량을 수집하지 않아 `null`이다.
- 실행기는 조건표 파일 전체의 해시를 검사한다. 단가나 주석만 변경해도 이전 dry-run을 그대로 이어갈 수 없으므로 한 그룹을 시작하기 전에 확정한다.

### 조건별 설정

| 변수 | 허용 값 | 의미 |
|---|---|---|
| `requirement_max_chars` | A는 `1800`, B는 `1000` | 요구사항 청크에만 적용하는 문자 수 상한. 본문과 일반 표의 상한은 유지한다. |
| `splitter` | `"original"`, `"recursive"` | 기존 Structure V2 분할기 또는 구분자를 우선순위대로 적용하는 재귀 분할기. 재귀 방식은 본문과 행 단위로 담을 수 없는 긴 요구사항 행에 적용한다. 일반 표는 기존 행 분할 정책을 따른다. |
| `overlap_percent` | `0`, `10`, `20`, `30` | 같은 구조 단위 안에서 이전 청크와 겹치게 할 목표 비율. 유형별 상한에 곱한다. 20%는 `20`으로 적는다. |

| 요구사항 상한 | 분할기 | 0% | 10% | 20% | 30% |
|---|---|---|---|---|---|
| A · 1800자 | O · 기존 | E0 | A-O10 | A-O20 | A-O30 |
| A · 1800자 | R · 재귀 | A-R00 | A-R10 | A-R20 | A-R30 |
| B · 1000자 | O · 기존 | B-O00 | B-O10 | B-O20 | B-O30 |
| B · 1000자 | R · 재귀 | B-R00 | B-R10 | B-R20 | B-R30 |

예를 들어 **A-R20**은 요구사항 상한 1800자, 재귀 분할, 목표 겹침 20%다. 요구사항은 360자, 본문과 일반 표는 200자가 목표다. 길이 상한과 행 보존 때문에 실제 겹침은 더 작을 수 있다. `quality.json`의 `overlap`에서 구조 단위별 `target`과 `actual`을 비교한다. 실측은 원문 위치가 겹친 문자 수이며 반복 머리 행과 항목명은 제외한다.

E0는 A-O00에 해당하는 기존 기준이다. 실행기는 16개 ID와 값의 조합을 모두 검증한다. 예컨대 A-R20의 비율만 30으로 바꾸면 실행을 중단한다. 실험할 조건은 노트북이나 CLI에서 ID로 선택한다.

## 2. 직접 검색에서 답변 생성까지

```text
A-R20의 chunks.jsonl
    ├── 문서 임베딩 → 전용 Chroma 컬렉션 → 질문으로 검색
    │                                        ↓
    │                          retrieval/records.jsonl
    │                          문항별 상위 4개 청크 ID와 순위
    │                                        ↓
    └── 같은 파일에서 ID로 본문 복원 ───→ 출처와 본문을 생성 모델에 전달
                                             ↓
                                   generation/answers.jsonl → 채점
```

- **direct**는 반환 단위를 정한다. 예를 들어 검색된 청크가 문서의 3번째 조각이면 그 조각을 반환한다. Parent-Child는 작은 조각을 검색해 더 큰 상위 조각을 반환하는 방식이며 현재 노트북에 설명만 있다.
- **full**은 검색 필터 사용 여부를 나타낸다. 현재 비교와 생성에는 필터가 없는 full 결과를 쓴다. 필터·진단용 결과는 별도로 보관한다.
- **Top-4**는 반환 개수다. [기준 설정](configs/01-baseline.toml)의 `retrieval.top_k = 4`로 고정한다. `mode`가 개수를 정하지 않는다.
- **retrieval_results**는 생성 입력의 출처를 정한다. 같은 질문으로 다시 검색하지 않고 문항 ID별로 저장된 결과를 사용한다.

## 3. 이번 구현의 파일 구조

`[추가]`와 `[수정]`은 이번 청킹 실험 작업 기준이다. `[재사용]`은 연동한 기존 파일이다. 작업 전에 있던 다른 변경은 이번 작업 목록에서 제외했다.

```text
프로젝트 루트/
├── README.md                                  [수정] 실험 로드맵 링크
├── CHUNKING_EXPERIMENT_ROADMAP.md             [추가] 구현 순서와 실행 명령
├── CHUNKING_EXPERIMENT_ARCHITECTURE.md        [추가] 현재 문서
├── configs/
│   ├── 01-baseline.toml                       [재사용] 공통 모델과 검색 설정
│   └── experiments/chunking/
│       └── matrix.toml                        [추가] 공통값과 직접 검색 16조건
├── notebooks/chunking/
│   ├── chunking_experiment.ipynb              [보존] 기존 노트북
│   └── structure_v2_experiments.ipynb         [추가] 실험 실행과 비교 그래프
├── src/
│   ├── config.py                              [재사용] 기준 TOML 로딩
│   ├── chunking/
│   │   ├── experiment.py                      [추가] 조건 검증, dry-run, 토큰과 비용
│   │   ├── chunk_structure.py                 [수정] 분할기 선택과 오버랩 연결
│   │   ├── splitters.py                       [추가] 원문 위치를 유지하는 재귀 분할
│   │   ├── overlap.py                         [추가] 겹침 적용과 실측
│   │   ├── chunk_common.py                    [재사용] 원문 로딩과 JSONL 저장
│   │   ├── check_chunks.py                    [재사용] 누락, 길이, 표 행 검사
│   │   └── embedding_input.py                 [재사용] 청크 로딩과 해시 검증
│   ├── pipelines/chunking_experiment.py        [추가] 노트북과 CLI 공통 실행기
│   ├── embeddings/openai_embeddings.py        [재사용] 임베딩 클라이언트
│   ├── vectorstore/
│   │   ├── documents.py                       [재사용] 색인 문서 변환과 본문 추출
│   │   ├── index.py                           [재사용] 모델과 색인 준비
│   │   └── chroma.py                          [재사용] 컬렉션 생성 및 검증
│   └── retrieval/
│       ├── chroma_retriever.py                [재사용] 유사도 검색
│       └── context.py                         [재사용] 생성 모델용 출처와 본문 구성
├── evaluation/
│   ├── chunking/
│   │   ├── __init__.py                        [추가] 평가 패키지
│   │   ├── direct.py                          [추가] 문항 선정, 검색 결과 저장과 복원
│   │   └── compare.py                         [추가] 조건 비교 및 그룹 승자 선정
│   ├── retrieval/
│   │   ├── dataset.py                         [재사용] V1 평가 문항 로딩
│   │   ├── chunk_lookup.py                    [재사용] 청크 ID와 원문 위치 연결
│   │   ├── evaluate.py                        [재사용] 문항별 검색 평가
│   │   └── scoring.py                         [재사용] 근거 지표 집계
│   └── generation/
│       ├── baseline.py                        [수정] 문항별 저장 검색 결과로 답변 생성
│       ├── __main__.py                        [수정] 청킹 실험의 평가 문항 범위 적용
│       └── runner.py                          [재사용] 생성 답변 채점
└── tests/
    ├── test_chunking_experiment.py            [추가] 16조건, 겹침, 품질, 선정 검증
    └── evaluation/
        ├── test_chunking_direct.py            [추가] 검색 결과 복원과 모의 생성 검증
        └── test_generation_baseline.py        [수정] 테스트의 환경 파일 경로 격리
```

## 4. 실행 후 확인할 파일

아래는 A-R20에 예시 번호 31을 부여한 경우다. 실행 결과는 데이터 폴더에 생성된다. 벡터는 Chroma에서 별도 관리한다.

```text
{RFP_DATA_DIR}/runs/31-chunk-a-r20/
├── setting.toml                 # 실행별 컬렉션 접두사가 반영된 기준 설정
├── resolved_config.toml         # 조건과 선택 단가까지 포함한 최종 설정
├── manifest.json                # 입력 해시, 문서 목록, 코드 버전, dry-run 상태
├── chunks.jsonl                 # 임베딩과 원문 복원에 사용하는 청크
├── quality.json                 # 길이, 누락, 겹침, 색인 토큰과 예상 비용
├── retrieval/
│   ├── cohort.json              # 문항 목록, 제외 사유와 질문·라벨 해시
│   ├── k4/                      # 시나리오별 문항 결과 및 집계
│   └── records.jsonl            # 생성에 재사용하는 full 검색 결과
├── metrics.json                 # Recall, Hit Rate, MRR, 토큰 수, 컬렉션 이름
└── generation/
    ├── run_info.json            # 생성 모델과 실행 정보
    ├── chunking_cohort.json     # 채점할 문항 범위
    ├── answers.jsonl            # 실제 전달한 근거와 답변
    ├── judgments.jsonl          # 문항별 채점 기록
    └── summary.json             # 생성 평가 요약
```

그룹 선정 단계에서는 지정한 출력 폴더에 `summary.json`과 `selection.json`을 저장한다. [노트북](notebooks/chunking/structure_v2_experiments.ipynb)은 그룹에서 첫 번째로 선택한 실행 폴더 아래 `selection/`을 사용한다.
