# 평가 (`evaluation/`)

RAG의 각 단계를 V0·V1 질문셋으로 평가하는 코드입니다. 평가 대상별로 폴더를 나눕니다.
질문셋과 라벨 같은 평가 데이터는 여기가 아니라 `data/evaluation/`에 있습니다.

| 폴더 | 평가 대상 | 하는 일 | 사용법 |
|---|---|---|---|
| [retrieval/](retrieval/) | 검색 | V0(기본) 또는 V1 문항으로 상위 K개 청크가 필수 근거를 찾았는지(Recall, Hit, MRR), 정답 문서가 상위에 있는지, 검색이 얼마나 걸리는지 잽니다 | [retrieval-evaluation.md](../docs/retrieval/retrieval-evaluation.md) |
| [generation/](generation/) | 생성 | RAG가 만든 답변을 채점 모델로 채점하고, 요약하고, 실행끼리 비교합니다 | [generation/README.md](generation/README.md) |
| [agent/](agent/) | 에이전트 | 서버와 같은 에이전트 그래프로 질문셋 파일(V0, V1, 에이전트 질문셋 AG-V0, 직접 만든 것)을 풀고 도구 호출, 토큰, 검색, 출처, 도구 선택을 기록합니다. 채점은 `generation/`의 채점기가 합니다 | [agent-evaluation.md](../docs/agent-evaluation.md) |
| [v0/](v0/) | V0 질문셋 | 기준 커밋의 코드를 임시 사본에서 돌려 V0 50문항의 검색·생성·채점 흐름을 확인합니다. `sources/`는 그때의 코드 사본이라 고치지 않습니다 | [v0/README.md](v0/README.md) |

## 실행

저장소 루트에서 실행합니다. 실험설정은 `configs/`의 `{번호}-{바꾼 점}.toml` 파일 하나이고, 파일 이름이 실험 이름입니다([실험 이름 규칙](../docs/experiment-naming.md)).

```bash
# 검색 평가: 설정 파일의 임베딩 모델(OpenAI 또는 로컬)로 실험 03-chunk-structure-v3의 점수를 냄
RFP_CONFIG_FILE=configs/03-chunk-structure-v3.toml python -m evaluation.retrieval.experiment --configs-provider

# 생성 베이스라인: 같은 실험설정으로 답변을 만들어 runs/03-chunk-structure-v3/generation/에 씀 (생성 모델 호출, docs/generation-baseline.md)
RFP_CONFIG_FILE=configs/03-chunk-structure-v3.toml python -m evaluation.generation.baseline --changed "청크 structure-v2 → structure-v3" --questions data/evaluation/v0/v0_questions_50.json

# 생성 평가: 답변이 있는 실험의 예상 비용 → 채점(항상 OpenAI 채점 모델) → 비교
python -m evaluation.generation estimate --run 03-chunk-structure-v3
python -m evaluation.generation score --run 03-chunk-structure-v3
python -m evaluation.generation compare

# 에이전트 평가: 같은 실험설정으로 답변을 만들어 runs/03-chunk-structure-v3/agent/에 쓰고 채점 (유료)
RFP_CONFIG_FILE=configs/03-chunk-structure-v3.toml python -m evaluation.agent.agent_run --questions data/evaluation/v0/v0_questions_50.json --changed "청크 structure-v2 → structure-v3"
python -m evaluation.generation score --run 03-chunk-structure-v3 --target agent
```

검색 평가와 생성 베이스라인은 같은 질문셋(기본 V0)으로 실행합니다. 검색 평가를 V1로 하려면 `--question-set V1`을 붙입니다. 생성 베이스라인과 에이전트 평가는 질문셋 파일 경로를 `--questions`로 받습니다. 직접 만든 질문셋도 쓸 수 있습니다([agent-evaluation.md](../docs/agent-evaluation.md)).

후속 질문의 근거 Recall은 저장된 답변의 근거로 계산합니다([answer_evidence.py](retrieval/answer_evidence.py), 노트북 9장). 검색 평가는 단순 사실, 단일 문서, 복수 문서만 잽니다.

**V0는 질문을 만들 때 쓴 문서 10건에서만, V1은 전체 문서에서 검색합니다.** 범위는 [corpus.py](corpus.py)에서만 정합니다. 색인은 전체 문서로 만든 것 하나를 함께 쓰고, V0는 검색할 때 문서 번호로 거릅니다. 에이전트 평가는 metadata 조회도 같은 범위로 거릅니다. 서버는 항상 전체 문서를 검색하므로 V0 점수는 실제 서비스보다 쉬운 조건의 점수입니다.

실제 점수를 낼 때는 팀 공유 Chroma의 색인을 씁니다. 이미 임베딩되어 있어 색인 비용이 없습니다. 공유 Chroma에 연결한 상태에서 임베딩 옵션 없이 색인 명령(`src.pipelines.rag.build_index`)을 실행하면 demo 색인이 공유 Chroma에 만들어지므로 주의합니다.

노트북에서 실행하려면 [experiment_template.ipynb](../notebooks/experiment_template.ipynb)를 `notebooks/{실험 이름}.ipynb`로 복사해 실험마다 하나씩 씁니다. 앞부분에서는 질문 하나로 검색과 생성을 한 단계씩 해 보고, 뒷부분에서는 위 명령을 그대로 불러 전체를 평가합니다. 템플릿을 그대로 전체 실행하면 모델을 부르지 않는 스모크가 되고, 모델을 부르는 셀은 `ALLOW_MODEL_CALLS`와 `RUN`을 모두 켜고 앞 단계가 끝나 있어야 실행됩니다. OpenAI API가 되는지만 보려면 `ALLOW_MODEL_CALLS`와 4.2 API 스모크의 `RUN`만 켭니다. 질문 1개의 임베딩, 답변 1개, 채점 1개를 불러 보고 결과는 저장하지 않습니다.

실험을 마치면 노트북 10장의 결론 양식을 채우고, 실험용 PR 양식([experiment.md](../.github/PULL_REQUEST_TEMPLATE/experiment.md))으로 올립니다. 양식을 여는 방법은 [CONTRIBUTING.md](../CONTRIBUTING.md) 5장에 있습니다.

## 결과 위치

실험 하나의 결과는 모두 `{RFP_DATA_DIR}/runs/{실험 이름}/` 아래에 모입니다. 위치는 [runs.py](runs.py)에서만 정합니다.

```text
{RFP_DATA_DIR}/runs/
├── 03-chunk-structure-v3/
│   ├── setting.toml     실험설정 파일 사본. 검색 평가, 생성 베이스라인, 에이전트 평가 중 처음 실행한 것이 복사
│   ├── retrieval/       검색 평가 결과 (config.json, records.jsonl, comparison.csv, failures.csv, k4/)
│   ├── generation/      생성 답변과 채점 결과 (answers.jsonl, run_info.json, judgments.jsonl, summary.json …)
│   └── agent/           에이전트의 답변, 채점 결과, 검색 기록 (generation/의 파일 + agent_records.jsonl, agent_summary.json)
└── _demo/               흐름만 확인한 실행(demo 임베딩 검색 평가, 생성 베이스라인 --limit, --demo). 실험 폴더와 나눔
    └── 03-chunk-structure-v3-20261222-100000-000000/
```

- **같은 실험을 다시 돌리지 않습니다.** `retrieval/`이 이미 있으면 검색 평가가, `generation/`이 이미 있으면 생성 베이스라인이, `agent/`가 이미 있으면 에이전트 평가가 멈춥니다(에이전트 평가는 `--resume`으로 남은 문항을 이어서 할 수 있습니다). 설정을 바꿨다면 새 번호로 실험설정 파일을 만듭니다. 평가 코드의 버그를 고쳐 다시 내야 한다면 그 실험의 `retrieval/`을 지우고 돌립니다.
- **결과가 나온 뒤 실험설정 파일을 고치면 멈춥니다.** `setting.toml`과 내용이 다르면 검색 평가, 생성 베이스라인, 에이전트 평가를 시작하지 않습니다.
- 검색 평가에 `--output 폴더`를 주면 위 규칙 없이 그 폴더에 씁니다.

## 결과 공유

결과 원본은 Git이 아니라 팀 Google Drive로 공유합니다.

- 각자 로컬에서 만든 `runs/` 아래의 실험 폴더(`runs/{실험 이름}/`)를 팀 Google Drive의 `runs/` 폴더에 **그대로** 옮깁니다. 폴더 이름과 안의 구조(`setting.toml`, `retrieval/`, `generation/`, `agent/`)를 바꾸지 않습니다.
- 다른 사람의 결과를 볼 때는 Drive의 실험 폴더를 자기 `{RFP_DATA_DIR}/runs/` 아래에 그대로 내려받습니다. 그러면 `python -m evaluation.generation compare`가 바로 함께 비교합니다.
- `_demo/`는 흐름 확인용이므로 올리지 않습니다.
- 새 실험 번호를 정하기 전에 Drive의 `runs/`에서 마지막 번호를 확인합니다. 팀 전체에서 같은 이름을 두 번 쓰지 않기 위해서입니다.
- Drive에 이미 있는 실험 폴더는 덮어쓰지 않습니다. 생성 결과를 나중에 더할 때처럼 같은 실험에 파일을 추가할 때는 없던 하위 폴더(`generation/` 등)만 넣습니다.
- 생성 답변과 채점 결과에는 RFP 내용이 들어 있으므로, Drive 폴더는 팀원에게만 공유하고 링크 공개로 바꾸지 않습니다.

## 지키는 것

- 평가 코드는 `src/`를 가져다 쓰지만, `src/`는 `evaluation/`을 가져다 쓰지 않습니다.
- 결과 원본은 Git에 올리지 않고 위의 Google Drive로 공유합니다. 생성 답변과 채점 결과(`answers.jsonl`, `judgments.jsonl`, `failures.md`, `agent_records.jsonl`)에는 RFP 내용이 들어 있습니다. 숫자만 든 요약(`comparison.csv`, `summary.json`, `agent_summary.json`)은 노션이나 보고서에 옮겨도 됩니다.
