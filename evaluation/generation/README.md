# 생성 평가 (`evaluation/generation/`)

RAG가 만든 답변을 채점 모델(`gpt-6.1-terra`)로 채점하고, 지표를 요약하고, 실험끼리 비교하는 코드입니다.
채점 모델은 "답변이 어떤 핵심 내용(`key_facts`)을 말했는지, 자료에 없는 말을 했는지" 같은 판단만 하고, 점수와 성공 여부는 코드가 계산합니다.
평가지표의 뜻은 V1 질문셋 설명(`data/evaluation/v1/README.md`)과 같습니다.

## 1. 한눈에 보기

```text
data/evaluation/v0/v0_questions_50.json        질문셋 (V0. V1은 v1/v1_questions_50.json)
data/runs/{실험 이름}/generation/               실험 하나 = 폴더 하나 (예: runs/01-baseline/generation/)
├── answers.jsonl      ← baseline.py가 만듦: 답변과 모델에게 준 자료
├── run_info.json      ← baseline.py가 만듦: 실험 설정
├── overrides.jsonl    ← 사람이 고친 채점 (선택)
├── judgments.jsonl    → score가 만듦: 문항별 채점 결과
├── failures.md        → score가 만듦: 실패한 답변 모음
└── summary.json       → score가 만듦: 숫자만 든 요약
configs/generation_judge.json                  채점 모델, 단가, 예산
```

에이전트의 답변(`python -m evaluation.agent.agent_run`, [사용법](../../docs/agent-evaluation.md))은 같은 형식으로 `data/runs/{실험 이름}/agent/`에 있습니다. `--target agent`를 주면 `generation/` 대신 그 폴더를 채점합니다.

| 파일 | 공유 |
|---|---|
| `answers.jsonl`, `judgments.jsonl`, `failures.md`, `overrides.jsonl` | **안 함.** RFP 내용이 들어 있습니다. `data/`는 Git에서 제외되어 있습니다 |
| `summary.json`, `compare` 출력 | 가능 (노션·보고서). 숫자와 설정만 들어 있습니다 |

> `run_info.json`의 내용(`changed` 포함)은 `summary.json`에 그대로 복사됩니다. **`run_info.json`에는 RFP 내용을 적지 마세요.**

## 2. 입력 파일 형식

모든 파일은 UTF-8로 저장합니다(BOM이 있어도 됩니다).

### `answers.jsonl`: 한 줄에 문항 하나

```json
{"qid": "V1-F-01", "answer": "사업 기간은 계약일로부터 8개월입니다.", "contexts": [{"chunk_id": "R999#0007", "doc_id": "R999", "text": "(검색된 조각의 글)"}], "model": "gpt-6-luna", "latency_sec": 3.2, "input_tokens": 1830, "output_tokens": 95, "error": null}
```

| 필드 | 필수 | 설명 |
|---|---|---|
| `qid` | 예 | 질문셋의 문항 번호 |
| `answer` | 예 | 최종 답변. 생성에 실패하면 `null` |
| `contexts` | 예 | 모델에게 준 자료 **전부**. 항목은 `{"chunk_id", "doc_id", "text"}`. 도구를 여러 번 불렀다면 받은 것을 모두 넣고, 메타데이터·요약 도구의 결과는 `chunk_id`를 `null`로 둡니다 |
| `error` | 예 | 생성 실패 메시지. 성공하면 `null` |
| `model` | 아니요 | 생성 모델 이름. 단가를 알면 생성 비용을 계산합니다 |
| `latency_sec` | 아니요 | 질문을 보낸 순간부터 답변이 끝날 때까지(초) |
| `input_tokens`, `output_tokens` | 아니요 | LLM을 여러 번 불렀다면 합계. 모르면 `null` |
| `technique` | 아니요 | 켠 [답변 생성 기법](techniques/README.md)이 남긴 기록. 예: `{"search_query": "다시 쓴 질문"}`. 채점에는 쓰지 않습니다 |

- `question`, `history`는 넣지 않습니다. 코드가 `qid`로 질문셋에서 찾습니다.
- 질문셋에 있는데 답변 파일에 없는 문항은 "생성 실패"로 셉니다.
- 값의 종류가 틀리면(예: `latency_sec`를 `"3.2초"`처럼 글자로 씀) 몇 번째 줄의 어느 필드인지 알려 주고 채점 전에 멈춥니다.
- **정답 근거 방식(`gold`)의 `contexts`**: 질문셋의 `evidence`마다 항목을 하나씩 만듭니다. `doc_id`는 `evidence.doc_id`, `text`는 `evidence.quote`, `chunk_id`는 `null`입니다. 정보가 없는 질문(`no_answer`)은 `evidence`가 비어 있으므로 `absence_check.near_miss_evidence`의 `quote`를 같은 방식으로 넣습니다.

### `run_info.json`: 실험 설정

```json
{"run_id": "01-baseline", "created_at": "2026-12-18T10:00:00", "question_set": "V1", "context_mode": "retrieved",
 "changed": "첫 기준 실험", "generation": {"temperature": 0}, "retrieval": {"top_k": 5}}
```

| 필드 | 설명 |
|---|---|
| `run_id` | 실험 이름과 같게. 실험 이름은 실험설정 파일 이름입니다([실험 이름 규칙](../../docs/experiment-naming.md)) |
| `created_at` | 실험한 날짜·시각. 반드시 `2026-12-18T10:00:00` 형식(`YYYY-MM-DDTHH:MM:SS`, 시간대 없음)이어야 하고, 다른 형식이면 오류가 납니다. `compare`가 이 순서로 기준 실험을 정합니다. Python에서는 `datetime.now().isoformat(timespec="seconds")`로 만들 수 있습니다 |
| `question_set` | 질문셋 이름. 문항의 `version`과 같음(`"V0"`, `"V1"`, 직접 만든 이름) |
| `question_data.path` | (선택) 질문셋 파일 위치. `RFP_DATA_DIR` 기준 상대경로. 있으면 채점기가 이 파일을 읽고, 없으면 `question_set`이 `V0`, `V1`일 때만 정해진 위치에서 찾습니다 |
| `context_mode` | `"gold"`(정답 근거 방식) 또는 `"retrieved"`(검색까지 하는 전체 방식) |
| `changed` | 이 실험에서 바꾼 것 한 줄. `compare` 표에 나옵니다 |

이 5개 말고는 이름을 자유롭게 정해도 됩니다. 코드는 해석하지 않고 `summary.json`에 옮기기만 합니다.

### `overrides.jsonl`: 사람이 고친 채점 (선택)

"채점 못 함"을 사람이 채우거나, 채점 모델과 생각이 다를 때 사람 판단을 쓰려고 만듭니다.

```json
{"qid": "V1-S-04", "refused": false, "must_not_hit": false, "matched_key_facts": [1, 2], "faithful": true, "context_kept": null, "by": "재원", "note": "채점 모델 형식 오류 2회"}
```

- 필수: `qid`, `refused`, `must_not_hit`, `matched_key_facts`, `faithful`, `context_kept`. 선택: `reason`, `unsupported_claims`, `asked_user`(되물었는지. 없으면 `false`), `by`, `note`
- 이 파일에 있는 문항은 채점 모델에게 보내지 않습니다. 고친 뒤 `score --no-call`로 요약만 다시 만들 수 있습니다.
- `estimate`와 `score`는 시작할 때 이 파일을 모두 검사합니다. 번호가 `key_facts` 범위를 벗어나는 등 틀린 값이 있으면 예상 비용을 보여 주거나 채점 모델을 부르기 전에 멈춥니다.

## 3. 명령

저장소 폴더에서 실행합니다. `.env`에 `OPENAI_API_KEY`가 있어야 `score`가 채점 모델을 부를 수 있습니다.

```powershell
.venv\Scripts\python -m evaluation.generation estimate --run 01-baseline
.venv\Scripts\python -m evaluation.generation score --run 01-baseline --limit 5
.venv\Scripts\python -m evaluation.generation score --run 01-baseline --budget 1.0
.venv\Scripts\python -m evaluation.generation compare
```

| 명령 | 하는 일 | 돈 |
|---|---|---|
| `estimate --run ID` | 예상 비용만 보여 줍니다 | 안 듦 |
| `score --run ID` | 예상 비용을 보여 주고 `진행할까요? (y/N)`에 y면 채점합니다. 끝나면 `summary.json`, `failures.md`를 만듭니다 | 듦 |
| `compare` | 모든 실험의 `summary.json`을 표로 비교하고 V1 판정을 보여 줍니다 | 안 듦 |

`score` 옵션:

| 옵션 | 뜻 |
|---|---|
| `--target 대상` | `generation`(생성 베이스라인, 기본값) 또는 `agent`(에이전트) |
| `--limit N` | N문항만. 유형(F, S, M, N, C)을 돌아가며 고릅니다. 처음에 5문항으로 실제 비용을 재 보세요 |
| `--budget USD` | 이번 실행의 비용 상한. 없으면 설정 파일의 `default_budget_usd` |
| `--yes` | 묻지 않고 진행 |
| `--rescore` | 기존 `judgments.jsonl`을 `judgments.{날짜-시각}.bak.jsonl`로 백업하고 처음부터 다시 채점. 백업은 "진행할까요?"에 허락한 뒤에 하므로, 취소하면 기존 결과가 그대로 남습니다. 파일 전체를 다시 채점하므로 `--limit`, `--no-call`과 같이 쓸 수 없습니다 |
| `--no-call` | 채점 모델을 부르지 않고 요약만 다시 만듦. 키가 필요 없습니다. 답변·질문셋·`overrides.jsonl`이 바뀌어 다시 채점해야 하는 문항이 있으면 경고하고, 그 문항은 요약에서 "아직 채점 안 함"으로 셉니다(V1 판정 보류) |

`estimate`도 `--target`, `--limit`, `--rescore`를 받습니다(둘을 같이 쓸 수는 없습니다).

- **이어서 채점**: 결과는 문항마다 바로 저장됩니다. 상한에 걸리거나 Ctrl+C로 멈춰도 다시 실행하면 남은 문항만 채점합니다(돈을 두 번 내지 않습니다).
- **답변을 다시 만들면**: 채점 결과에 그때 채점한 답변의 지문(`answer_sha`, 답변 글과 근거로 만든 해시)이 함께 저장됩니다. 같은 실험 폴더의 `answers.jsonl`을 바꾸면 지문이 다른 문항만 다시 채점하고, `답변이나 채점 기준(질문셋)이 바뀐 문항 N개는 다시 채점합니다`라고 알려 줍니다. 응답 시간·토큰 수만 바뀐 것은 다시 채점하지 않습니다. 지문이 없는 옛 결과도 다시 채점합니다.
- **요약에는 지금 입력과 맞는 판정만 씁니다**: 다시 채점하지 않은 문항(`--no-call`, 비용 상한 등)에는 옛 판정이 남습니다. 답변을 다시 만든 문항(생성 실패였던 문항 포함), `overrides.jsonl`에서 줄을 지운 문항, 정답셋을 고친 문항의 옛 판정은 `summary.json`과 `failures.md`에 쓰지 않고 "아직 채점 안 함"으로 세며, V1 판정은 보류됩니다. `--no-call` 없이 다시 실행하면 그 문항만 채점합니다.
- **정답셋(질문셋)을 고치면**: 채점 결과에 그때 쓴 문항의 지문(`question_sha`, 질문·모범 답안·key_facts·must_not 등 문항의 칸으로 만든 해시)도 저장됩니다. 문항을 고치면 그 문항만 다시 채점합니다. 다시 채점하지 않은 문항(`--no-call`, 비용 상한 등)은 옛 기준의 점수라서 요약에 쓰지 않고 "아직 채점 안 함"으로 세며, V1 판정은 보류됩니다. `evidence`, `absence_check`, `answerable`, `review_note`, 에이전트 질문셋의 `scenario`, `as_of_date`, `expected_tools`처럼 채점에 쓰지 않는 칸은 바꿔도 다시 채점하지 않습니다(정답 근거 방식에서 `evidence`가 바뀌면 `contexts`가 달라지므로 답변 지문 쪽에서 다시 채점됩니다). 다시 채점하지 않은 문항은 `failures.md`에도 "아직 채점 안 함"으로 나옵니다.
- **채점 모델 설정이 바뀌면**: 기존 결과와 채점 모델·추론 단계·프롬프트 버전이 다르면 섞이지 않게 멈춥니다. `--rescore`로 다시 채점하세요. 프롬프트는 `judge-v2`입니다(에이전트 질문셋의 `abstain`, `ask_user`와 되묻기 판단을 더함). `judge-v1`으로 채점한 실행은 이미 만든 `summary.json`을 `compare`가 그대로 읽고, `judge-v2` 결과와는 다른 표에 나옵니다. 다만 `estimate`와 `score`는 `--no-call`이어도 멈춥니다. `judge-v1` 실행에 `overrides.jsonl` 줄을 더하는 등 요약을 다시 만들려면 `--rescore`로 전부 다시 채점해야 하고, 채점 비용이 듭니다.
- **오류**는 `오류: …` 한 줄로 나오고 종료 코드는 1입니다.

## 4. 판정 규칙 (`compare`)

- 질문셋, 채점 모델, 추론 단계, 프롬프트 버전, 자료 방식이 **모두 같은 실험끼리만** 비교합니다. 질문셋은 이름(V1)뿐 아니라 내용의 지문(`question_set_sha`)까지 같아야 합니다. 정답셋을 고치기 전과 후의 실험은 다른 표에 나오고, 제목에 지문 앞 8자리가 붙습니다(예: `## V1 (a1b2c3d4)`).
- 묶음에서 처음 실험이 **기준**입니다. 그다음은 모든 유형에서 `성공 수 ≥ 앞선 실험들의 최고 기록 − 1`이면 **통과**, 아니면 **실패**입니다. 허용 차이 1은 설정 파일의 `v1_pass_margin`입니다.
- **최고 기록은 기준과 통과한 실험에서만** 올립니다. 실패한 실험의 점수가 다음 실험의 기준이 되지 않게 하려는 것입니다. 실패한 실험의 점수도 표에는 그대로 나옵니다.
- 에이전트의 실험은 같은 표에 `01-baseline (agent)`처럼 나오지만, **기준과 최고 기록은 생성 베이스라인과 따로** 둡니다. 에이전트의 점수가 생성 베이스라인의 판정을 바꾸지 않습니다.
- 채점 못 한 문항이 있거나 답변 파일에서 빠진 문항이 있는 실험은 **보류**이고, 최고 기록에도 넣지 않습니다.
- 맨 아래에 **지금까지 채점에 쓴 돈**(모든 실험의 채점 비용 합계, 다시 채점한 비용 포함)이 나옵니다.

## 5. 비용 주의

- 팀 전체 OpenAI 한도는 $20이고, 넘으면 키가 비활성화됩니다. 채점 전에 `estimate`로 비용을 확인하세요.
- `configs/generation_judge.json`의 단가는 2026-12-22에 [OpenAI 가격표](https://developers.openai.com/api/docs/pricing)의 표준 요금으로 확인했습니다. 캐시 요금은 넣지 않아 실제 청구액과 조금 다를 수 있습니다. 모델을 바꾸면 단가와 확인한 날짜(`prices_checked_at`)를 함께 고칩니다. 날짜가 `null`이면 비용 옆에 `(단가 미확인)`이 붙습니다.
- 예상 비용은 "출력이 한도(`max_output_tokens`)까지 나온다"고 보고 계산한 최대값입니다. 실제는 보통 더 적습니다.
- 채점 모델의 추론 단계(`reasoning_effort`)는 가장 싼 `none`입니다. 올리면 추론 토큰도 출력 비용이 되고 출력 한도에 포함되므로, `max_output_tokens`도 함께 올려야 합니다.
- 생성 비용은 `prices_per_1m_tokens`에 그 모델의 단가가 있을 때만 계산합니다.

## 6. 그 밖에

- LangSmith 기록(`LANGSMITH_TRACING`, `LANGSMITH_TRACING_V2`, `LANGCHAIN_TRACING`, `LANGCHAIN_TRACING_V2` 중 하나라도)이 켜져 있으면 채점을 거부합니다. 채점 내용(RFP)이 외부로 기록되지 않게 하려는 것입니다.
- 테스트는 실제 API를 부르지 않습니다: `.venv\Scripts\python -m pytest tests/test_generation_eval_*.py`
- 예시의 값은 모두 지어낸 것입니다.
