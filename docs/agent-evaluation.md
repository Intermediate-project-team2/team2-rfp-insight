# 에이전트 베이스라인 평가 (`evaluation/agent/agent_run.py`)

서버와 같은 에이전트 그래프(BACKLOG 5단계, `agent ⇄ tools → answer`)로 질문셋을 풀고, 생성 평가가 채점할 파일과 비용·도구 호출·검색·출처 기록을 남깁니다. 6단계(grade, rewrite, verify, abstain)를 만들기 전에 무엇이 필요한지 측정하려는 것입니다.

## 1. 한눈에 보기

```text
python -m evaluation.agent.agent_run --questions 질문셋.json                  LLM과 임베딩을 부름 (유료)
python -m evaluation.generation score --run 01-baseline --target agent 채점 모델을 부름 (유료)
python -m evaluation.agent.agent_run --summarize                             채점 결과로 실패 원인 다시 계산 (무료)

data/runs/01-baseline/
├── setting.toml             실험설정 파일 사본
├── retrieval/, generation/  같은 설정의 검색 평가와 생성 베이스라인 (다른 명령이 만듦)
└── agent/
    ├── answers.jsonl        답변과 모델에게 준 자료(contexts). 채점기가 읽음
    ├── run_info.json        실험 설정(모델, top_k, 색인 이름, commit, 반복 한도)과 node마다 LLM이 받은 지시문·도구 설명
    ├── agent_records.jsonl  문항마다 LLM 호출, 도구 호출, 검색 결과(점수 포함), metadata로 받은 예산·기간, 받은 고객사 프로필의 종류, 출처, 출처가 틀려 버린 답변
    ├── agent_summary.json   숫자만 든 요약
    └── judgments.jsonl 등   score가 만듦 (evaluation/generation/README.md)
```

에이전트의 검색 결과는 `retrieval/`이 아니라 `agent/`에 둡니다. 답변과 같은 실행에서 나온 기록이고, 검색어를 바꿔 여러 번 찾으므로 질문으로 한 번만 검색하는 `retrieval/`의 점수와 바로 비교할 수 없기 때문입니다.

| 파일 | 공유 |
|---|---|
| `answers.jsonl`, `agent_records.jsonl` | **안 함.** RFP 내용과 검색어가 들어 있습니다. `data/`는 Git에서 제외되어 있습니다 |
| `run_info.json`, `agent_summary.json` | 가능. 숫자, 설정, 지시문과 도구 설명만 들어 있습니다 |

### LLM이 받은 지시문과 도구 설명 (`run_info.json`의 `agent.llm_inputs`)

node(`agent`, `answer`)마다 그 node가 LLM을 처음 부를 때 넘긴 값을 적습니다. `score`가 `run_info.json`을 `summary.json`의 `run_info`에 그대로 옮기므로 채점 뒤에는 `summary.json`에서도 볼 수 있습니다.

| 칸 | 내용 |
|---|---|
| `system_prompt` | 지시문. `{today}`에 날짜를 채운, 모델이 받은 그대로입니다 |
| `tools` | 도구마다 이름, 설명(`description`), 인자의 형식과 설명(`parameters`). `agent`에만 있습니다 |
| `response_format` | 답변 형식(`AnswerDraft`)의 JSON schema. `answer`에만 있습니다 |

- 코드의 상수를 읽지 않고 모델 client로 넘어가는 값을 받아 적습니다(`agent_run.py`의 `NodeInputRecorder`). 도구의 docstring과 인자 설명이 모델에게 어떤 모양으로 가는지 여기서 확인합니다.
- 지시문의 오늘 날짜는 처음 푼 문항의 날짜입니다. 문항마다의 날짜는 `agent_records.jsonl`의 `today`에 있습니다.
- `answer`가 출처가 틀린 답변을 다시 쓰게 할 때 덧붙이는 message(`src/agents/prompts.py`의 `REWRITE_PROMPT`)는 적지 않습니다.
- `--resume`으로 이어서 실행해도 처음 적은 값을 그대로 둡니다. 그사이 지시문이나 도구를 고쳤는지는 검사하지 않으므로, 고쳤으면 설정 파일을 새 번호로 복사해 새 실험으로 실행합니다.
- commit하지 않은 수정이 있는 채로 실행하면 `git_commit`은 그 수정을 담지 못합니다. 이 칸은 그때도 실제로 넘긴 값을 적습니다.

서버 API 대신 그래프를 직접 부르는 이유는 API로는 아래 값을 알 수 없기 때문입니다. 그래프와 도구는 `src/main.py`의 `build_agent_graph`를 그대로 씁니다. 평가에서 바꾸는 것은 검색 범위와 오늘 날짜(`today`)뿐입니다.

- answer node의 LLM 호출 토큰. answer node는 응답을 message로 남기지 않습니다
- 모델에게 준 자료 전부(`contexts`). API는 출처만 돌려줍니다
- 맥락 유지 문항의 이전 assistant 답. API로는 질문만 넣을 수 있습니다
- 반복 한도. 서버에는 한도가 없습니다(`langgraph` 1.3.4의 기본값 10007)
- 질문한 날. 서버는 늘 실제 오늘을 지시문에 넣습니다

### 질문셋과 문서 범위

질문셋은 JSON 파일 경로(`--questions`)로 줍니다. 파일이 없거나 형식이 틀리면 LLM을 부르기 전에 멈춥니다.

| 질문셋(문항의 `version`) | 본문 검색과 metadata 조회 범위 | 쓰임 |
|---|---|---|
| `V0` | V0 문서 10건 | 같은 설정의 생성 베이스라인(단순 RAG)과 비교 |
| `V1`, 직접 만든 질문셋 | 전체 문서. 서버와 같음 | 실제 서비스와 같은 조건의 성능 |
| `AG-V0` | 공고 8건. 고객사 테이블은 좁히지 않음 | 에이전트 질문셋. 도구 선택, 행동(답함·근거 없음·되묻기), 고객사 프로필과 공고를 함께 쓰는 판단 |

V0와 AG-V0의 범위는 검색 평가, 생성 베이스라인과 같은 [corpus.py](../evaluation/corpus.py)에서 정합니다. 본문 검색만 좁히면 metadata 도구가 범위 밖의 공고를 찾아 오므로, `documents` 테이블을 읽을 때도 범위 안의 공고만 보이게 합니다. 공고 건수와 "값 미기재 N건"도 범위 안에서 셉니다.

### 에이전트 질문셋 (AG-V0)

[agent_v0_questions_50.json](../data/evaluation/agent/V0/agent_v0_questions_50.json) 50문항입니다. 필드, 유형, 채점 규칙은 [data/evaluation/agent/README.md](../data/evaluation/agent/README.md)에 있습니다. V0, V1과 다른 점은 세 가지입니다.

- **질문한 날(`as_of_date`)**: 공고 8건의 마감이 2024-04 ~ 2025-02라서 실제 오늘을 주면 모든 공고가 마감된 것으로 보입니다. `agent_run.py`의 `QuestionDate`가 문항마다 이 날짜를 지시문의 "오늘 날짜"와 고객사 도구의 기준일로 넣습니다. `as_of_date`가 없는 질문셋은 실제 오늘을 씁니다. 넣은 날짜는 `agent_records.jsonl`의 `today`에 남습니다.
- **필수 도구 종류(`expected_tools`)**: 도구 이름이 아니라 종류(`notices`, `retrieve`, `clients`, `calculate`)로 적습니다. 종류와 도구 이름의 짝은 `agent_run.py`의 `TOOL_KINDS`에 있습니다. 모르는 값이 있으면 LLM을 부르기 전에 멈춥니다.
- **기대 행동(`expected_behavior`)**: `answer`, `abstain`(근거가 없다고 답함), `ask_user`(답하기 전에 되물음). 지금 그래프는 늘 답변으로 끝나므로, 실제로 어떻게 행동했는지는 채점 모델이 `refused`와 `asked_user`로 판단합니다(`judge-v2`).

근거(`evidence`)는 공고(`doc_id`, `page`, `quote`)이거나 고객사 프로필(`client_id`, `field`, `quote`)입니다. 고객사 도구의 결과는 호출마다 인자와 함께 `contexts`에 `doc_id`가 `"고객사"`인 항목으로 들어가 채점 모델이 봅니다.

**질문셋을 직접 만들 때**
- `data/evaluation/` 아래에 둡니다. 데이터 폴더 안이면 `run_info.json`에 상대경로가 남아 다른 컴퓨터에서도 채점할 수 있습니다. 밖이면 절대경로가 남습니다.
- 문항 형식은 V1(`data/evaluation/v1/README.md`)이나 AG-V0(`data/evaluation/agent/README.md`)와 같습니다. 필수 칸은 [schema.py](../evaluation/generation/schema.py)의 `QUESTION_FIELDS`이고, 모든 문항에 같은 `version`을 적습니다. `V0`, `V1`, `AG-V0`가 아닌 새 이름(예: `AG-V1`)을 씁니다. 새 이름의 질문셋은 전체 문서에서 찾습니다.
- `category`에는 새 유형을 써도 됩니다. 유형별 요약에 그대로 나옵니다.
- `evidence`의 `doc_id`는 `documents` 테이블에, `client_id`는 `clients` 테이블에 있어야 합니다.
- 검색 라벨은 V0, V1만 지원합니다. 라벨이 없는 질문셋은 `retrieval`이 비고, 대신 정답 근거의 인용문이 LLM이 받은 자료에 있는지로 근거 발견(`evidence`)과 `failure_causes`를 계산합니다.

한 실험의 `agent/`에는 질문셋 하나의 결과만 둡니다. 다른 파일로 `--resume`하거나 그사이 파일 내용이 바뀌었으면 멈춥니다. 같은 설정을 두 질문셋으로 재려면 설정 파일을 새 번호로 복사합니다.

## 2. 준비

1. [Chroma 서버와 색인](development.md#chroma-서버와-색인)의 순서로 색인을 만듭니다. 실행기는 서버와 같은 설정 파일(`RFP_CONFIG_FILE`)로 같은 색인을 엽니다.
2. 실제 metadata CSV를 `documents` 테이블에 적재합니다([공고 메타데이터 적재](development.md#공고-메타데이터-적재)). 질문셋 근거의 공고가 테이블에 없으면 시작하지 않습니다. AG-V0처럼 고객사 근거가 있는 질문셋은 고객사 프로필도 적재합니다([고객사 프로필 적재](development.md#고객사-프로필-적재)).
3. `.env`에 `RFP_DATABASE_URL`(Compose의 db, 예: `localhost:5432`)과 `OPENAI_API_KEY`를 둡니다. Chroma는 `RFP_CHROMA_HOST`가 없으면 `localhost`로 연결합니다.
4. 검색 지표까지 보려면 질문셋 파일과 같은 폴더에 검색 라벨과 해시 파일이 있어야 합니다. V0는 저장소에 들어 있습니다. V1은 `v1_retrieval_labels.json`과 `v1_questions_50.sha256`을 `data/evaluation/v1/`에 둡니다([검색 평가](retrieval/retrieval-evaluation.md)). 없으면 검색 지표만 비워 두고 나머지는 계산합니다.

실행기는 컨테이너가 아니라 저장소 루트에서 호스트의 Python으로 실행합니다. 이미지에는 `evaluation/`이 들어 있지 않습니다.

## 3. 명령

```bash
# 유형마다 1문항씩 5문항만 먼저 실행해 비용과 동작을 확인
python -m evaluation.agent.agent_run --questions data/evaluation/v0/v0_questions_50.json --limit 5
python -m evaluation.generation score --run 01-baseline --target agent --limit 5
# 나머지 45문항을 이어서 실행
python -m evaluation.agent.agent_run --resume
# 채점(유료). 이미 채점한 5문항은 건너뜀. 사용법은 evaluation/generation/README.md
python -m evaluation.generation score --run 01-baseline --target agent
# 채점 결과를 넣어 요약을 다시 만듦(무료)
python -m evaluation.agent.agent_run --summarize

# 에이전트 질문셋(AG-V0): 유형이 7개이므로 7문항으로 먼저 확인
python -m evaluation.agent.agent_run --questions data/evaluation/agent/V0/agent_v0_questions_50.json --limit 7
```

다른 설정으로 실행할 때는 명령 앞에 `RFP_CONFIG_FILE=configs/02-top-k-9.toml`을 붙입니다. 실험 이름은 실험설정 파일 이름입니다([실험 이름 규칙](experiment-naming.md)).

| 옵션 | 뜻 |
|---|---|
| `--run ID` | 실험 이름. 기본값은 실험설정 파일 이름. 실행할 때 설정 파일 이름과 다르면 멈춥니다. `--summarize`에서는 다른 실험 이름도 쓸 수 있습니다 |
| `--questions 경로` | 질문셋 JSON 파일. 새로 실행할 때는 꼭 줍니다. `--resume`에서 생략하면 처음 실행한 파일을 쓰고, `--summarize`는 `run_info.json`에 적힌 파일을 씁니다 |
| `--changed 글` | 이 실험에서 바꾼 것 한 줄. `compare` 표에 나옵니다. 기본값은 "5단계 그래프 베이스라인" |
| `--limit N` | N문항만. 질문셋의 유형을 돌아가며 고릅니다(V0, V1은 F, S, M, N, C의 5개, AG-V0는 7개) |
| `--qid ID` | 이 문항만. 여러 번 쓸 수 있습니다. `--limit`과 같이 쓸 수 없습니다 |
| `--recursion-limit N` | 그래프 step 한도. 기본값 25. agent와 tools를 한 번 오가면 2 step이므로 도구 호출로는 약 12번입니다 |
| `--resume` | 이미 있는 `agent/` 폴더에서 끝내지 않은 문항만 이어서 실행 |
| `--yes` | 비용 확인을 묻지 않고 진행 |
| `--summarize` | LLM을 부르지 않고 `agent_records.jsonl`로 `agent_summary.json`만 다시 만듦 |

- 결과가 나온 뒤 실험설정 파일을 고치면 `setting.toml`과 달라져 시작하지 않습니다. 에이전트의 프롬프트나 그래프는 설정 파일에 없으므로, 바꿔서 다시 측정할 때는 새 번호의 설정 파일(예: `03-prompt-2`)을 만듭니다.
- 문항마다 새 thread에서 실행합니다. 맥락 유지 문항은 `history`를 user, assistant message로 먼저 넣고 질문합니다.
- 문항 하나가 끝날 때마다 바로 저장합니다. 중간에 멈추면 `--resume`으로 이어서 실행합니다.
- 반복 한도를 넘으면(`recursion_limit`) 그 문항은 생성 실패로 기록하고 다음 문항으로 갑니다. 그때까지 받은 도구 결과는 `contexts`에 남습니다.
- 답변의 번호와 출처가 맞지 않거나 도구 결과에 없는 출처를 인용하면 서버와 같이 `answer`가 한 번 다시 씁니다. 버린 답변은 `agent_records.jsonl`의 `rejected_drafts`에 이유, 본문, `source_id`, 틀린 종류(`marker_mismatch`, `unknown_source`)와 함께 남습니다. 두 번 다 틀리면 생성 실패(`answer_format`)이고, 오류 칸에는 횟수와 마지막 이유만 씁니다.
- 인증 실패, 권한 없음, 사용 한도 초과는 다음 문항도 실패하므로 실행 전체를 멈춥니다. 그 문항은 기록하지 않으므로 `--resume`으로 다시 실행할 수 있습니다.
- 오류는 종류만 기록합니다. OpenAI의 오류 문구에는 API key 일부가 들어 있을 수 있습니다.
- LangSmith 기록(`LANGSMITH_TRACING` 등)이 켜져 있으면 시작하지 않습니다. 채점기와 같은 규칙입니다.

## 4. 요약 지표 (`agent_summary.json`)

전체(`overall`), 유형별(`by_category`), 시나리오별(`by_scenario`, 문항에 `scenario`가 있을 때)로 같은 항목을 계산합니다. 실행이 끝나면 유형마다 한 줄씩 터미널에도 보여 줍니다.

| 항목 | 뜻 | 6단계에서 근거가 되는 장치 |
|---|---|---|
| `errors` | 오류 종류별 문항 수(`recursion_limit`, `answer_format`, `other`) | 도구 호출 한도(Case 12), verify(Case 13) |
| `answer_rewrites` | 출처가 틀려 다시 쓴 문항 수와 비율, 다시 써서 저장된 문항(`recovered`), 두 번 다 틀린 문항(`failed`), 틀린 종류별 버린 답변 수 | verify(Case 13) |
| `tool_calls`, `tool_calls_by_name`, `searches` | 문항마다 도구 호출 수와 검색 수의 평균, 중앙값, 최대 | 도구 호출 한도(Case 12)의 값 |
| `llm_calls`, `llm_calls_by_node`, `input_tokens`, `output_tokens` | LLM 호출 수와 토큰. node별(`agent`, `answer`)로도 셉니다 | grade를 넣으면 늘어날 비용의 기준 |
| `latency_sec` | 질문부터 답변까지 걸린 시간(초) | |
| `citations.answers_with_citation` | 답해야 하는 문항 중 출처가 하나 이상 있는 답변 비율 | |
| `citations.citations_with_quote` | quote가 있는 출처 비율 | |
| `citations.citation_doc_in_evidence` | 출처의 공고가 정답 근거의 공고인 비율 | verify(Case 13) |
| `citations.citation_page_in_evidence` | 출처 chunk의 쪽 범위 안에 정답 근거의 쪽이 있는 비율. 인용한 공고의 정답 근거에 쪽이 모두 적혀 있는 출처만 셉니다. V0 근거에는 쪽이 모두 있습니다. V1 근거는 대부분 쪽이 비어 있어 `of`(대조한 출처 수)가 작으므로 함께 봅니다 | verify(Case 13) |
| `citations.citation_client_in_evidence` | 고객사 프로필을 가리킨 출처가 정답 근거와 같은 고객사, 같은 종류(`clients`, `qualifications`, `projects`, `staff`)인 비율 | verify(Case 13) |
| `citations.no_answer_citations` | 문서에 없는 질문(`no_answer`, `abstain`)의 답변에 붙은 출처 수 | grade, abstain(Case 11) |
| `retrieval.first_search_recall` | 첫 검색만으로 찾은 필수 근거의 비율. LLM이 한 번에 함께 부른 검색은 모두 첫 검색으로 칩니다. `evidence_recall`과의 차이가 추가 검색으로 더 찾은 만큼입니다 | grade, rewrite(Case 11) |
| `retrieval.evidence_recall` | 에이전트가 검색한 chunk 전체에 필수 근거가 들어 있는 비율. 검색 라벨이 있을 때만 | grade, rewrite(Case 11) |
| `retrieval.evidence_found` | 본문 검색이나 metadata에서 찾은 필수 근거의 비율. 본문을 검색하지 않은 문항도 넣습니다. metadata는 LLM이 받은 예산과 정답 인용의 금액이 같거나, 사업기간 문구가 정답 인용 안에 있을 때 찾은 것으로 봅니다 | grade, rewrite(Case 11) |
| `retrieval.document_hit_rate` | 검색한 chunk에 정답 공고가 있는 비율 | |
| `retrieval.not_searched` | 라벨은 있지만 본문을 한 번도 검색하지 않은 문항 수(metadata만으로 답함 등). 다른 검색 지표의 분모에서 뺍니다 | |
| `retrieval.first_searched_chunks`, `retrieval.searched_chunks` | 첫 검색과 전체 검색에서 받은 chunk 수. 많이 볼수록 재현율이 유리하므로 함께 봅니다 | |
| `failure_causes` | 채점에서 실패한 문항을 "필수 근거를 검색이나 metadata에서 모두 찾았는데 실패"(`failed_with_evidence`, 생성 쪽), "근거를 못 찾음"(`failed_without_evidence`, 검색 쪽), "근거를 못 찾았고 본문을 검색하지도 않음"(`failed_without_search`, 도구 선택 쪽)으로 나눔. 근거를 대조할 수 없는 문항은 `failed_unlabeled`. 채점 뒤 `--summarize`로 계산. 에이전트 질문셋은 아래 표를 따름 | 어디를 고칠지 |

검색 라벨이 없는 질문셋과 에이전트 질문셋(문항에 `expected_tools`가 있음)에서는 아래 항목을 더 계산합니다. 해당하지 않으면 `null`입니다.

| 항목 | 뜻 | 읽는 법 |
|---|---|---|
| `evidence.found`, `evidence.all_found` | 정답 근거 중 LLM이 받은 것의 비율(문항 평균)과, 모두 받은 문항 수. 검색 라벨이 없는 질문셋에서 `retrieval` 대신 계산 | 낮으면 검색이나 조회 쪽 |
| `evidence.by_kind` | 근거 종류별로 받은 비율. `notice_quote`는 인용문이 그 공고의 자료(`answers.jsonl`의 `contexts`)에 있는지 공백을 지우고 대조, `notice_metadata`는 그 공고를 metadata 도구로 받았는지, `client`는 그 고객사의 그 종류(`field`)를 받았는지 | 본문 검색, metadata 조회, 고객사 조회 중 어디가 약한지 |
| `tool_selection.required_tools_called`, `missing_by_kind` | `expected_tools`의 종류를 모두 오류 없이 부른 문항 수와, 안 부른 종류별 문항 수 | 도구 선택 |
| `tool_selection.targets_found` | 정답 근거의 공고와 고객사가 도구 인자나 결과에 모두 나온 문항 수 | 대상을 맞게 골랐는지 |
| `tool_selection.extra_calls_by_kind`, `duplicate_calls` | 필수가 아닌 종류를 부른 호출 수, 같은 문항에서 이름과 인자가 같은 호출을 다시 한 횟수. 실패가 아니라 효율 | 도구 호출 한도(Case 12) |
| `tool_selection.questions_with_error_call`, `error_calls_by_name` | 오류로 끝난 호출(없는 도구, 틀린 인자)이 있는 문항 수와 도구별 횟수 | 도구 설명을 고칠 곳 |
| `tool_selection.no_tool_questions` | 도구를 쓰지 않아야 하는 유형(`NT`: 인사, 기능 문의)에서 도구를 부르지 않은 문항 수와 호출 수 분포. `expected_tools`가 `[]`인 되묻기 문항은 세지 않습니다 | 불필요한 호출 |
| `behavior.expected_vs_actual` | 기대 행동(`answer`, `abstain`, `ask_user`) × 실제 행동의 문항 수. 실제 행동은 채점 모델의 `asked_user`, `refused`로 정하고, 생성 실패나 채점 못 함은 `none`. 채점 뒤 `--summarize`로 계산 | `abstain → answer`는 지어낸 답, `answer → abstain`은 과한 기권, `ask_user → answer`는 되묻기 누락, `answer → ask_user`는 과한 되묻기. abstain(6단계)과 되묻기(7단계)를 만들 근거 |
| `behavior.conclusion_correct` | `answer` 문항 중 결론(첫 `key_facts`)을 말했고 `must_not`에 걸리지 않은 문항 수. 에이전트 질문셋만 | 판정(가능·불가)은 맞았는데 해결책이 모자란 문항과 판정부터 틀린 문항을 나눔 |
| `tokens.agent_input_tokens_per_call` | agent node 호출 한 번의 입력 토큰 평균. 도구 결과가 쌓일수록 커짐 | 도구 결과를 줄일지 |
| `tokens.tokens_per_success`, `failed_token_share` | 채점한 문항에 쓴 토큰(입력 + 출력)을 성공한 문항 수로 나눈 값과, 그중 실패한 문항에 쓴 비율. 채점 뒤 `--summarize`로 계산 | 성공 한 건의 값 |
| `multi_tool_ratio` (맨 위) | 여러 도구 문항(`MT`)의 도구 호출 수, LLM 호출 수, 토큰, 시간 평균을 단순 문항(`SS`, `SC`, `SR`, `NT`)의 평균으로 나눈 값 | 복잡한 질문이 몇 배 드는지 |

에이전트 질문셋의 `failure_causes`는 도구 선택 → 근거 찾기 → 판단·생성 순서로 나눕니다.

| 값 | 뜻 |
|---|---|
| `failed_missing_tool` | 필수 도구 종류를 부르지 않음 |
| `failed_without_evidence` | 필수 도구는 불렀지만 정답 근거를 다 받지 못함 |
| `failed_with_evidence` | 근거를 다 받았거나 근거가 필요 없는 문항(되묻기, 도구 없음 등)인데 실패. 판단이나 답변 쪽 |

- 근거 발견은 인용문이 chunk 두 개에 걸쳐 있으면 받았어도 못 찾은 것으로 나옵니다. `failed_without_evidence`인 문항은 `agent_records.jsonl`의 `searches`를 함께 봅니다.
- 유형마다 5문항이라 1문항이 20%p입니다. 유형별, 시나리오별 값은 비율보다 문항 수(`count`, `of`)로 봅니다.
- 검색 지표는 검색 평가(`evaluation.retrieval.experiment`)와 다릅니다. 검색 평가는 질문으로 한 번만 검색하고, 여기서는 에이전트가 고른 질의와 `doc_ids`로 부른 검색을 모두 합칩니다. K는 그 문항에서 검색한 chunk 수입니다.
- 정답·실패 판정과 `refused`, `faithful`은 채점기의 `summary.json`에 있습니다. 문서에 없는 질문에 지어낸 답을 했는지는 그쪽의 `must_not_hit`, `faithful`로 봅니다. `summary.json`의 정확성과 충실성은 `answer` 문항(AG-V0는 40문항)으로, 올바른 거절은 `abstain` 문항(5문항)으로 계산하고, `ask_user` 문항은 `success_by_category`의 `AC`에만 나옵니다.
- 성공 1건당 비용은 `summary.json`의 생성 비용(`cost_usd.generation`)을 성공한 문항 수로 나눠 구합니다. `agent_summary.json`에는 단가를 넣지 않고 토큰만 둡니다.

## 5. 비용과 반복

- 팀 전체 OpenAI 한도는 $20입니다. 생성과 채점 모두 `--limit 5`로 먼저 비용을 잽니다.
- 생성 비용은 `configs/generation_judge.json`의 `prices_per_1m_tokens`에 있는 생성 모델(`gpt-6-luna`)의 단가로 채점기 요약에 계산됩니다. 캐시 할인은 반영하지 않습니다.
- V0, V1은 유형별 10문항이라 1문항이 10%p입니다. 같은 조건으로 2~3번 실행해 흔들림을 먼저 보고, 개선 전후는 같은 조건으로 비교합니다. 한 실험의 `agent/`에는 결과를 하나만 두므로, 반복할 때도 설정 파일을 새 번호로 복사합니다. `run_info.json`에 commit, 설정 파일, 색인 이름, 반복 한도, 지시문과 도구 설명이 남습니다.
