# 에이전트 베이스라인 평가 (`evaluation/agent/agent_run.py`)

서버에서 구동되는 에이전트 그래프와 똑같은 그래프로 질문 세트를 풀고, 비용·도구 호출·검색·출처 기록을 파일로 남깁니다. 

## 1. 에이전트 평가 따라하기

### 1.1. 사전 준비

1. 질문 세트를 준비한다.
   - 예시: 
     ```text
     data/evaluation/agent/v0/agent_v0_questions_50.json
     ```
2. TOML 파일을 준비한다.
   - 예시:
     ```text
     configs/25-agent-baseline-v1-trim-ocr-structure-v2.toml
     ```
     ```toml
     [chunking]
     method = "structure_v2"
     path = "processed/chunks/v1-trim-ocr-structure-v2/structure_chunks.jsonl"
     
     [vectorstore]
     collection_name = "rfp-v1-trim-ocr-structure-v2"
     ```
3. .env를 수정한다.
   ```text
   RFP_CONFIG_FILE=            # 새로 만든 TOML 파일을 가리켜야 함
   RFP_DATABASE_URL=           # localhost:5432를 가리켜야 함
   OPENAI_API_KEY=             # 동작하는 실제 API Key를 넣어야 함
   RFP_SESSION_SECRET=         # docker compose 명령을 실행하려면 있어야 함
   ```
4. 청크 파일, 가상 고객사 파일, 메타데이터 파일을 준비한다.
   - 예시:
     ```text
     data/processed/chunks/v1-trim-ocr-structure-v2/structure_chunks.jsonl
     data/raw/clients_profiles.csv
     data/parsed/final/metadata_98.csv
     ```
5. DB를 켜고 공고 메타데이터, 고객사 프로필을 적재한다.
   - 예시:
     ```bash
     compose up -d --wait db     # DB만 켜기
     python -m src load-documents --file data/parsed/final/metadata_98.csv
     python -m src load-clients --file data/raw/clients_profiles.csv
     ```
6. 공유 Chroma에 연결한다.
   - 예시:
     ```bash
     ssh -N -L 8000:127.0.0.1:18000 rfp-vm
     ```

### 1.2. 에이전트로 답변 생성하기

생성

- 예시: `category`별로 1개씩, 총 7개만 생성하기
  ```bash
  python -m evaluation.agent.agent_run --questions data/evaluation/agent/v0/agent_v0_questions_50.json --limit 7
  ```
- 예시: 이어서 전체 모두 생성하기
  ```bash
  python -m evaluation.agent.agent_run --questions data/evaluation/agent/v0/agent_v0_questions_50.json --resume
  ```
- 예시: 한 번에 전체 문항 모두 생성하기
  ```bash
  python -m evaluation.agent.agent_run --questions data/evaluation/agent/v0/agent_v0_questions_50.json
  ```
- 생성되는 파일
  ```text
  data/runs/25-agent-baseline-v1-trim-ocr-structure-v2/
      ├── setting.toml             실험설정 파일 사본
      └── agent/
          ├── answers.jsonl        답변과 모델에게 준 자료(contexts). 채점기가 읽음
          ├── run_info.json        실험 설정(모델, top_k, 색인 이름, parent-child 검색의 parent 파일과 `candidate_k`, commit, 반복 한도, 질문셋 파일)과 node마다 LLM이 받은 지시문·도구 설명
          ├── agent_records.jsonl  문항마다 LLM 호출, 도구 호출, 검색 결과, 출처, 버린 답변
          └── agent_summary.json   숫자만 든 요약
  ```
  - `setting.toml`, `run_info.json`은 "진행할까요?"에 `y`로 답한 뒤에 만듭니다.
  - `answers.jsonl`, `agent_records.jsonl`은 문항 하나가 끝날 때마다 한 줄씩 늘어납니다.
  - `agent_summary.json`은 실행이 끝까지 갔을 때 만듭니다. 중간에 멈췄으면 `--resume`으로 끝내거나 `--summarize`로 만듭니다.
- 인자 설명
  
  | 옵션                    | 뜻                                                                                                         |
  | --------------------- | --------------------------------------------------------------------------------------------------------- |
  | `--run ID`            | 실험 이름. 기본값은 실험설정 파일 이름. 실행할 때 설정 파일 이름과 다르면 멈춥니다. `--summarize`에서는 다른 실험 이름도 쓸 수 있습니다                     |
  | `--questions 경로`      | 질문셋 JSON 파일. 새로 실행할 때는 꼭 줍니다. `--resume`에서 생략하면 처음 실행한 파일을 쓰고, `--summarize`는 `run_info.json`에 적힌 파일을 씁니다 |
  | `--changed 글`         | 이 실험에서 바꾼 것 한 줄. `compare` 표에 나옵니다. 기본값은 "5단계 그래프 베이스라인"                                                  |
  | `--limit N`           | N문항만. 질문셋의 유형을 돌아가며 고릅니다(V0, V1은 F, S, M, N, C의 5개, AG-V0는 7개)                                            |
  | `--qid ID`            | 이 문항만. 여러 번 쓸 수 있습니다. `--limit`과 같이 쓸 수 없습니다                                                              |
  | `--recursion-limit N` | 그래프 step 한도. 기본값 25. agent와 tools를 한 번 오가면 2 step이므로 도구 호출로는 약 12번입니다                                     |
  | `--resume`            | 이미 있는 `agent/` 폴더에서 끝내지 않은 문항만 이어서 실행                                                                     |
  | `--yes`               | 비용 확인을 묻지 않고 진행                                                                                           |
  | `--summarize`         | LLM을 부르지 않고 `agent_records.jsonl`로 `agent_summary.json`만 다시 만듦                                            |
  

### 1.3. LLM-as-a-judge 채점하기

1. 채점
   - 예시: 7개 문항 예상 비용만 확인하기: 실제 LLM 호출 없음. 비용 무료. 
     ```bash
     python -m evaluation.generation estimate --run 25-agent-baseline-v1-trim-ocr-structure-v2 --target agent --limit 7
     ```
   - 예시: 전체 문항 예상 비용 확인하기: 실제 LLM 호출 없음. 비용 무료. 
     ```bash
     python -m evaluation.generation estimate --run 25-agent-baseline-v1-trim-ocr-structure-v2 --target agent
     ```
   - 예시: 7개 문항 채점하기: 실제 LLM 호출. 비용 부과.
     ```bash
     python -m evaluation.generation score --run 25-agent-baseline-v1-trim-ocr-structure-v2 --target agent --limit 7
     ```
   - 예시: 전체 문항 채점하기: 실제 LLM 호출. 비용 부과.
     ```bash
     python -m evaluation.generation score --run 25-agent-baseline-v1-trim-ocr-structure-v2 --target agent
     ```
   - 생성되는 파일
     ```text
     data/runs/25-agent-baseline-v1-trim-ocr-structure-v2/
         └── agent/
             ├── judgments.jsonl   문항별 채점 결과. 문항 하나를 채점할 때마다 한 줄씩 늘어남
             ├── summary.json      정확성, 충실성, 유형별 성공 수, 비용. run_info.json의 내용도 함께 들어감
             └── failures.md       실패했거나 아직 채점하지 않은 문항의 질문, 답변, 모범 답안
     ```
     - `estimate`는 파일을 만들지 않습니다.
     - `summary.json`, `failures.md`는 `score`를 실행할 때마다 새로 씁니다. 비용 상한에 닿아 중간에 멈춰도 그때까지의 결과로 만듭니다.
     - `--rescore`를 쓰면 앞선 채점 결과를 `judgments.{날짜-시각}.bak.jsonl`로 옮깁니다.
     - 채점 결과를 사람이 고치려면 같은 폴더에 `overrides.jsonl`을 직접 만듭니다(`evaluation/generation/README.md`).
   - 인자 설명
     
     | 옵션            | 명령                  | 뜻                                                                                                             |
     | ------------- | ------------------- | ------------------------------------------------------------------------------------------------------------- |
     | `--run ID`    | `estimate`, `score` | 실험 이름(`data/runs/` 아래 폴더 이름). 꼭 줍니다                                                                           |
     | `--target 값`  | `estimate`, `score` | 채점할 답변. `agent`를 줍니다. 생략하면 `generation`(생성 베이스라인)이라 `runs/{실험 이름}/generation` 폴더를 찾습니다                        |
     | `--limit N`   | `estimate`, `score` | N문항만. `agent_run`의 `--limit`과 같은 방법으로 고르므로 같은 N이면 같은 문항입니다. 생략하면 질문셋 전체이고, 답변이 없는 문항은 생성 실패로 기록합니다            |
     | `--budget 달러` | `score`             | 이번 실행의 비용 상한. 기본값은 `configs/generation_judge.json`의 `default_budget_usd`(1.0). 상한에 닿으면 멈추고, 다시 실행하면 이어서 채점합니다 |
     | `--yes`       | `score`             | 비용 확인을 묻지 않고 진행                                                                                               |
     | `--rescore`   | `estimate`, `score` | 이미 채점한 문항도 처음부터 다시 채점. `estimate`에서는 그때의 비용을 보여 줍니다. `--limit`, `--no-call`과 같이 쓸 수 없습니다                      |
     | `--no-call`   | `score`             | 채점 모델을 부르지 않고 `summary.json`, `failures.md`만 다시 만듦                                                            |
     
     - 이미 채점한 문항은 건너뜁니다. 답변, 질문셋의 채점 기준, `overrides.jsonl`이 바뀐 문항만 다시 채점합니다.
     - 생성 실패로 기록한 문항은 나중에 답변이 생기면 다음 `score`에서 채점합니다.
2. 요약
   - 채점 결과가 생긴 뒤에 다시 만들면 `behavior`, `failure_causes`가 채워짐. 
   - 비용 무료
   ```bash
   python -m evaluation.agent.agent_run --summarize --run 25-agent-baseline-v1-trim-ocr-structure-v2
   ```
   - 수정되는 파일:
     ```text
     data/runs/25-agent-baseline-v1-trim-ocr-structure-v2/            
         └── agent/
             └── agent_summary.json
     ```

## 2. 참고사항

- 에이전트의 검색 결과는 `retrieval/`이 아니라 `agent/`에 둡니다. 에이전트 그래프 내부에서 검색어를 바꿔 여러 번 찾을 수 있으므로, 주어진 질문으로 한 번만 검색하는 `retrieval/`의 점수와 바로 비교할 수 없기 때문입니다.
- 검색 라벨은 V0, V1만 지원합니다. 라벨이 없는 질문셋은 `retrieval`이 비고, 대신 정답 근거의 인용문이 LLM이 받은 자료에 있는지로 근거 발견(`evidence`)과 `failure_causes`를 계산합니다.
- 한 실험의 `agent/`에는 질문셋 하나의 결과만 둡니다. 다른 파일로 `--resume`하거나 그사이 파일 내용이 바뀌었으면 멈춥니다. parent-child 검색이면 parent 청크 파일의 내용이 바뀌었을 때도 멈춥니다. 같은 설정을 두 질문셋으로 재려면 설정 파일을 새 번호로 복사합니다.
- 결과가 나온 뒤 실험설정 파일을 고치면 `setting.toml`과 달라져 시작하지 않습니다. 에이전트의 프롬프트나 그래프는 설정 파일에 없으므로, 바꿔서 다시 측정할 때는 새 번호의 설정 파일(예: `03-prompt-2`)을 만듭니다.
- `--summarize`는 지금 설정(`RFP_CONFIG_FILE`)의 청크 파일로 검색 결과를 대조합니다. 그 청크 파일이 실행할 때의 것(`run_info.json`의 `retrieval.structure_sha256`)과 다르면 멈춥니다. parent-child 검색이면 parent 청크 파일로 대조하고 `retrieval.parent_child.parent_sha256`과 비교합니다. `chunk_id`는 청크 파일마다 같은 값을 다시 쓰므로, 다른 파일로 대조하면 오류 없이 틀린 검색 지표가 나오기 때문입니다. 그 실험의 설정 파일을 `RFP_CONFIG_FILE`로 주고 실행합니다.
- 채점 결과를 쓰는 지표(`failure_causes`, `behavior`, `tokens`의 성공·실패)는 채점기의 `summary.json`과 같은 판정만 씁니다. 채점한 뒤 문항(채점 기준)이나 답변이 바뀌었거나 `overrides.jsonl`과 맞지 않는 판정은 `summary.json`에서 "아직 채점 안 함"이고, `agent_summary.json`에서도 뺍니다. `score`로 다시 채점한 뒤 `--summarize`를 실행합니다.
- `run_info.json`의 `question_data.path`는 질문셋 파일이 데이터 폴더(`RFP_DATA_DIR`) 안에 있으면 상대경로, 밖에 있으면 그 컴퓨터의 절대경로입니다. 실행 결과를 다른 컴퓨터에서 채점하거나 요약할 때 그 경로에 파일이 없으면, V0, V1, AG-V0는 자기 데이터 폴더의 정해진 위치(AG-V0는 `evaluation/agent/v0/agent_v0_questions_50.json`)에서 찾습니다. 그 밖의 질문셋은 같은 위치에 파일을 두어야 합니다.
- 문항마다 새 thread에서 실행합니다. 맥락 유지 문항은 `history`를 user, assistant message로 먼저 넣고 질문합니다.
- 문항 하나가 끝날 때마다 바로 저장합니다. 중간에 멈추면 `--resume`으로 이어서 실행합니다. 끝난 문항은 `agent_records.jsonl`에 줄이 있는 문항입니다. 답변만 쓰고 멈춘 문항의 `answers.jsonl` 줄은 이어서 실행할 때 지우고 다시 풉니다. 쓰다가 멈춰 깨진 마지막 줄은 무시합니다.
- 검색마다 `agent_records.jsonl`의 `searches`에 질의, 범위, 걸린 시간, LLM이 받은 chunk(`hits`)를 남깁니다. CE 검색기(`[reranking]`)면 `rerank.candidates`에 CE가 점수를 매긴 parent 전체를 CE 순위 순서로 함께 남깁니다. 항목마다 `chunk_id`, `doc_id`, CE에 넘기기 전의 순위와 점수(`rank_before`, `score_before`), CE 순위와 점수(`ce_rank`, `ce_score`), 본문이 잘렸는지(`truncated`)가 있고 본문은 없습니다. `hits`는 이 중 앞의 `top_k`개입니다. `rank_before`는 `[hybrid]`가 없으면 벡터 검색의 parent 순위, 있으면 하이브리드 검색이 돌려준 순위입니다. `rerank.child_count`는 벡터 검색이 찾은 child 수이고 `[hybrid]`가 있으면 `null`입니다.
- 반복 한도를 넘으면(`recursion_limit`) 그 문항은 생성 실패로 기록하고 다음 문항으로 갑니다. 그때까지 받은 도구 결과는 `contexts`에 남습니다.
- 답변의 번호와 출처가 맞지 않거나 도구 결과에 없는 출처를 인용하면 서버와 같이 `answer`가 LLM에 한 번 다시 쓰게 합니다. 답변은 `agent`가 `AnswerDraft` 도구를 불러 내고, 이 호출은 도구 호출 수(`tool_calls`)에 넣지 않습니다. 버린 답변은 `agent_records.jsonl`의 `rejected_drafts`에 이유, 본문, `source_id`, 틀린 종류(`marker_mismatch`, `unknown_source`)와 함께 남습니다. 두 번 다 틀리면 생성 실패(`answer_format`)이고, 오류 칸에는 횟수와 마지막 이유만 씁니다.
- API 쪽 문제는 에이전트의 실패가 아니므로 실행 전체를 멈춥니다. 인증 실패, 권한 없음, 사용 한도 초과, 분당 한도(`RateLimitError`), 타임아웃과 연결 오류(`APIConnectionError`), 서버 오류(`InternalServerError`)가 해당합니다. SDK가 설정의 `max_retries`만큼 다시 시도한 뒤에도 실패했을 때입니다. 그 문항은 기록하지 않으므로 `--resume`으로 그 문항부터 다시 실행할 수 있습니다.
- 한 문항이 매번 타임아웃으로 멈추면 `--resume`에 `--qid`로 나머지 문항을 지정해 실행합니다.
- 그 밖의 오류(잘못된 요청 등)는 그 문항의 생성 실패(`other`)로 기록하고 다음 문항으로 갑니다.
- 오류는 종류만 기록합니다. OpenAI의 오류 문구에는 API key 일부가 들어 있을 수 있습니다.
- LangSmith 기록(`LANGSMITH_TRACING` 등)이 켜져 있으면 시작하지 않습니다.

## 3. 요약 지표 (`agent_summary.json`)

전체(`overall`), 유형별(`by_category`), 시나리오별(`by_scenario`, 문항에 `scenario`가 있을 때)로 같은 항목을 계산합니다. 실행이 끝나면 유형마다 한 줄씩 터미널에도 보여 줍니다.


| 항목                                                                | 뜻                                                                                                                                                                                                                                                                             | 6단계에서 근거가 되는 장치                    |
| ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- |
| `errors`                                                          | 오류 종류별 문항 수(`recursion_limit`, `answer_format`, `other`)                                                                                                                                                                                                                      | 도구 호출 한도(Case 12), verify(Case 13) |
| `answer_rewrites`                                                 | 출처가 틀려 다시 쓴 문항 수와 비율, 다시 써서 저장된 문항(`recovered`), 두 번 다 틀린 문항(`failed`), 틀린 종류별 버린 답변 수                                                                                                                                                                                        | verify(Case 13)                    |
| `tool_calls`, `tool_calls_by_name`, `searches`                    | 문항마다 도구 호출 수와 검색 수의 평균, 중앙값, 최대                                                                                                                                                                                                                                               | 도구 호출 한도(Case 12)의 값               |
| `llm_calls`, `llm_calls_by_node`, `input_tokens`, `output_tokens` | LLM 호출 수와 토큰. node별(`agent`, `answer`)로도 셉니다. `answer`는 답변을 다시 쓰게 할 때만 LLM을 부릅니다                                                                                                                                                                                                                                  | grade를 넣으면 늘어날 비용의 기준              |
| `latency_sec`                                                     | 질문부터 답변까지 걸린 시간(초)                                                                                                                                                                                                                                                            |                                    |
| `citations.answers_with_citation`                                 | 답해야 하는 문항 중 출처가 하나 이상 있는 답변 비율                                                                                                                                                                                                                                                |                                    |
| `citations.citations_with_quote`                                  | quote가 있는 출처 비율                                                                                                                                                                                                                                                               |                                    |
| `citations.citation_doc_in_evidence`                              | 출처의 공고가 정답 근거의 공고인 비율                                                                                                                                                                                                                                                         | verify(Case 13)                    |
| `citations.citation_page_in_evidence`                             | 출처의 쪽이 정답 근거의 쪽과 같은 비율. 출처의 쪽은 quote가 있는 쪽이고, chunk의 쪽 범위로 넓혀 비교하지 않습니다. 인용한 공고의 정답 근거에 쪽이 모두 적혀 있는 출처만 셉니다. V0 근거에는 쪽이 모두 있습니다. V1 근거는 대부분 쪽이 비어 있어 `of`(대조한 출처 수)가 작으므로 함께 봅니다                                                                                                                                    | verify(Case 13)                    |
| `citations.citation_client_in_evidence`                           | 고객사 프로필을 가리킨 출처가 정답 근거와 같은 고객사, 같은 종류(`clients`, `qualifications`, `projects`, `staff`)인 비율                                                                                                                                                                                   | verify(Case 13)                    |
| `citations.no_answer_citations`                                   | 문서에 없는 질문(`no_answer`, `abstain`)의 답변에 붙은 출처 수                                                                                                                                                                                                                                | grade, abstain(Case 11)            |
| `retrieval.first_search_recall`                                   | 첫 검색만으로 찾은 필수 근거의 비율. LLM이 한 번에 함께 부른 검색은 모두 첫 검색으로 칩니다. `evidence_recall`과의 차이가 추가 검색으로 더 찾은 만큼입니다                                                                                                                                                                           | grade, rewrite(Case 11)            |
| `retrieval.evidence_recall`                                       | 에이전트가 검색한 chunk 전체에 필수 근거가 들어 있는 비율. 검색 라벨이 있을 때만                                                                                                                                                                                                                             | grade, rewrite(Case 11)            |
| `retrieval.evidence_found`                                        | 본문 검색이나 metadata에서 찾은 필수 근거의 비율. 본문을 검색하지 않은 문항도 넣습니다. metadata는 LLM이 받은 예산과 정답 인용의 금액이 같거나, 사업기간 문구가 정답 인용 안에 있을 때 찾은 것으로 봅니다                                                                                                                                                | grade, rewrite(Case 11)            |
| `retrieval.document_hit_rate`                                     | 검색한 chunk에 정답 공고가 있는 비율                                                                                                                                                                                                                                                       |                                    |
| `retrieval.not_searched`                                          | 라벨은 있지만 본문을 한 번도 검색하지 않은 문항 수(metadata만으로 답함 등). 다른 검색 지표의 분모에서 뺍니다                                                                                                                                                                                                           |                                    |
| `retrieval.first_searched_chunks`, `retrieval.searched_chunks`    | 첫 검색과 전체 검색에서 받은 chunk 수. 많이 볼수록 재현율이 유리하므로 함께 봅니다                                                                                                                                                                                                                            |                                    |
| `failure_causes`                                                  | 채점에서 실패한 문항을 "필수 근거를 검색이나 metadata에서 모두 찾았는데 실패"(`failed_with_evidence`, 생성 쪽), "근거를 못 찾음"(`failed_without_evidence`, 검색 쪽), "근거를 못 찾았고 본문을 검색하지도 않음"(`failed_without_search`, 도구 선택 쪽)으로 나눔. 근거를 대조할 수 없는 문항은 `failed_unlabeled`. 채점 뒤 `--summarize`로 계산. 에이전트 질문셋은 아래 표를 따름 | 어디를 고칠지                            |


검색 라벨이 없는 질문셋과 에이전트 질문셋(문항에 `expected_tools`가 있음)에서는 아래 항목을 더 계산합니다. 해당하지 않으면 `null`입니다.


| 항목                                                                | 뜻                                                                                                                                                                           | 읽는 법                                                                                                                                          |
| ----------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `evidence.found`, `evidence.all_found`                            | 정답 근거 중 LLM이 받은 것의 비율(문항 평균)과, 모두 받은 문항 수. 검색 라벨이 없는 질문셋에서 `retrieval` 대신 계산                                                                                                | 낮으면 검색이나 조회 쪽                                                                                                                                 |
| `evidence.by_kind`                                                | 근거 종류별로 받은 비율. `notice_quote`는 인용문이 그 공고의 자료(`answers.jsonl`의 `contexts`)에 있는지 공백을 지우고 대조, `notice_metadata`는 그 공고를 metadata 도구로 받았는지, `client`는 그 고객사의 그 종류(`field`)를 받았는지 | 본문 검색, metadata 조회, 고객사 조회 중 어디가 약한지                                                                                                          |
| `tool_selection.required_tools_called`, `missing_by_kind`         | `expected_tools`의 종류를 모두 오류 없이 부른 문항 수와, 안 부른 종류별 문항 수                                                                                                                      | 도구 선택                                                                                                                                         |
| `tool_selection.targets_found`                                    | 정답 근거의 공고와 고객사가 도구 인자나 결과에 모두 나온 문항 수                                                                                                                                       | 대상을 맞게 골랐는지                                                                                                                                   |
| `tool_selection.extra_calls_by_kind`, `duplicate_calls`           | 필수가 아닌 종류를 부른 호출 수, 같은 문항에서 이름과 인자가 같은 호출을 다시 한 횟수. 실패가 아니라 효율                                                                                                              | 도구 호출 한도(Case 12)                                                                                                                             |
| `tool_selection.questions_with_error_call`, `error_calls_by_name` | 오류로 끝난 호출(없는 도구, 틀린 인자)이 있는 문항 수와 도구별 횟수                                                                                                                                    | 도구 설명을 고칠 곳                                                                                                                                   |
| `tool_selection.no_tool_questions`                                | 도구를 쓰지 않아야 하는 유형(`NT`: 인사, 기능 문의)에서 도구를 부르지 않은 문항 수와 호출 수 분포. `expected_tools`가 `[]`인 되묻기 문항은 세지 않습니다                                                                       | 불필요한 호출                                                                                                                                       |
| `behavior.expected_vs_actual`                                     | 기대 행동(`answer`, `abstain`, `ask_user`) × 실제 행동의 문항 수. 실제 행동은 채점 모델의 `asked_user`, `refused`로 정하고, 생성 실패나 채점 못 함은 `none`. 채점 뒤 `--summarize`로 계산                             | `abstain → answer`는 지어낸 답, `answer → abstain`은 과한 기권, `ask_user → answer`는 되묻기 누락, `answer → ask_user`는 과한 되묻기. abstain(6단계)과 되묻기(7단계)를 만들 근거 |
| `behavior.conclusion_correct`                                     | `answer` 문항 중 결론(첫 `key_facts`)을 말했고 `must_not`에 걸리지 않은 문항 수. 에이전트 질문셋만                                                                                                     | 판정(가능·불가)은 맞았는데 해결책이 모자란 문항과 판정부터 틀린 문항을 나눔                                                                                                   |
| `tokens.agent_input_tokens_per_call`                              | agent node 호출 한 번의 입력 토큰 평균. 도구 결과가 쌓일수록 커짐                                                                                                                                 | 도구 결과를 줄일지                                                                                                                                    |
| `tokens.tokens_per_success`, `failed_token_share`                 | 채점한 문항에 쓴 토큰(입력 + 출력)을 성공한 문항 수로 나눈 값과, 그중 실패한 문항에 쓴 비율. 채점 뒤 `--summarize`로 계산                                                                                             | 성공 한 건의 값                                                                                                                                     |
| `multi_tool_ratio` (맨 위)                                          | 여러 도구 문항(`MT`)의 도구 호출 수, LLM 호출 수, 토큰, 시간 평균을 단순 문항(`SS`, `SC`, `SR`, `NT`)의 평균으로 나눈 값                                                                                      | 복잡한 질문이 몇 배 드는지                                                                                                                               |


에이전트 질문셋의 `failure_causes`는 도구 선택 → 근거 찾기 → 판단·생성 순서로 나눕니다.


| 값                         | 뜻                                                     |
| ------------------------- | ----------------------------------------------------- |
| `failed_missing_tool`     | 필수 도구 종류를 부르지 않음                                      |
| `failed_without_evidence` | 필수 도구는 불렀지만 정답 근거를 다 받지 못함                            |
| `failed_with_evidence`    | 근거를 다 받았거나 근거가 필요 없는 문항(되묻기, 도구 없음 등)인데 실패. 판단이나 답변 쪽 |


- 근거 발견은 인용문이 chunk 두 개에 걸쳐 있으면 받았어도 못 찾은 것으로 나옵니다. `failed_without_evidence`인 문항은 `agent_records.jsonl`의 `searches`를 함께 봅니다.
- 유형마다 5문항이라 1문항이 20%p입니다. 유형별, 시나리오별 값은 비율보다 문항 수(`count`, `of`)로 봅니다.
- 검색 지표는 검색 평가(`evaluation.retrieval.experiment`)와 다릅니다. 검색 평가는 질문으로 한 번만 검색하고, 여기서는 에이전트가 고른 질의와 `doc_ids`로 부른 검색을 모두 합칩니다. K는 그 문항에서 검색한 chunk 수입니다.
- 정답·실패 판정과 `refused`, `faithful`은 채점기의 `summary.json`에 있습니다. 문서에 없는 질문에 지어낸 답을 했는지는 그쪽의 `must_not_hit`, `faithful`로 봅니다. `summary.json`의 정확성과 충실성은 `answer` 문항(AG-V0는 40문항)으로, 올바른 거절은 `abstain` 문항(5문항)으로 계산하고, `ask_user` 문항은 `success_by_category`의 `AC`에만 나옵니다.
- 성공 1건당 비용은 `summary.json`의 생성 비용(`cost_usd.generation`)을 성공한 문항 수로 나눠 구합니다. `agent_summary.json`에는 단가를 넣지 않고 토큰만 둡니다.

## 4. 비용과 반복

- 팀 전체 OpenAI 한도는 $20입니다. 생성과 채점 모두 `--limit 5`로 먼저 비용을 잽니다.
- 생성 비용은 `configs/generation_judge.json`의 `prices_per_1m_tokens`에 있는 생성 모델(`gpt-6-luna`)의 단가로 채점기 요약에 계산됩니다. 캐시 할인은 반영하지 않습니다.
- V0, V1은 유형별 10문항이라 1문항이 10%p입니다. 같은 조건으로 2~3번 실행해 흔들림을 먼저 보고, 개선 전후는 같은 조건으로 비교합니다. 한 실험의 `agent/`에는 결과를 하나만 두므로, 반복할 때도 설정 파일을 새 번호로 복사합니다. `run_info.json`에 commit, 설정 파일, 색인 이름, 반복 한도, 지시문과 도구 설명이 남습니다.