# 실험 이름 규칙

> 2026-12-22에 정했습니다. 팀 의견에 따라 바뀔 수 있습니다. 실험설정(`configs/{번호}-*.toml`)과 결과 폴더(`runs/`)는 코드에 반영했고, 청크 버전 폴더(`processed/chunks/`)는 2026-12-24에 반영했습니다.

실험 결과는 나중에 이름만 보고 찾고 비교합니다. 그래서 이름만 보고도 **무엇을 바꾼 실험인지** 알 수 있어야 하고, **같은 이름이 다른 내용을 가리키는 일**이 없어야 합니다. 이 문서는 이름을 붙이는 네 가지를 정합니다.

| 대상 | 형식 | 예 | 이름이 쓰이는 곳 |
|---|---|---|---|
| 질문셋 | `V{번호}` | `V1` | `data/evaluation/v1/` |
| 청크 버전 | `{방법}-v{번호}` | `structure-v2` | `processed/chunks/structure-v2/` |
| 실험설정 | `{번호}-{바꾼 점}` | `03-chunk-structure-v3` | `configs/03-chunk-structure-v3.toml`, `runs/03-chunk-structure-v3/`, `notebooks/03-chunk-structure-v3.ipynb` |
| 색인 접두사 | `rfp-{청크 버전}` | `rfp-structure-v2` | 설정 TOML의 `vectorstore.collection_name` |

## 1. 공통 규칙

- 영어 소문자, 숫자, 하이픈(`-`)만 씁니다. 공백, 밑줄, 한글은 쓰지 않습니다. [브랜치 이름 규칙](../CONTRIBUTING.md)과 같습니다. 질문셋 `V0`, `V1`만 이미 쓰는 이름이라 그대로 둡니다.
- **한 번 쓴 이름과 번호는 다시 쓰지 않습니다.** 결과를 지웠어도 마찬가지입니다. 같은 이름을 다른 설정에 쓰면 옛 결과와 섞입니다.
- **결과가 나온 뒤에는 설정 파일을 고치지 않습니다.** 값을 바꾸려면 새 번호로 새 파일을 만듭니다.
- 이름에는 바꾼 것만 적습니다. 나머지 설정은 파일 안에 있습니다.

## 2. 실험설정: `{번호}-{바꾼 점}`

실험설정 하나는 `configs/` 바로 아래의 `{번호}-{바꾼 점}.toml` 파일 하나입니다. 같은 폴더의 `generation_judge.json`(채점 모델 설정)은 실험설정이 아닙니다. 파일 이름(확장자 제외)이 곧 실험 이름이고, 결과 폴더 `{RFP_DATA_DIR}/runs/{실험 이름}/`의 이름이 됩니다. 실행할 때는 `RFP_CONFIG_FILE`로 그 파일을 고릅니다.

```bash
RFP_CONFIG_FILE=configs/03-chunk-structure-v3.toml python -m evaluation.retrieval.experiment --openai
```

코드는 이름이 규칙(영어 소문자, 숫자, 하이픈)에 맞지 않으면 멈춥니다. 같은 실험의 결과가 이미 있거나, 결과가 나온 뒤 설정 파일을 고쳤으면 검색 평가, 생성 베이스라인, 에이전트 평가를 시작하지 않습니다. 결과 폴더의 모양은 [evaluation/README.md](../evaluation/README.md)에 있습니다.

- **번호**: 만든 순서대로 `01`부터 붙입니다. 이름순으로 정렬하면 시간순이 됩니다. 새 번호를 쓰기 전에 `configs/`의 번호로 시작하는 `.toml`과 팀 Google Drive의 `runs/`에서 마지막 번호를 확인합니다. 실험 결과는 각자 만들어 Drive에 그대로 옮기므로([결과 공유](../evaluation/README.md#결과-공유)), 두 곳을 모두 봐야 번호가 겹치지 않습니다.
- **바꾼 점**: 기준 실험과 다른 것을 1~2개만 짧게 적습니다. 여러 개를 함께 바꿨다면 핵심 하나만 이름에 쓰고, 나머지는 파일 맨 위 주석에 적습니다.
- **노트북**: 노트북으로 실험하면 `notebooks/experiment_template.ipynb`를 `notebooks/{실험 이름}.ipynb`로 복사해 씁니다. 커밋하기 전에 `python scripts/clean_notebook.py notebooks/{실험 이름}.ipynb`로 정리합니다. 점수 표의 출력은 남고, RFP 내용이 나올 수 있는 출력은 지워집니다.
- **파일 맨 위 주석**: 기준 실험과 바꾼 점을 적습니다. 검색 평가, 생성 베이스라인, 에이전트 평가 중 하나를 처음 실행할 때 이 파일이 `runs/{실험 이름}/setting.toml`로 복사되므로, 결과와 함께 남습니다. RFP 내용은 적지 않습니다.

```toml
# 실험: 03-chunk-structure-v3
# 기준: 01-baseline
# 바꾼 점: 청크 structure-v2 → structure-v3 (한 청크에 여러 내용이 섞이는 것을 줄이려고)
```

### 예

| 이름 | 기준 | 바꾼 점 |
|---|---|---|
| `01-baseline` | 없음 | 없음. 팀 기준 설정이고 서버의 기본 설정 |
| `03-chunk-structure-v3` | `01` | 청크 `structure-v2` → `structure-v3` |
| `04-llm-qwen` | `01` | 로컬 모델 `qwen3.5-9b` |
| `05-gold` | `01` | 생성 평가를 정답 근거 방식(`gold`)으로. 검색 결과 없음 |

### 바꾼 점에 쓰는 말

같은 변경에는 같은 말을 씁니다.

| 바꾼 것 | 쓰는 말 | 예 |
|---|---|---|
| 검색 청크 수 | `top-k-{수}` | `top-k-9` |
| 청크 버전 | `chunk-{청크 버전}` | `chunk-structure-v3` |
| 임베딩 모델 | `emb-{small \| large}` | `emb-large` |
| 생성 모델 | `llm-{모델}` | `llm-qwen` |
| 프롬프트 | `prompt-{번호}` | `prompt-2` |
| 답변 생성 기법 | `gen-{[generation]의 항목 이름}`. 밑줄은 하이픈으로 바꿈 | `gen-history` |
| 정답 근거 방식 | `gold` | `05-gold` |

### 이렇게 짓지 않습니다

| 이름 | 문제 |
|---|---|
| `test`, `new`, `final`, `tmp` | 무엇을 바꿨는지 알 수 없고, 같은 이름을 또 쓰게 됩니다 |
| `kim-exp`, `0222` | 사람과 날짜는 이름이 아니라 파일 안이나 git 기록에 남습니다 |
| `06-k9-v3-qwen-prompt2` | 한 번에 너무 많이 바꿔서 어떤 변경이 점수를 바꿨는지 알 수 없습니다. 실험을 나눕니다 |

### 팀 기준 설정

따로 된 기준 설정 파일은 없습니다. `{번호}-baseline` 실험설정이 곧 팀 기준 설정이고, 서버는 `RFP_CONFIG_FILE`이 없으면 `src/config.py`의 `DEFAULT_CONFIG_FILE`(지금은 `configs/01-baseline.toml`)을 읽습니다. 실험에서 더 나은 값을 찾으면 팀에서 정한 뒤 그 값으로 새 번호의 기준 실험을 만들고(예: `10-baseline`), `DEFAULT_CONFIG_FILE`, `.env.example`, `compose.yaml`의 기본 경로를 함께 바꿉니다. 옛 기준 실험 파일은 결과와 짝이 맞아야 하므로 고치거나 지우지 않습니다.

## 3. 청크 버전: `{방법}-v{번호}`

청크 파일 하나가 청크 버전 하나입니다. `processed/chunks/{청크 버전}/` 폴더에 청크 파일을 두고, 실험설정의 `chunking.path`에 그 파일을 적습니다. 서버, 색인, 평가가 모두 이 값을 읽습니다.

```toml
[chunking]
method = "structure_v2"
# RFP_DATA_DIR 기준 상대경로. 맨 앞에 /를 붙이지 않는다
path = "processed/chunks/structure-v2/structure_chunks.jsonl"
```

청크 버전은 설정의 `chunking.method`와 다릅니다. `chunking.method`(예: `structure_v2`)는 청크 파일의 각 행에 적힌 **형식** 이름이고, 코드가 머리말과 본문을 어떻게 나눌지 정합니다. 청크 버전은 그 형식으로 만든 **파일 하나**의 이름입니다. 청킹 규칙을 고쳐도 형식이 같으면 `chunking.method`는 그대로이고, 청크 버전만 올라갑니다.

- **방법**: `structure`(구조 기반), `fixed-{크기}-{겹침}`(고정 길이)
- **번호**: 같은 방법에서 청킹 규칙이나 길이가 바뀌면 올립니다. 기준 파싱본을 다시 만들어 청크가 달라졌을 때도 올립니다. 이름이 같으면 청크 파일도 한 글자까지 같아야 합니다.
- **파싱 버전**: 기준이 아닌 파싱본으로 만든 청크는 이름 앞에 파싱 버전을 붙입니다: `{파싱 버전}-{청크 버전}`(예: `p2-structure-v3`). 폴더 이름만 보고 어느 파싱본의 청크인지 알기 위해서입니다. 그 파싱본은 `parsed/{파싱 버전}/`에 있습니다. 기준 파싱본(`parsed/final/`)으로 만든 청크에는 붙이지 않습니다.

| 청크 버전 | 파일 위치 (`RFP_DATA_DIR` 기준) | 청킹 코드가 만드는 파일 |
|---|---|---|
| `structure-v2` | `processed/chunks/structure-v2/structure_chunks.jsonl` | `processed/structure_chunks.jsonl` |
| `fixed-1000-200-v1` | `processed/chunks/fixed-1000-200-v1/baseline_1000_200.jsonl` | `processed/baseline_1000_200.jsonl` |

실행기에 버전 이름을 주면 청크 버전 폴더에 바로 만듭니다. 옮길 필요가 없습니다.

```bash
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --chunk-version structure-v3
# -> processed/chunks/structure-v3/structure_chunks.jsonl (비교용 기준선 청크와 검사 결과도 같은 폴더에)
python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse --parse-version p2 --chunk-version structure-v3
# -> parsed/p2/ 에 최종본, processed/chunks/p2-structure-v3/ 에 청크
```

버전을 주지 않으면 `processed/` 바로 아래에 만듭니다(기준 청크). 이미 있는 버전 폴더에는 실행기가 쓰지 않습니다.

같은 폴더의 `version.json`에는 어느 파싱본, 길이, 코드로 만든 청크인지가 자동으로 적힙니다. 항목은 [청킹 문서](chunking/README.md)의 "청크의 출처"에 있습니다. 청크 파일을 옮기거나 공유할 때 함께 옮깁니다. 서버와 평가는 이 파일을 읽지 않습니다. 지금 서버와 평가는 구조 기반 형식(`structure_v2`)만 읽습니다.

## 4. 색인 접두사: `rfp-{청크 버전}`

설정 TOML의 `vectorstore.collection_name`에 씁니다. Chroma가 뒤에 임베딩 모델과 청크 파일 해시를 자동으로 붙이므로, 같은 접두사를 써도 컬렉션이 섞이지 않습니다. 접두사에 청크 버전을 넣는 이유는 컬렉션 목록만 보고 어느 버전인지 알기 위해서입니다. 지금 값 `rfp-structure-v2`가 이미 이 규칙을 따릅니다.

## 5. 질문셋: `V{번호}`

질문을 추가하거나 고쳐 정답이 바뀌면 번호를 올리고 `data/evaluation/v{번호}/`에 둡니다. 생성 평가는 질문셋 내용의 지문(`question_set_sha`)도 함께 기록하므로, 같은 번호 안에서 고친 경우도 비교 묶음이 나뉩니다.
