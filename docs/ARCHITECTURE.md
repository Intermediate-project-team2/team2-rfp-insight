# RFP Insight Architecture
**변경 이력**
| 날짜 | 목적 |
| -- | -- |
|2026-12-16 | 최초 생성. FastAPI와 LangGraph를 구현하기 위한 `src/` 구조 추가. API 형식은 [API.md](API.md)를 따릅니다. | 
|2026-12-18 | BACKLOG 2단계 구현. login과 conversation 생성, Alembic으로 테이블 구조 버전 관리. 3장 폴더 구조, 5.1 의존 방향, 8장 결정 갱신 |
|2026-12-18 | 생성 평가 코드(`evaluation/generation/`)와 채점 모델 설정(`configs/generation_judge.json`) 추가 |
|2026-12-19 | BACKLOG 4단계 구현. 공고 metadata 적재와 조회. `documents` 컬럼 이름을 데이터 파트의 CSV 열 이름으로 변경, summary endpoint는 mock 유지, 에이전트의 summary 도구는 두지 않음. 3장, 5.1, 6장, 7장, 8장 갱신 |
|2026-12-20 | BACKLOG 5단계 구현. mock 그래프를 실제 LLM 그래프(`agent`, `tools`, `answer`)로 교체, LLM 연결과 도구 5개 추가, SSE의 `summary` step 삭제. 3장, 4장, 5.1, 7장, 8장 갱신 |
|2026-12-21 | 임베딩·검색·평가 베이스라인 구현 및 Chroma 영구 저장 구성. 3장 폴더 구조, 4장 설정, 8장 결정 갱신 |
|2026-12-21 | BACKLOG 9단계 앞 절반. 서버가 가상 공고 대신 Chroma 색인을 검색(`src/retrieval/factory.py`). 임베딩 제공자를 `[embedding] provider`(`openai`, `local`)와 `RFP_LOCAL_EMBEDDING_BASE_URL`로 고름. 색인 CLI에 `--configs-provider` 추가. 6단계보다 9단계의 베이스라인 측정을 먼저 함. 3장, 4장, 8장 갱신 |
|2026-12-21 | 로컬 LLM 서버(vLLM) 실행 스크립트(`scripts/local_models/`)와 사용법(`docs/local-models.md`) 추가. 1장 LLM, 로컬 서빙 프레임워크, 임베딩 모델을 팀 노션의 기술 스택에 맞춤. 8장 LLM 연결 갱신(tool calling, Docker Compose에서 쓰는 주소), 미정 항목을 모델 비교 방식 결정으로 바꿈. `compose.yaml`에 `host.docker.internal` 추가 |
|2026-12-22 | 출처가 틀린 답변을 `answer`가 한 번 다시 쓰고, 버린 답변과 이유를 log와 checkpoint에 남김. 7.1 갱신 |
|2026-12-22 | 청크 방법을 설정 `[chunking] method`로 옮김(4.1). 검색 평가 코드를 `evaluation/retrieval/`로 옮겨 평가 대상별로 폴더를 나눔. 실행 명령은 `python -m evaluation.retrieval.experiment`. 실험 이름 규칙(`docs/experiment-naming.md`)을 정하고, 실험설정을 `configs/{번호}-*.toml`로, 검색·생성 평가 결과를 `{RFP_DATA_DIR}/runs/{실험 이름}/`에 모음. 생성 베이스라인도 `evaluation/generation/baseline.py`로 옮겨 같은 폴더에 씀. 3장 폴더 구조, 4.1, 5.2 그림 갱신 |
|2026-12-22 | 기준 실험(`01-baseline`)을 단순 RAG와 V0 질문셋으로 정함. 검색 평가에 `--question-set`(기본 V0)을 추가하고 생성 답변 채점도 V0를 받음. 실험마다 복사해 쓰는 노트북 템플릿 `notebooks/experiment_template.ipynb` 추가. 3장, 5.2 그림 갱신 |
|2026-12-22 | V0 평가는 전체 문서의 색인에서 V0 문서 10건만 골라 검색함(`evaluation/corpus.py`). V1과 서버는 전체 문서를 검색. 실험 노트북은 팀 공유 Chroma의 색인을 읽기만 함. 3장 갱신 |
|2026-12-22 | 로컬 임베딩 서버(vLLM, `telepix/PIXIE-Rune-v1.5`) 실행·점검 스크립트와 사용법 추가. 1장 임베딩 모델, 8장 모델 비교 방식 갱신 |
|2026-12-22 | BACKLOG 9단계 뒤 절반 준비. 서버와 같은 에이전트 그래프로 질문셋 파일(`--questions`)을 풀어 생성 평가 파일과 도구 호출·토큰·검색·출처 기록을 남기는 실행기(`evaluation/agent_run.py`, `evaluation/agent_metrics.py`) 추가. 결과는 `{RFP_DATA_DIR}/runs/{실험 이름}/agent/`에 두고, 채점은 `--target agent`로 함. 사용법은 [agent-evaluation.md](agent-evaluation.md). 3장 갱신 |
|2026-12-23 | BACKLOG 10단계 구현. `GET /conversations`의 mock을 실제 조회로 교체. `title`과 `updated_at`은 `conversations`테이블에 별도 컬럼으로 저장하지 않고 `messages`에서 계산. 3장 갱신 |
|2026-12-24 | BACKLOG 12단계 구현. 청크 파일을 설정 `[chunking] path`로 고름. 서버, 색인, 검색 확인, 검색 평가, 생성 평가가 같은 값을 읽고, CLI의 `--structure` 옵션은 삭제. 청크 파일 위치를 `processed/chunks/{청크 버전}/`으로 옮김. 3장, 4.1, 5.2 그림, 8장 갱신 |
|2026-12-27 | BACKLOG 14단계 구현. 고객사 프로필 테이블 4개와 적재 명령(`load-clients`), 고객사 도구 2개(`agents/tools/clients.py`) 추가. citation에 `client_id`, `field`, SSE에 `client` step 추가. 3장, 5.1, 7장, 8장 갱신 |
|2026-12-28 | 에이전트 질문셋 AG-V0(50문항, `data/evaluation/agent/`) 추가. 공고 8건과 가상 고객사 5곳으로 도구 선택, 행동(`answer`, `abstain`, `ask_user`), 판단을 잼. `evaluation/agent/agent_run.py`가 문항의 `as_of_date`를 지시문의 오늘 날짜로 넣고, `build_agent_graph`와 `build_tools`가 `today`를 받음. 채점 프롬프트를 `judge-v2`로 올려 되묻기(`asked_user`)를 판단. `agent_summary.json`에 `tool_selection`, `evidence`, `behavior`, `tokens`, `by_scenario` 추가. `agent_run.py`, `agent_metrics.py`를 `evaluation/agent/`로 옮겨 실행 명령이 `python -m evaluation.agent.agent_run`으로 바뀜. `run_info.json`의 `agent.llm_inputs`에 node마다 LLM이 받은 지시문과 도구 설명을 적음. 사용법은 [agent-evaluation.md](agent-evaluation.md). 3장 갱신 |
|2026-12-28 | 답변 생성 기법을 `evaluation/generation/techniques/`에 모듈로 두고, 설정 `[generation]`에서 켜고 끔. 첫 기법은 앞 대화 반영(`history`). `[generation]`은 적지 않아도 되는 유일한 section이고 서버는 쓰지 않음. 3장, 4.1, 4.3 갱신 |
|2026-12-29 | parent-child 검색을 채택해 `src/`에 추가. 설정에 `[parent_child]`가 있으면 child 색인에서 찾아 parent 청크를 돌려주는 `ParentChildRetriever`를 서버와 평가가 함께 씀. `[parent_child]`는 적지 않아도 되는 section. 3장, 4.1, 4.3 갱신 |
|2026-12-31 | 답변을 `agent`가 쓰도록 바꿈. `agent`는 도구 7개와 답변을 내는 `AnswerDraft`를 함께 받아 도구를 더 부르거나 답변을 내고, `answer`는 LLM 없이 출처만 검사해 틀렸을 때만 한 번 다시 쓰게 함. 그래프의 모양(`agent ⇄ tools → answer`)은 같음. AG-V0 50문항에서 LLM 호출 30%, 입력 토큰 22% 감소(71, 72번 실험). 3장, 7장 갱신 |
|2026-12-31 | `agent`의 지시문(`src/agents/prompts.py`)에 요건 판정(충족, 미충족, 확인 필요), 참가 자격과 PM·투입 인력 요건을 나눠 검색하기, 대안 공고 찾기, 팀 구성, 되묻는 경우의 규칙을 넣음. 도구, DB, 검색기, 그래프는 그대로(74, 75번 실험) |
|2026-12-31 | 하이브리드 검색(벡터 검색 + BM25)과 CE 리랭킹을 `src/retrieval/`에 추가하고, 둘을 함께 쓰는 79번 실험의 방식을 채택. 설정에 `[hybrid]`가 있으면 `HybridRetriever`, `[reranking]`이 있으면 Cross-Encoder(`BAAI/bge-reranker-v2-m3`)가 parent를 다시 줄 세움. 둘 다 적지 않아도 되는 section이고 `[parent_child]`가 있어야 함. CE는 `requirements-reranking.txt`의 `torch`, `transformers`가 필요해 API 이미지에는 들어 있지 않고, 서버의 기본 설정은 `configs/01-baseline.toml` 그대로. 3장, 4.1, 4.3 갱신 |
|2026-12-31 | `api` 컨테이너에서 CE 리랭킹을 GPU로 돌리는 `compose.gpu.yaml` 추가. `Dockerfile`은 build 인자 `REQUIREMENTS`로 설치할 파일을 고르고, 기본 이미지에는 지금처럼 `torch`를 넣지 않음. 팀 VM용 설정은 `configs/87-agent-prompt-rules-ce-hybrid-top-8-cuda.toml`(79번에서 `device`만 `cuda`). 3장 갱신 |

## 1. 기술 스택

| 구분 | 역할 | 스택 |
| --- | --- | --- |
| **환경** | 패키지 관리 | pip |
|  | 가상환경 | 개인별 venv, requirements.txt |
| **BE** | 언어 | Python 3.12 |
| | API | FastAPI, Pydantic 2 |
| | 에이전트 | LangGraph 1.x, LangChain 1.x |
| | DB | PostgreSQL 17, SQLAlchemy 2.x, psycopg 3, AsyncPostgresSaver |
| | 배포 | Docker Compose, GCP VM (g2-standard-4), x86_64 |
| **AI** | LLM | OpenAI API(`gpt-6-luna`). 로컬은 Qwen3.5-9B |
| | LLM 호출 규격 | `ChatOpenAI` |
| | 로컬 서빙 프레임워크 | vLLM 0.35.0 (팀 VM, `RedHatAI/Qwen3.5-9B-FP8-dynamic`. [local-models.md](local-models.md)) |
| | 임베딩 모델 | OpenAI API(`text-embedding-3-small`). 로컬은 [`telepix/PIXIE-Rune-v1.5`](https://huggingface.co/telepix/PIXIE-Rune-v1.5) (팀 VM의 vLLM. [local-models.md](local-models.md#8-임베딩-서버)) |
| | 벡터 DB | Chroma (별도 컨테이너) |
| | 실행 기록 관리 | Langfuse Cloud |

- 성능 개선과 결정은 OpenAI API로 하고, 로컬 모델은 마지막에 바꿔 끼워 한 번 비교합니다(8장 모델 비교 방식).

## 2. 개념적 시스템 구성

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  subgraph PREP["미리 준비 · 공고가 바뀔 때만"]
    direction LR
    A["RFP 문서<br/>HWP · PDF"] --> B["문서 파싱"] --> C["청킹"] --> D["임베딩"] --> E[("벡터 DB<br/>Chroma")]
    B --> M[("공고 metadata<br/>PostgreSQL")]
  end
  subgraph ASK["질문할 때마다"]
    direction LR
    Q["사용자 질문"] --> AG["에이전트<br/>LLM"]
    AG <--> T1["공고 찾기<br/>metadata 조회"]
    AG <--> T2["본문 검색<br/>벡터 검색"]
    AG --> R["답변 + 출처"]
  end
  M -.-> T1
  E -.-> T2
```

- 왼쪽은 공고가 바뀔 때만 실행하고, 오른쪽은 질문마다 실행합니다. 점선은 오른쪽이 왼쪽에서 만든 저장소를 읽는다는 뜻입니다.
- 에이전트는 필요한 만큼 도구를 부른 뒤 답변을 씁니다. 파일 단위 흐름은 [5.2. RAG pipeline](#52-rag-pipeline)에 있습니다.

## 3. 폴더 구조

> 폴더 및 파일이 추가되거나 수정되면 이 아키텍처를 수정해야합니다. 

```text
team2-rfp-insight/
├── .github/                  # GitHub 협업 설정
│   ├── PULL_REQUEST_TEMPLATE.md   # 기본 PR 양식
│   ├── PULL_REQUEST_TEMPLATE/
│   │   └── experiment.md          # 실험 결과 PR 양식
│   └── workflows/
│       └── python-ci.yml      # PR 자동 점검
│
├── src/                      # 재사용 가능한 핵심 기능 및 모듈을 관리
│   ├── __main__.py           # 로컬 환경 점검, 계정 등록(add-consultant), 공고 적재(load-documents), 고객사 적재(load-clients) CLI
│   ├── main.py               # FastAPI 앱 진입점
│   ├── config.py             # .env와 configs/의 설정 로딩 (4절)
│   ├── exceptions.py         # error를 공통 형식으로 변환
│   ├── api/                  # HTTP endpoint
│   │   ├── router.py         # endpoint를 /api로 묶음, health
│   │   ├── deps.py           # login 확인, DB session, service 주입
│   │   ├── endpoints/        # 구현하지 않은 endpoint는 고정된 예시 응답(mock)을 반환
│   │   │   ├── auth.py       # login, logout, 내 정보
│   │   │   ├── chat.py       # conversation, message (SSE)
│   │   │   └── documents.py  # 공고 metadata, PDF. summary는 아직 mock
│   │   └── mock_responses.py # mock 응답 값. 실제 구현으로 모두 바꾸면 삭제
│   ├── schemas/              # 요청 및 응답 스키마 (auth, chat, documents)
│   ├── services/             # endpoint가 호출하는 기능
│   │   ├── auth_service.py   # 비밀번호 확인, session cookie 값 서명과 검증
│   │   ├── chat_service.py   # conversation 생성과 목록 조회, 질문 저장과 그래프 실행, 지난 message 조회
│   │   ├── document_service.py # 공고 metadata 조회, metadata CSV 검증과 적재
│   │   └── client_service.py # 고객사 프로필 CSV 검증과 적재. endpoint 없이 load-clients만 씀
│   ├── db/                   # PostgreSQL
│   │   ├── database.py       # DB 연결. SQLAlchemy engine과 checkpointer용 psycopg pool
│   │   ├── models.py         # 테이블 정의. 고객사 테이블은 컬럼의 info에 label, 선택지, 형식을 함께 둠
│   │   ├── crud.py           # 조회와 저장. 조건으로 공고를 찾는 search_documents, 고객사를 찾는 search_clients
│   │   ├── sample_documents.csv # 적재를 확인할 때 쓰는 가상 공고 4건
│   │   ├── migrate.py        # 서버를 켤 때 테이블 구조를 최신 revision으로 맞춤
│   │   └── migrations/       # Alembic 실행 환경(env.py)과 revision(versions/)
│   ├── parsers/              # 문서 파싱
│   │   ├── data_paths.py     # 데이터 폴더 안의 폴더·파일 이름. 파싱, 청킹, 실행기가 함께 읽음
│   │   ├── v1/               # 기준 파싱. run_pipeline.py가 부르는 단계 스크립트
│   │   └── v1_trim/          # V1에서 목차와 빈칸 서식을 뺀 실험용 파싱. python -m src.parsers.v1_trim으로 따로 실행
│   ├── chunking/             # 텍스트 분할
│   │   └── embedding_input.py # 청크 JSONL 로딩(read_chunks, 해시와 함께 읽는 read_structure) 및 임베딩 입력 변환
│   ├── embeddings/           # 임베딩 모델 연동
│   │   ├── demo_embeddings.py   # 로컬 테스트용 문자 기반 임베딩
│   │   └── openai_embeddings.py # 설정에 따라 OpenAI API 또는 로컬 임베딩 서버(OpenAI 호환)에 연결
│   ├── vectorstore/          # 벡터 데이터 저장 및 관리
│   │   ├── chroma.py         # HTTP 연결, 색인 생성 및 재사용 검증
│   │   ├── documents.py      # 구조 청크 검증 및 LangChain Document 변환, 중복 공고 ID 묶기
│   │   ├── index.py          # 임베딩 옵션과 색인 이름 결정, 임베딩 선택과 Chroma 연결 준비
│   │   └── memory.py         # 테스트 전용 메모리 Chroma
│   ├── retrieval/            # 관련 문서 검색
│   │   ├── contract.py       # 검색 함수의 입출력 형식
│   │   ├── chroma_retriever.py # Retriever 계약에 맞춘 비동기 Chroma 검색 및 결과 변환. 찾은 child를 parent로 바꾸는 ParentChildRetriever
│   │   ├── factory.py        # 서버와 평가가 쓰는 검색기를 설정([parent_child], [hybrid], [reranking])에 맞게 만듦. 이미 만든 색인만 엶. 평가는 색인 이름도 받음(open_index)
│   │   ├── bm25.py           # BM25 낱말 검색. 한글은 두 글자씩, 영문과 숫자는 통째로 비교
│   │   ├── combine.py        # 두 검색이 찾은 청크를 합치는 방법(to_parents, append_new, mix_ranks)
│   │   ├── hybrid.py         # 벡터 검색과 BM25를 합쳐 parent를 돌려주는 HybridRetriever
│   │   ├── parent_reranker.py # parent를 CE 점수로 다시 줄 세우는 ParentRerankingRetriever, ParentPoolRerankingRetriever
│   │   ├── bge_reranker.py   # 로컬 Cross-Encoder(BgeCrossEncoder). torch, transformers는 [reranking]이 있을 때만 import
│   │   ├── sample_retriever.py # 가상 공고를 사용하는 키워드 검색
│   │   ├── sample_chunks.jsonl # 샘플 검색용 가상 공고
│   │   ├── filters.py        # 기관명·사업명으로 검색할 공고 범위 정하기
│   │   └── context.py        # 검색 결과에 출처를 붙여 글로 만들기
│   ├── llm/                  # LLM 연동 및 응답 생성
│   │   └── client.py         # 설정에 따라 OpenAI API 또는 로컬 모델에 연결
│   ├── agents/               # Agent 구현
│   │   ├── state.py          # 그래프 state, 출처(Source), chat_service와 주고받는 형식
│   │   ├── graph.py          # node 연결과 분기
│   │   ├── nodes.py          # agent(도구 선택과 답변), tools, answer(출처 검사) node. citation을 채우는 build_citations
│   │   ├── prompts.py        # LLM 지시문
│   │   └── tools/            # Agent 도구
│   │       ├── notices.py    # select_rfp_with_metadata, select_metadata_with_doc_ids
│   │       ├── retrieve.py   # retrieve_with_query_and_doc_ids
│   │       ├── clients.py    # select_clients_with_profile, select_profile_with_client_ids
│   │       └── calculate.py  # calculate, days_between
│   ├── pipelines/            # 각 모듈의 기능을 하나의 실행 흐름으로 연결
│   │   └── rag/              # 색인과 검색 실행
│   │       ├── build_index.py # 최초 색인 CLI
│   │       └── search.py     # 청크 미리보기 및 기존 색인 검색 CLI
│   └── utils/                # 공통 유틸리티
│       └── ids.py            # DB의 정수 ID와 API의 c_7, m_102 형식 변환
│
├── configs/                  # 모델, 시나리오 및 실행 환경별 설정을 관리
│   ├── 01-baseline.toml      # 팀 기준 설정이자 첫 실험. 서버의 기본 설정 (검색, 임베딩, 컬렉션, LLM 및 공고 이름 유사도 설정)
│   ├── 03-chunk-structure-v3.toml # 실험설정. {번호}-{바꾼 점}.toml, 파일 이름이 실험 이름 (docs/experiment-naming.md)
│   └── generation_judge.json # 생성 평가 채점 모델 설정과 단가
│
├── data/                     # 데이터 관리
│   ├── raw/                  # 원본 문서. clients_profiles.csv(가상 고객사 5곳)만 commit
│   ├── processed/            # 파싱 및 전처리 결과
│   │   └── chunks/           # 청크 파일. chunks/{청크 버전}/ 폴더 하나에 파일 하나 (docs/experiment-naming.md)
│   ├── vectorstore/          # 벡터 인덱스
│   ├── evaluation/           # 평가용 데이터 세트 (질문셋, 검색 라벨). agent/는 에이전트 질문셋 AG-V0
│   └── runs/                 # 실험 결과. 실험 하나 = runs/{실험 이름}/ (retrieval/, generation/, agent/)
│
├── evaluation/               # 평가 코드. 평가 대상별로 폴더를 나눔 (평가 데이터는 data/evaluation/)
│   ├── README.md             # 폴더별 역할, 실행 명령, 결과 위치
│   ├── corpus.py             # 질문셋별 검색·metadata 조회 범위: V0는 문서 10건, AG-V0는 공고 8건, V1은 전체
│   ├── runs.py               # 실험 결과 폴더 위치({RFP_DATA_DIR}/runs/{실험 이름}/)와 실험 이름 검사
│   ├── agent/                # 에이전트 평가: 서버와 같은 그래프로 질문셋을 풀고 기록을 요약 (채점은 generation/)
│   │   ├── agent_run.py      # 에이전트 그래프로 질문셋 파일을 풀어 생성 평가 파일과 도구 호출·토큰 기록을 남김
│   │   └── agent_metrics.py  # 위 기록으로 도구 호출 수, 토큰, 출처 정확도, 다시 쓴 답변, 근거 재현율, 도구 선택, 기대 행동 × 실제 행동 요약
│   ├── retrieval/            # 검색 평가: V0(기본)·V1 문항으로 근거 Recall, MRR, 문서 Hit, 지연 시간 측정
│   │   ├── experiment.py     # 평가 CLI, 색인 검증 및 실험 설정 기록
│   │   ├── dataset.py        # V0·V1 질문 파일 검증 및 검색 라벨 연결
│   │   ├── baseline.py       # 평가용 검색 조건 변환 및 검색 시간 측정
│   │   ├── evaluate.py       # 조건별 검색 실행, 문항별 기록 및 재채점
│   │   ├── chunk_lookup.py   # 청크 ID로 원본 청크 조회
│   │   ├── answer_evidence.py # 저장된 답변의 근거로 유형별 Recall 계산(후속 질문 포함)
│   │   ├── matching.py       # 검색 결과와 정답 인용 근거 대조
│   │   ├── scoring.py        # 문항별 점수 계산 및 집계
│   │   ├── analysis.py       # 실험 결과 비교표 및 실패 사례 분석
│   │   └── metrics/          # 근거 검색, 문서 순위 및 지연 시간 지표
│   ├── generation/           # 생성 평가: 채점 모델로 채점, 요약, 실행 비교
│   │   ├── baseline.py       # 생성 베이스라인: 검색 결과로 답변을 만들어 채점 입력을 남김
│   │   └── techniques/       # 답변 생성 기법. 설정의 [generation]에서 켬. 파일 목록과 사용법은 techniques/README.md
│   └── v0/                   # V0 질문셋 검증: 기준 커밋의 코드를 임시 사본에서 실행
│
├── notebooks/                # 개별 기능 검증, 데이터 분석 및 모델 실험
│   ├── pipeline/             # 파싱·청킹 전체 흐름 확인
│   ├── experiment_template.ipynb  # RAG 실험 템플릿: 색인, 검색 평가, 답변 생성, 채점, 실험 비교를 차례로 실행
│   └── {실험 이름}.ipynb     # 템플릿을 복사한 실험별 노트북 (예: 01-baseline.ipynb)
│
├── tests/                    # 구현된 기능의 정상 작동 여부를 검증
│   ├── evaluation/           # 평가 데이터 로딩, 근거 매칭, 지표, 실험 실행 및 에이전트 평가 요약 테스트
│   ├── test_agent_run.py     # 가짜 LLM으로 에이전트 평가 실행기의 출력 파일, 오류 기록, 이어서 실행 테스트
│   ├── test_chroma_index.py # 디스크 색인 재사용 및 오류 처리
│   ├── test_chroma_docker.py # 선택 실행하는 컨테이너 재생성 테스트
│   ├── test_chroma_store.py  # Chroma 컬렉션 격리, 검색 및 필터 테스트
│   ├── fake_llm.py           # 정해진 응답을 내는 가짜 LLM. 테스트는 실제 LLM을 부르지 않음
│   ├── mock_graph.py         # 고정 응답을 주는 LangGraph. 되묻기와 재개 테스트에 사용
│   └── postman/              # Postman에 import해 실행 중인 서버를 직접 확인하는 요청 모음
├── scripts/                  # 실행 및 자동화 스크립트
│   ├── clean_notebook.py     # 실험 노트북을 커밋하기 전에 정리(점수 표의 출력만 남김)
│   ├── measure_name_similarity.py # 실제 공고로 이름 유사도를 재서 기준값을 정함
│   └── trace_conversation.py # conversation에서 에이전트가 밟은 node, 도구, 걸린 시간을 보여 줌
├── docs/                     # 기술 문서 및 개발 가이드
│   ├── API.md                # API 계약 문서
│   ├── ARCHITECTURE.md       # 기술 스택, 폴더 구조, 설계 결정
│   ├── BACKLOG.md            # 개발 순서, 단계별 완료 기준과 테스트케이스
│   ├── development.md        # 개발환경 및 개인 커널 안내
│   ├── experiment-naming.md  # 실험설정·청크 버전·색인·질문셋 이름 규칙
│   ├── generation-baseline.md # 생성 베이스라인 실행 및 결과 안내
│   ├── agent-evaluation.md   # 에이전트 베이스라인 평가 실행 및 요약 지표
│   ├── retrieval/            # 검색 베이스라인 가이드
│   │   ├── embedding-indexing.md # 청크 임베딩 및 Chroma 색인
│   │   ├── retrieval.md      # 검색 CLI 사용법 및 결과 형식
│   │   └── retrieval-evaluation.md # 검색 평가 실행 및 결과 해석
│   └── environment-inspection.md # 읽기 전용 환경 정보 수집 안내
│
├── alembic.ini               # alembic 명령 설정. DB 주소는 src/config.py에서 읽음
├── Dockerfile                # api 이미지
├── .dockerignore             # 이미지에 넣을 파일 제한
├── compose.yaml              # api, db, chroma 컨테이너 실행
├── compose.gpu.yaml          # 팀 VM에서 api에 GPU와 CE 리랭킹 의존성을 더함. compose.yaml과 함께 지정
├── .gitignore                # Git 추적 제외 규칙
├── .python-version           # Python 버전 기준
├── .env.example              # 인증정보 없는 설정 예제
├── requirements.txt          # 실행 의존성
├── requirements-data.txt     # 데이터 파트(파싱·청킹·노트북) 의존성. API 이미지에는 넣지 않음
├── requirements-reranking.txt # CE 리랭킹([reranking])에 필요한 torch, transformers. compose.gpu.yaml로 build한 API 이미지에만 넣음
├── requirements-dev.txt      # 개발 및 커널 의존성
├── pytest.ini                # 테스트 설정
├── CONTRIBUTING.md           # 프로젝트 협업 가이드
└── README.md                 # 프로젝트 소개
```

**참고사항**
- `pipelines/`:
    - 문서 파싱 → 청킹 → 임베딩 → 적재 → 검색 → (평가) → 생성 → (평가) 시퀀스를  적절히 조립한 코드가 위치한다. 
- 기능 코드:
  - `parsers/`, `chunking/`, `embeddings/`, `vectorstore/`, `retrieval/`에서 호출 가능한 모듈 형식으로 개발한다.
- `evaluation/`: 평가 코드는 `src/`를 가져다 쓸 수 있지만, `src/`는 `evaluation/`을 가져다 쓰지 않는다. 폴더별 역할과 실행 명령은 [evaluation/README.md](../evaluation/README.md), 에이전트로 답을 만드는 실행기는 [agent-evaluation.md](agent-evaluation.md)

## 4. 서버 및 모델/RAG 설정 적용

설정값은 `.env`와 `configs/` 두 곳에 나눠 둡니다. 서버를 켤 때 `src/config.py`가 둘을 한 번 읽어 `Settings` 객체 하나로 만들고, 소스코드는 `Settings`에서 필요한 값만 인자로 받습니다.

### 4.1. `.env`와 `configs/`의 역할

| | `.env`                                     | `configs/*.toml` |
| --- | ------------------------------------------ | --- |
| 담는 값 | 실행하는 PC, 서버마다 다른 값과 비밀 값                   | 팀이 함께 정하는 기능, 실험 값 |
| Git | commit하지 않음. 새 key는 `.env.example`에 예시로 추가 | commit함. 값을 바꾸면 PR로 리뷰 |
| 값이 없을 때 | 코드의 기본값을 사용. `RFP_DATABASE_URL`, `RFP_SESSION_SECRET`, `[llm]`의 `provider`에 맞는 LLM 연결 값은 서버 시작에 필수. `RFP_CHROMA_HOST`가 있으면 `[embedding]`의 `provider`에 맞는 임베딩 연결 값도 필수 | 서버가 시작하지 않음. 코드에 기본값을 두지 않음. `[generation]`만 예외(4.3) |
| 우선 순위 | 프로세스 환경변수 → `.env` → 코드의 기본값               | `.env`의 `RFP_CONFIG_FILE`이 가리키는 파일 하나. |

- `RFP_CONFIG_FILE`은 어느 파일을 읽을지만 정합니다.
- 평가처럼 값을 바꿔 실행할 때는 `configs/01-baseline.toml`을 같은 폴더에 [실험 이름 규칙](experiment-naming.md)에 맞는 이름으로 복사해 변경하고 싶은 설정을 수정한 후, `RFP_CONFIG_FILE`에 그 파일을 명시합니다. 파일 이름이 실험 이름이 되고, 결과는 `{RFP_DATA_DIR}/runs/{실험 이름}/`에 모입니다.

검색 및 평가 CLI는 `retrieval.top_k`, `retrieval.metadata_similarity_threshold`(0~1), `embedding.provider`, `embedding.model`을 모두 검증합니다. CLI가 임베딩 객체를 생성해 벡터 저장소에 넘기고, 기관명·사업명 비교에 사용할 유사도 기준을 검색 모듈에 전달합니다.

검색·평가 CLI는 옵션이 없으면 무료 `DemoEmbeddings`를 쓰고, `--configs-provider`를 주면 `[embedding]`의 `provider`로 실제 임베딩을 씁니다. `--openai`는 예전 명령을 그대로 쓰기 위한 옵션이라 `provider`가 `openai`일 때만 받습니다. 실제 임베딩은 `provider`가 `openai`면 `OPENAI_API_KEY`, `local`이면 `RFP_LOCAL_EMBEDDING_BASE_URL`이 필요합니다. Compose는 두 값을 `api` 컨테이너에 전달합니다. `load_settings()`가 읽은 값을 CLI와 서버가 임베딩 생성 함수(`create_embeddings`)에 전달하며, 임베딩 모듈은 프로세스 환경변수를 변경하지 않습니다.

`chunking.path`는 색인, 서버, 검색 평가, 생성 평가가 함께 읽는 청크 파일이다. `RFP_DATA_DIR` 기준 상대경로로 적어 PC와 컨테이너가 같은 설정을 쓰고, 절대경로와 `..`은 받지 않는다. 경로는 `Settings.chunk_file`에서만 만들고, 명령줄 옵션으로는 바꿀 수 없다. 색인 이름에는 경로가 아니라 파일 내용의 해시가 들어가므로, 파일을 옮기고 `path`만 고치면 기존 색인을 그대로 쓴다.

`chunking.method`는 색인할 청크 파일의 `method` 값이다. 색인 생성, 검색, 평가가 청크 파일을 읽을 때 모든 행이 이 값인지 확인하고, Chroma 컬렉션 메타데이터의 `chunk_method`와도 대조한다. 색인하지 않는 parent 청크 파일(`parent_child.parent_path`)은 이 값과 대조하지 않는다. 다른 청크 방법을 쓰려면 이 값만 바꾸는 것으로는 부족하고, 머리말·본문을 나누는 코드(`vectorstore/documents.py`)도 그 형식을 지원해야 한다.

`parent_child`는 parent-child 검색을 켜는 section이다. 있으면 `chunking.path`는 child 청크 파일이고, `parent_child.parent_path`가 parent 청크 파일이다. 색인은 child로만 만들고 parent는 서버가 시작할 때 파일에서 읽어 메모리에 둔다. 그래서 `vectorstore.collection_name`도 child의 것 하나뿐이다. 질문마다 child를 `parent_child.candidate_k`개 찾아 서로 다른 parent를 최대 `retrieval.top_k`개 돌려준다. 두 파일의 짝이 맞지 않으면 서버가 시작하지 않는다. 동작은 [검색 문서](retrieval/retrieval.md#parent-child-검색)에 있다.

`hybrid`는 벡터 검색에 BM25를 더하는 section이고, `reranking`은 찾은 parent를 Cross-Encoder로 다시 줄 세우는 section이다. 둘 다 `parent_child`가 있어야 하고, 따로 쓰거나 함께 쓴다. 함께 쓰면 두 검색을 합친 parent `hybrid.n_parents`개를 CE가 줄 세워 `retrieval.top_k`개를 돌려준다. 채택한 값은 `configs/79-agent-prompt-rules-ce-hybrid-top-8.toml`에 있다(`method = "bm25_first"`, `n_bm25 = 4`, `n_parents = 8`, `top_k = 4`). BM25는 색인을 따로 만들지 않고 서버가 시작할 때 `chunking.path`의 child를 세어 메모리에 둔다. CE는 `requirements-reranking.txt`를 설치하고 모델을 `{RFP_DATA_DIR}/models`에 내려받아야 하며, `reranking.device`를 실행하는 장치에 맞게 적는다. 동작은 [검색 문서](retrieval/retrieval.md#하이브리드-검색)와 [CE 문서](retrieval/ce-parent-reranking.md)에 있다.

`vectorstore.collection_name`은 컬렉션 이름의 접두사다. 임베딩 제공자, 모델명과 원본 청크 파일에 따라 색인을 분리한다. `RFP_CHROMA_HOST`와 `RFP_CHROMA_PORT`는 [개발환경 가이드](development.md)에서 관리한다.

### 4.2. 소스코드에 반영되는 흐름
> 이 흐름은 이해를 돕기 위해 `top_k`를 예시로 한 흐름입니다. 

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Compose as Docker Compose
  participant Main as main.py
  participant Config as config.py
  participant 환경변수@{ "type": "database" }
  participant configs@{ "type": "database" }
  participant Tool as agents/tools/
  Compose->>Main: .env 값을 environment로 넘겨 api 시작
  Main->>Config: load_settings()
  Config->>환경변수: RFP_LOG_LEVEL, RFP_CONFIG_FILE 등
  환경변수-->>Config: 환경변수 → .env → 기본값 순으로 결정
  Config->>configs: RFP_CONFIG_FILE이 가리키는 파일
  configs-->>Config: [retrieval] top_k = 4
  Config->>Config: FileConfig로 검증
  alt 파일 없음, TOML 형식 오류, 모르는 key, 범위 밖 값
    Config--xMain: ConfigurationError (어느 항목인지 표시)
    Main--xCompose: 서버 시작 실패
  else 정상
    Config-->>Main: Settings 객체
    Main->>Main: app.state.settings에 저장
    Main->>Tool: 그래프를 만들 때 settings.retrieval.top_k 전달
    Tool->>Tool: retriever.retrieve(query, doc_ids, top_k=4)
  end
```

- 컨테이너 안에는 `.env`가 없습니다. Docker Compose가 `.env`를 읽어 `compose.yaml`의 `environment`로 넘깁니다. 만약 Docker 없이 실행하면 `config.py`가 저장소의 `.env`를 직접 읽습니다.
- 설정은 서버를 켤 때 한 번만 읽습니다. 실행 중에 설정 파일(`.toml`)을 고치면 서버를 다시 시작해야 합니다. docker compose로 서버를 띄웠을 때는 `docker compose watch`로 인해 `configs/`가 수정되면 자동으로 다시 시작합니다.
- `python -m src check`도 같은 `load_settings()`를 불러, 서버를 켜기 전에 설정 파일까지 검사합니다.

### 4.3. 주의할 점

- **LLM 연결 값은 `[llm]`의 `provider`에 따라 `.env`에 둡니다.** `openai`면 `OPENAI_API_KEY`, `local`이면 `RFP_LOCAL_LLM_BASE_URL`이 필요하고, 없으면 서버가 시작하지 않습니다. 모델 이름과 시간 제한은 `[llm]`에서 바꿉니다.
- **임베딩 연결 값도 같은 방식입니다.** `[embedding]`의 `provider`가 `openai`면 `OPENAI_API_KEY`, `local`이면 `RFP_LOCAL_EMBEDDING_BASE_URL`이 필요합니다. `provider`나 `model`을 바꾸면 색인 이름도 바뀌므로, 같은 설정 파일로 색인 CLI를 먼저 실행해야 서버가 시작합니다.
- **비밀 값은 `configs/`에 넣지 않습니다.** Public Repository라서 commit하면 그대로 공개됩니다. API key, password는 `.env`에 둡니다.
- **소스코드에서 설정을 직접 읽지 않습니다.** `os.environ`, `.env`, `configs/`의 파일을 열거나 `src.config`에서 값을 import하지 않고, `Settings`의 값을 인자로 받습니다. 그래야 테스트에서 값을 바꾸기 쉽고, 설정을 읽는 곳이 `src/config.py` 하나로 유지됩니다.
- **`top_k`처럼 검색 방식을 정하는 값은 LLM이 고르는 도구 인자로 열지 않습니다.** 검색 도구의 인자는 `query`, `doc_ids`뿐입니다.
- **`configs/`에 key를 추가하면 `src/config.py`의 model(`FileConfig` 등)에도 추가합니다.** model에 없는 key나 section은 오타로 보고 서버가 시작하지 않습니다. 아래 네 section을 뺀 모든 key가 필수이므로, 평가용으로 만든 다른 설정 파일에도 같은 key를 넣어야 합니다.
- **`[generation]`, `[parent_child]`, `[hybrid]`, `[reranking]`은 적지 않아도 됩니다.** 적지 않으면 꺼진 것으로 봅니다. 결과가 나온 실험설정 파일은 고칠 수 없어서, 필수로 하면 예전 실험설정을 읽을 수 없게 됩니다.
  - `[generation]`은 답변 생성 기법의 스위치입니다. 답변 생성 평가만 이 값을 쓰고 서버와 검색 평가는 쓰지 않습니다. 켜는 방법은 [techniques/README.md](../evaluation/generation/techniques/README.md)에 있습니다.
  - `[parent_child]`는 검색 방식을 바꿉니다. 서버, 에이전트 평가, 생성 베이스라인, 검색 평가, 검색 확인 CLI가 모두 이 값을 따릅니다. 검색 평가는 이때 근거 지표만 잽니다.
  - `[hybrid]`와 `[reranking]`도 검색 방식을 바꾸고, `[parent_child]`가 있어야 합니다. `[reranking]`의 key는 `src/config.py`의 `RerankingConfig`에 기본값이 있어 일부만 적어도 됩니다.
- **`src/retrieval/contract.py`의 `top_k=4` 기본값은 함수를 단독으로 부를 때(테스트 등)만 쓰입니다.** 서버에서는 항상 `Settings`의 값을 넘깁니다.
- **환경변수를 추가하면 `.env.example`과 `compose.yaml`의 `environment`에도 추가합니다.** `compose.yaml`에서 빠지면 Docker에서는 `.env`에 적은 값이 아니라 코드의 기본값이 쓰입니다.
- **`RFP_CONFIG_FILE`은 저장소 기준 상대경로(`configs/...`)로 씁니다.** image에는 `configs/`만 복사되므로 PC의 절대경로는 컨테이너에서 찾을 수 없습니다.
- **평가 결과에는 그때 쓴 설정 파일을 함께 남깁니다.** 서버 시작 log에도 `config_file`, `top_k`, LLM(`provider`, `model`, 시간 제한), `min_name_similarity`가 남습니다.

## 5. 의존 방향

### 5.1.FastAPI & Agent

- 실선 화살표: import 방향.
- 점선 화살표: `main.py`가 서버를 켤 때 한 번 객체를 만들어 연결하는 관계. 
- `공통`은 모든 폴더가 import하므로 화살표를 생략했습니다. 

> 새로 만드는 폴더는 `api/`, `schemas/`, `services/`, `db/` 4개입니다.
> 
> FastAPI & Agent 담당자가 새로 만들 파일 및 폴더에 실제 구현이 진행되면 회색으로 칠하고 `3. 폴더 구조`에 추가합니다. 

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TB
  MAIN["<b>main.py</b><br/>DB, 그래프,<br/>chat_service를<br/>준비하고 앱을 생성"]:::old

  subgraph COMMON["공통 · 모든 폴더가 사용"]
    CFG["<b>config.py</b><br/>환경변수, .env,<br/>configs/에서<br/>설정값을 읽음"]:::old
    EXC["<b>exceptions.py</b><br/>error를<br/>공통 형식으로<br/>바꿔서 응답"]:::old
  end

  subgraph API["api/ · HTTP"]
    ROUTER["<b>router.py</b><br/>endpoint를<br/>/api로 묶고<br/>서버 상태를 응답"]:::old
    subgraph EP["endpoints/"]
      E1["<b>auth.py</b><br/>로그인, 로그아웃을<br/>처리하고<br/>내 정보를 응답"]:::old
      E2["<b>chat.py</b><br/>대화를 생성·조회하고<br/>질문을 받아<br/>답변을 SSE로 전송"]:::old
      E3["<b>documents.py</b><br/>공고의 PDF,<br/>metadata,<br/>summary를 응답"]:::old
    end
    DEPS["<b>deps.py</b><br/>로그인을 확인하고<br/>DB 세션을 열며<br/>service 객체를 endpoint에 주입"]:::old
  end

  subgraph SCH["schemas/ · 요청 및 응답 스키마"]
    S1["<b>auth.py<br/>chat.py<br/>documents.py</b><br/>요청을 검증하고<br/>응답 형식을 정의"]:::old
  end

  subgraph SVC["services/"]
    AS["<b>auth_service.py</b><br/>비밀번호를 확인하고<br/>로그인한 사용자를<br/>찾음"]:::old
    CS["<b>chat_service.py</b><br/>대화를 생성·조회하고<br/>그래프를 실행해<br/>질문과 답변을 저장"]:::old
    DS["<b>document_service.py</b><br/>공고 metadata와<br/>PDF 파일을 찾고<br/>CSV를 검증해 적재"]:::old
    CLS["<b>client_service.py</b><br/>고객사 프로필 CSV를<br/>검증해 적재"]:::old
  end

  subgraph AG["agents/ · LangGraph"]
    G["<b>graph.py</b><br/>node를 연결하고<br/>다음 node를 결정"]:::old
    N["<b>nodes.py</b><br/>단계별 작업을 실행<br/><b>prompts.py</b><br/>LLM 지시문을 보관"]:::old
    ST["<b>state.py</b><br/>그래프 상태, 출처와<br/>chat_service와<br/>주고받는 형식을 정의"]:::old
    T["<b>tools/</b><br/>공고와 고객사를<br/>조회·검색하고 계산<br/>(도구 7개, 되묻기는 7단계)"]:::old
  end

  subgraph DB["db/ · PostgreSQL"]
    D1["<b>crud.py</b><br/>데이터를<br/>조회하고 저장"]:::old
    D2["<b>models.py</b><br/>테이블을 정의<br/><b>database.py</b><br/>DB에 연결<br/><b>migrate.py</b><br/>테이블 구조를<br/>최신으로 맞춤"]:::old
  end

  subgraph LLM["llm/"]
    L1["<b>client.py</b><br/>설정에 따라<br/>OpenAI API 또는<br/>로컬 모델에 연결"]:::old
  end

  subgraph RAG["검색"]
    R["<b>retrieval/</b><br/>질문과 관련된<br/>chunk를 찾음"]:::old
    V["<b>vectorstore/</b><br/>벡터를 저장하고<br/>비슷한 벡터를 찾음"]:::old
    EM["<b>embeddings/</b><br/>텍스트를 벡터로 변환"]:::old
  end

  MAIN --> ROUTER --> EP
  MAIN -.-> CS
  MAIN -.-> AG
  MAIN -.-> DB
  MAIN -.-> LLM
  EP --> DEPS
  EP --> SCH
  EP --> SVC
  DEPS --> SVC
  DEPS --> DB
  CS --> AG
  SVC --> DB
  G --> N
  N --> ST
  T --> ST
  T --> DB
  T --> RAG
  D1 --> D2
  R --> V --> EM

  classDef new fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  classDef old fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

**의존 규칙**

1. `api → services → agents → db · llm · retrieval` 한 방향으로만 import합니다.
    - endpoint는 service만 호출합니다. `crud.py`와 DB 세션을 직접 쓰지 않습니다.
    - endpoint와 service 파일은 1:1로 대응합니다. (`auth`, `chat`, `documents`)
    - `client_service.py`는 endpoint가 없습니다. `src/__main__.py`의 `load-clients`만 씁니다.
    - `api/`에서는 `deps.py`만 DB 세션을 열기 위해 `db/database.py`를 import합니다.
    - `agents/`는 FastAPI를 모르므로 평가 시 스크립트로 바로 실행할 수 있어 테스트에 용이합니다. 
    - `nodes.py`는 `llm/`과 `tools/`를 import하지 않습니다. `main.py`가 LLM과 도구를 만들어 `build_graph`에 넘기므로, 테스트에서는 가짜 LLM을 넘깁니다.
2. PostgreSQL 조회와 저장은 `db/crud.py`에만 둡니다. 
    - service와 도구가 같은 함수를 씁니다. 
    - 체크포인트 테이블만 `AsyncPostgresSaver`가 직접 관리합니다.

**참고사항**

1. `src/__main__.py`는 개발환경 점검용 '명령'이며 서버 코드와는 관계없습니다. `src/main.py`는 FastAPI 앱을 만드는 진입점입니다. 

### 5.2. RAG pipeline

파싱 → 청킹 → 임베딩 → 적재 → 검색 → [평가] → 생성 → [평가] 순서입니다.

- 실선 화살표: 데이터가 흐르는 방향. 점선 화살표: `main.py`가 서버를 켤 때 검색기를 넣어 주는 관계.
- 회색은 구현된 것, 파란색은 아직 만들지 않은 것입니다. 구현되면 회색으로 바꿉니다.
- subgraph 제목의 `pipelines/...` 파일은 그 단계를 한 번에 실행하는 명령입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TB
  RAW[("원본 RFP<br/>HWP · PDF")]
  CH[("청크 파일<br/>processed/chunks/{청크 버전}/")]
  VS[("Chroma<br/>컬렉션")]

  subgraph PREP["① 파싱 · 청킹<br/>pipelines/run_pipeline.py"]
    P1["<b>parsers/</b><br/>텍스트와 표를<br/>추출하고<br/>metadata를 만듦"]:::old
    C1["<b>chunking/</b><br/>문서 구조를 따라<br/>청크를 나눔"]:::old
  end

  subgraph IDX["② 임베딩 · 적재<br/>pipelines/rag/build_index.py"]
    I0["<b>chunking/<br/>embedding_input.py</b><br/>청크 파일과<br/>해시를 읽음"]:::old
    I1["<b>vectorstore/index.py</b><br/>색인 이름을 정하고<br/>임베딩과<br/>Chroma 연결을 준비"]:::old
    I2["<b>vectorstore/documents.py</b><br/>청크를 검증해<br/>Document로 변환"]:::old
    I3["<b>embeddings/</b><br/>demo, OpenAI 또는<br/>로컬 서버 임베딩"]:::old
    I4["<b>vectorstore/chroma.py</b><br/>색인을 만들고<br/>다시 쓸 때 검증"]:::old
  end

  subgraph RET["③ 검색 · retrieval/<br/>CLI: pipelines/rag/search.py"]
    R1["<b>filters.py</b><br/>기관명·사업명으로<br/>공고 범위를 정함"]:::old
    R2["<b>chroma_retriever.py</b><br/>질문과 가까운<br/>청크 top_k개를 찾음"]:::old
    R3["<b>context.py</b><br/>검색 결과에<br/>출처를 붙임"]:::old
  end

  subgraph GEN["④ 생성 · agents/ · llm/"]
    G1["<b>main.py</b><br/>factory.py가 만든<br/>검색기를 넣어 줌"]:::old
    G2["<b>tools/retrieve.py</b><br/>Retriever 계약으로<br/>본문을 검색"]:::old
    G3["<b>graph.py · nodes.py</b><br/>답변을 쓰고<br/>출처를 붙임"]:::old
  end

  subgraph EV["[평가] · evaluation/"]
    E1["<b>retrieval/</b><br/>검색 평가<br/>V0 50문항"]:::old
    E2["<b>generation/baseline.py</b><br/>그래프 없이 검색 결과로<br/>답변을 만들어<br/>answers.jsonl에 기록"]:::old
    E4["<b>에이전트 답변 기록</b><br/>질문셋을 그래프로<br/>실행해 answers.jsonl에<br/>기록 (예정)"]:::new
    E3["<b>generation/</b><br/>채점 모델로<br/>답변을 채점"]:::old
  end

  RAW --> P1 --> C1 --> CH --> I0 --> I2 --> I4
  I3 --> I1 --> I4 --> VS
  VS --> R2
  R1 --> R2 --> R3
  R2 --> G2 --> G3
  G1 -.-> G2
  R2 --> E1
  R3 --> E2 --> E3
  G3 --> E4 --> E3

  classDef new fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  classDef old fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

**의존 규칙**

1. `pipelines/`는 `parsers/`, `chunking/`, `embeddings/`, `vectorstore/`, `retrieval/` 같은 기능 폴더를 가져다 쓰고, 기능 폴더는 `pipelines/`를 import하지 않습니다.
    - 서버(`main.py`)와 평가(`evaluation/`)도 같은 기능 함수를 씁니다. 예를 들어 색인을 준비하는 `prepare_index()`는 CLI가 아니라 `vectorstore/index.py`에 둡니다.
2. 검색 구현은 `retrieval/contract.py`의 `Retriever` 계약만 지키면 바꿀 수 있습니다. 에이전트 도구는 계약만 알고, 어떤 검색기를 쓸지는 `main.py`가 정합니다.
3. `parsers/v1/`과 `chunking/`의 스크립트는 `python -I src/...`처럼 파일 경로로 실행하므로, 옮길 때는 데이터 담당과 먼저 정합니다.


## 6. 사용자 질문 하나가 처리되는 흐름

답변은 HTTP 연결과 분리된 별도 task에서 만듭니다. 사용자와 SSE 연결이 끊겨도 run은 끝까지 실행하고 저장할 수 있게 하기 위함입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  WEB["Web"]:::old

  subgraph HTTP["HTTP 연결 · 끊길 수 있음"]
    CHAT["<b>endpoints/chat.py</b><br/>event를 SSE로 전송"]:::new
  end

  subgraph TASK["별도 task · 끝까지 실행"]
    CS["<b>chat_service.py</b><br/>답변 중인<br/>대화 번호만<br/>메모리에 기록"]:::new
    G["<b>agents/graph.py</b><br/>astream"]:::new
  end

  subgraph STORE["저장소"]
    PG[("PostgreSQL<br/>대화, 공고,<br/>그래프 상태")]:::old
    VDB[("Chroma<br/>벡터 DB")]:::old
  end

  MODEL["OpenAI API<br/>또는 로컬 모델"]:::old

  WEB -- "① 질문" --> CHAT
  CHAT -- "② 실행 요청" --> CS
  CS -- "③ 질문 저장<br/>⑥ 답변 저장" --> PG
  CS -- "④ 실행 또는 재개" --> G
  G -- "⑤ 진행 단계, 답변" --> CS
  CS -- "event" --> CHAT
  CHAT -- "SSE" --> WEB
  G -- "공고 조회<br/>상태 저장" --> PG
  G -- "본문 검색" --> VDB
  G -- "모델 호출" --> MODEL

  classDef new fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  classDef old fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

## 7. 에이전트 그래프

> 설계가 변경되면 이 그래프를 수정해야합니다. 

동그라미는 `nodes.py`의 node 함수, 마름모는 `graph.py`의 분기 함수입니다.

### 7.1. 지금 (BACKLOG 5단계)

`agent`가 도구를 고르고, 필요한 정보가 모이면 `AnswerDraft` 도구를 불러 답변을 냅니다. `answer`는 그 답변의 출처를 검사합니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TD
  subgraph GRAPH["graph.py · build_graph(checkpointer, llm, tools)"]
    S([START]) --> A((agent))
    A --> RA{route_after_agent}
    RA -- "그 밖의 도구 호출" --> TN((tools))
    TN -- "도구 결과, 출처" --> A
    RA -- "AnswerDraft만 부름" --> ANS((answer))
    ANS --> E([END])
  end

  subgraph TOOLS["tools/"]
    T1["<b>notices.py</b><br/>select_rfp_with_metadata<br/>select_metadata_with_doc_ids"]:::old
    T2["<b>retrieve.py</b><br/>retrieve_with_query_and_doc_ids"]:::old
    T3["<b>calculate.py</b><br/>calculate<br/>days_between"]:::old
    T5["<b>clients.py</b><br/>select_clients_with_profile<br/>select_profile_with_client_ids"]:::old
  end

  TN -.-> T1 & T2 & T3 & T5

  classDef old fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

- **`agent`**: 대화 기록과 도구 목록을 LLM에 보내 다음에 부를 도구를 받습니다. 도구 목록에는 답변을 내는 `AnswerDraft`가 함께 들어 있고, LLM은 매번 도구를 하나 이상 불러야 합니다(`tool_choice="required"`). 필요한 정보가 모였거나 더 찾을 수 없으면 `AnswerDraft` 하나만 불러 답변 본문과, 근거 번호 `[n]`마다 `source_id`와 인용할 문장을 냅니다. `AnswerDraft`는 실행하는 도구가 아니고, `answer`가 그 인자를 답변 초안으로 씁니다.
- **`tools`**: 도구를 실행합니다. 도구는 LLM이 읽을 결과와 출처 목록을 함께 돌려주고, 출처는 state의 `sources`에 `source_id`별로 쌓입니다. 인자가 틀리면 오류를 LLM에 알려 다시 고르게 합니다. `AnswerDraft`를 다른 도구와 함께 부르면 답변을 받지 않고, 도구 결과를 본 뒤 `AnswerDraft`만 다시 부르라고 알립니다.
- **`answer`**: LLM을 부르지 않고 `agent`가 낸 답변의 번호와 출처를 검사해(`build_citations`) citation을 채웁니다. 번호와 출처가 맞지 않으면 틀린 이유를 LLM에 알려 도구 없이 한 번 다시 쓰게 하고, 또 틀리면 답변을 저장하지 않고 실패(`AGENT_FAILED`)로 끝냅니다. 버린 답변과 틀린 이유는 checkpoint에(성공하면 state의 `rejected_drafts`, 실패하면 오류 문구), 틀린 이유와 `source_id`는 log에도 남깁니다.

출처의 `source_id`는 다섯 종류입니다. 아래 둘은 고객사 프로필을 가리키고, citation의 `doc_id`와 `page`가 `null`이며 `client_id`와 `field`가 있습니다.

| `source_id` | 가리키는 곳 | citation의 `page`, `quote` |
| --- | --- | --- |
| `R023:budget`, `R023:duration`, `R023:deadline` | metadata 값의 근거 위치 | `documents`의 page와 원문(`budget_quote` 등) |
| `R023#0006` | 검색한 chunk | LLM이 고른 문장(chunk에 있을 때만)과 그 문장이 있는 page. 문장이 없으면 chunk의 시작 page |
| `R023` | 공고 자체 | 둘 다 `null` |
| `C001` | 고객사의 회사 기본값(`field`는 `clients`) | `page`는 `null`, `quote`는 그 행을 한 줄로 적은 글 |
| `C001:projects:9f3a1c2e`, `C001:staff:5b1e0c2a` | 고객사의 실적, 인력, 자격 한 행(`field`는 가운데 값). 끝은 그 행을 한 줄로 적은 글의 해시라서, 다시 적재해도 같은 `source_id`는 같은 글 | 위와 같음 |

chunk는 두 쪽 이상에 걸쳐있을 수 있습니다. 검색 결과에는 chunk를 이루는 조각마다 page를 적은 `spans`가 함께 오고, `answer` 노드가 이 값으로 `quote`가 시작하는 page를 찾습니다. 

### 7.2. 계획 (6, 7단계까지)

6단계에서 `grade`, `rewrite`, `verify`, `abstain`을, 7단계에서 `ask_user`를 추가합니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TD
  subgraph GRAPH["graph.py · build_graph(checkpointer, llm, tools)"]
    S([START]) --> A((agent))
    A --> RA{route_after_agent}
    RA -- "ask_user 호출" --> ASK((ask_user)):::new
    ASK -- "사용자 답" --> A
    RA -- "AnswerDraft만 부름" --> ANS((answer))
    RA -- "6회 미만" --> TN((tools))
    RA -- "6회 도달" --> X((abstain)):::new
    TN --> GR((grade)):::new
    GR --> RG{route_after_grade}:::new
    RG -- "관련 있음" --> A
    RG -- "관련 없음,<br/>재작성 2회 미만" --> RW((rewrite)):::new
    RG -- "재작성 2회 도달" --> X
    RW -- "새 질의" --> TN
    ANS --> V((verify)):::new
    V --> RV{route_after_verify}:::new
    RV -- "통과" --> E([END])
    RV -- "첫 실패" --> ANS
    RV -- "두 번째 실패" --> X
    X --> E
  end

  subgraph TOOLS["tools/"]
    T1["<b>notices.py</b><br/>select_rfp_with_metadata<br/>select_metadata_with_doc_ids"]:::old
    T2["<b>retrieve.py</b><br/>retrieve_with_query_and_doc_ids"]:::old
    T3["<b>calculate.py</b><br/>calculate<br/>days_between"]:::old
    T5["<b>clients.py</b><br/>select_clients_with_profile<br/>select_profile_with_client_ids"]:::old
    T4["<b>ask_user.py</b><br/>ask_user"]:::new
  end

  TN -.-> T1 & T2 & T3 & T5
  ASK -.-> T4

  classDef new fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  classDef old fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

파란색은 아직 만들지 않은 것입니다.

## 8. 결정

| 항목 | 결정 |
| --- | --- |
| 배포 | Docker Compose로 `api`, `db`, `chroma` 컨테이너를 따로 실행. DB 데이터는 volume에 보관하고, 데이터 폴더(`RFP_DATA_DIR`, 기본값 `data/`)는 `api`의 `/app/data`에 읽기 전용으로 연결 |
| DB | SQLAlchemy `AsyncSession` |
| DB 드라이버 | psycopg 3 하나로 통일. `AsyncPostgresSaver`에 필요하고 SQLAlchemy도 지원 |
| 벡터 DB | `pipelines/rag/build_index.py`가 별도로 색인하고 `chroma-data` 볼륨에 저장한다. `api`는 `RFP_CHROMA_HOST`가 있으면 시작할 때 청크 파일(설정 파일의 `[chunking] path`, `RFP_DATA_DIR` 기준)의 해시와 `[embedding]`으로 색인 이름을 정해 그 색인을 열고, 검색 도구에 `ChromaRetriever`를 넘긴다. 색인이 없거나 맞지 않으면 시작하지 않고, 문서를 임베딩하지 않는다. `RFP_CHROMA_HOST`가 없으면(테스트, Docker 없는 개발) 가상 공고 4건(`SampleRetriever`)으로 검색한다. 검색 범위는 PostgreSQL에서 고른 `doc_ids`로 지정 |
| 체크포인터 | `AsyncPostgresSaver`. 앱 테이블과 같은 데이터베이스에 저장하고, 서버를 켤 때 `setup()`으로 테이블을 준비. SQLAlchemy를 쓰지 않으므로 psycopg 연결 pool을 따로 둠 |
| 테이블 구조 버전 | Alembic. 서버를 켤 때 `upgrade head`를 자동으로 실행. 앱 테이블만 관리하고 checkpoint 테이블은 `setup()`에 맡김. 규칙은 [development.md](development.md#db-구조-버전) |
| ID | DB는 `BIGINT` identity, API는 `c_7`처럼 앞에 글자를 붙인 문자열. conversation은 LangGraph `thread_id`도 `c_7` |
| login session | `itsdangerous`로 consultant id와 발급 시각을 서명한 cookie. 서버에 저장하지 않으므로 logout은 cookie만 지우고, 복사해 둔 cookie는 7일까지 유효. 서명 key는 `RFP_SESSION_SECRET`(32자 이상). 공개 저장소에 값이 남지 않도록 기본값을 두지 않음 |
| 비밀번호 | `argon2-cffi`의 argon2id hash. 없는 email도 hash를 한 번 확인해 응답 시간으로 계정 유무를 알 수 없게 함 |
| 계정 등록 | 회원가입 API 없이 `python -m src add-consultant`로 등록. 비밀번호는 8자 이상 |
| 사용자의 대화 이력 | PostgreSQL에 저장. 서버를 재시작해도 유지 |
| service 객체 | `auth_service`, `document_service`는 `deps.py`가 요청마다 DB 세션을 넣어 생성. `chat_service`는 `main.py`가 서버를 켤 때 한 번 생성하고, DB 세션은 필요할 때 직접 엶 |
| 답변 중인 대화 | 대화 번호만 `chat_service`의 메모리에 기록. 따라서 **uvicorn worker는 1개로 고정** |
| 그래프 실행 | 요청과 별개의 task로 실행. 연결이 끊겨도 끝까지 실행해 답변을 저장하고, 서버를 끌 때만 취소 |
| 그래프와 `chat_service`의 약속 | `agents/state.py`에 둠. 진행 상태는 `send_status(step)`, 답변은 state의 `result`, 되묻기는 `interrupt`. `chat_service`는 그래프를 import하지 않고 `main.py`가 넘겨 준 것을 씀 |
| 재시도 | 마지막 message가 같은 내용의 user message면 새로 저장하지 않고, 끝나지 않은 step부터 이어서 실행. 내용이 다르면 새 질문으로 저장 |
| 질문 길이 상한 | 환경변수 `RFP_MAX_QUESTION_LENGTH`(기본값 4000). 모델의 입력 한도에 맞춰 조절 |
| PDF 찾기 | `documents.file_name`의 확장자를 `.pdf`로 바꿔 `RFP_DATA_DIR`의 `raw/PDF/`에서 찾음. DB의 파일명은 NFC로 맞추지만 macOS에서 복사한 PDF는 이름이 NFD일 수 있고 Linux는 둘을 다른 이름으로 보므로, NFC와 NFD로 모두 찾음. 중복 공고는 `duplicate_of`가 가리키는 대표 공고의 PDF를 씀. 적재할 때 PDF가 없는 공고는 저장하고 경고로 모두 알려 줌 |
| `documents` 컬럼 이름 | 데이터 파트의 CSV 열 이름 그대로(`project_name`, `agency`, `budget_krw` 등). metadata 응답의 key도 같은 이름이라 변환하지 않음 |
| `documents`에 넣는 값 | 한 값은 한 컬럼에만 둠. 예산은 `budget_krw` 하나(21억이 넘는 공고가 있어 `BIGINT`), 마감은 `bid_deadline_date`, `bid_deadline_time`, `bid_deadline_raw`. `category`는 값 하나, `domain`, `tech_tags`, `keywords`는 `TEXT[]`. CSV의 `verified`, `budget_check`, `g2b_budget_krw`, `other_notices`는 저장하지 않음 |
| 공고 적재 | `python -m src load-documents --file <CSV>`. 같은 `doc_id`는 값을 바꾸고(upsert), 틀린 값이 하나라도 있으면 아무것도 저장하지 않음. 한 문장으로 실행해 `duplicate_of`가 같은 파일의 다른 공고를 가리킬 수 있음 |
| 중복 공고 | 내용이 같은 공고(`R075` = `R006` 등)도 모두 저장하고 `duplicate_of`에 원래 공고를 적음. `doc_id`로 조회하면 자기 값을 반환 |
| summary | 테이블을 두지 않음. `GET /documents/{doc_id}/summary`는 mock이고 만드는 방식은 BACKLOG 11단계에서 정함. 에이전트의 summary 도구는 만들지 않고 mock도 두지 않음. metadata에 없는 정보는 모두 `retrieve_with_query_and_doc_ids`로 찾음. 필요해지기 전에 만들지 않고(YAGNI) 그래프 로직을 단순하게 두기 위함이며, 일정이 남으면 11단계에서 추가 |
| LLM 연결 | `langchain-openai`의 `ChatOpenAI` 하나로 OpenAI API와 로컬 모델(OpenAI 호환 서버)에 연결. `[llm]`의 `provider`가 `openai`면 `OPENAI_API_KEY`, `local`이면 `RFP_LOCAL_LLM_BASE_URL`을 씀. 로컬 LLM 서버는 팀 VM의 vLLM(모델 이름 `qwen3.5-9b`, tool calling 켬). 서버는 Docker 다리 주소(`172.17.0.1:8010`, VM 안과 VM의 컨테이너에서만 닿음)에 열고, VM에서 Docker 없이 실행하면 `http://172.17.0.1:8010/v1`, Docker Compose로 실행하면 `http://host.docker.internal:8010/v1`로 부름. 켜고 끄는 법은 [local-models.md](local-models.md) |
| LLM 시간 제한 | 요청 한 번에 `timeout_seconds`(120초), 실패하면 `max_retries`(2번)까지 다시 시도. 그래프 전체의 시간 제한은 두지 않음. 도구 호출 횟수 한도는 6단계에서 추가함. 그 전에는 LangGraph의 기본 반복 한도만 있는데, 설치된 `langgraph` 1.3.4의 기본값은 10007이라 사실상 한도가 없음 |
| citation | 도구가 값마다 출처(`doc_id`, 사업명, page, 원문)를 붙이고 LLM은 `source_id`만 고름. `doc_id`, `title`, `page`는 코드가 채워 LLM이 지어낼 수 없게 함. metadata 값의 `quote`는 `documents`의 원문을 그대로 쓰고, chunk의 `quote`는 chunk에 있는 문장만 내보냄 |
| 문서에 위치가 없는 값 | 나라장터에서 가져온 마감처럼 공고 문서에 위치가 없는 값은 본문을 검색해 근거를 찾고, 없으면 citation 없이 "나라장터 기준이며 공고 문서에서는 위치를 찾지 못했습니다"라고 답함. 사실에는 사용자가 문서에서 바로 확인할 수 있는 근거를 붙이는 것이 원칙이므로, 근거가 없다는 것도 숨기지 않음 |
| 공고 찾기 | `crud.search_documents`. 기관명과 사업명은 PostgreSQL `pg_trgm`으로 비슷한 이름을 찾아 점수순으로 정렬하고, 예산, 사업기간, 마감은 범위로 거름. 범위 조건에 쓴 값이 비어 있는 공고는 빼고 그 건수를 알려 줌. 기준값 `min_name_similarity`(0.6)의 근거는 [development.md](development.md#비슷한-이름-찾기) |
| 검색 결과 | 검색 도구는 점수가 낮아도 `top_k`개를 그대로 돌려줌. 관련 없는 결과는 6단계의 `grade`가 거름 |
| 계산 | LLM이 계산하지 않고 `calculate`(사칙연산만 받는 `ast` 계산기)와 `days_between`(날짜 차이)을 부름. `eval`은 쓰지 않음 |
| 테스트의 LLM | 자동 테스트는 정해진 응답을 내는 가짜 LLM(`tests/fake_llm.py`)을 `build_graph`에 넘김. `tests/conftest.py`가 `OPENAI_API_KEY`를 가짜 값으로 고정하므로 `.env`에 실제 key가 있어도 쓰이지 않음. 실제 LLM은 Postman E2E에서만 부름 |
| SSE의 `summary` step | 삭제. 보낼 도구가 없음 |
| SSE의 `client` step | 고객사 도구를 부를 때 보냄. `status`의 step은 7종류 |
| 고객사 프로필 테이블 | `clients`와 하위 테이블 `client_qualifications`, `client_projects`, `client_staff`. 하위 테이블은 `client_id` 외래 키(`ON DELETE CASCADE`). 값은 공고 문서의 표기대로 한글로 저장(`중기업`, `직접생산확인`, `특급`). 멘토 답변에 따라 컬럼이 바뀔 수 있어, 컬럼 정의와 `info`(`label`, `choices`, `pattern`, `schema`)를 `models.py` 한 곳에 두고 CSV 변환(`client_service.py`)과 도구 결과(`tools/clients.py`)는 컬럼을 그대로 돌며 만듦. 컬럼 추가는 `models.py`, 새 revision, CSV 열만 고침 |
| 고객사 적재 | `python -m src load-clients --file data/raw/clients_profiles.csv`. CSV 한 파일에 `table` 열로 4개 테이블의 행을 구분. 하위 행에 고유 key가 없어 upsert하지 않고 한 transaction에서 모두 지우고 다시 넣음. 틀린 값이 하나라도 있으면 아무것도 저장하지 않음 |
| 고객사 찾기 | `crud.search_clients`. 조건은 모두 AND이고, 실적 조건은 한 실적이, 인력 조건은 한 사람이 모두 만족해야 함. 자격의 유효기간, 재직 기간, 제재는 기준일(`as_of_date`, 비우면 오늘)로 판단. 이름은 공고와 같은 `pg_trgm` 기준값(`min_name_similarity`)을 씀 |
| 고객사 citation | `Citation`에 `client_id`, `field`를 더함. 고객사 citation은 `doc_id`와 `page`가 `null`이고 `quote`는 그 행을 한 줄로 적은 글. 공고 citation은 두 값이 `null`. 고객사 조회 REST endpoint는 두지 않음 |
| 실패 log | 그래프가 실패하면 오류 종류와 실패한 위치만 남기고 오류 문구는 남기지 않음. LLM 제공자의 오류 문구에 API key 일부가 들어 있을 수 있음 |
| 모델 비교 방식 | OpenAI Track(임베딩, LLM 모두 OpenAI API)으로 성능을 개선하고 결정함. Local Track(임베딩, LLM 모두 로컬 모델)은 마지막에 한 번 적용해 비교하고 결정에는 쓰지 않음(2026-12-19 회의). 로컬 임베딩 서버는 `[embedding] provider = "local"`과 `RFP_LOCAL_EMBEDDING_BASE_URL`로 연결함(켜기와 점검은 [local-models.md](local-models.md#8-임베딩-서버)). PIXIE가 요구하는 질문 앞의 `query: `는 검색 코드에 아직 없어 비교 전에 추가해야 함 |
| 개발 순서 | 6단계(grade, rewrite, verify, abstain)보다 9단계의 베이스라인 측정을 먼저 함. 5단계 그래프에 실제 검색을 붙여 50문항의 도구 호출 수, 비용, 검색·생성 성능을 재고, 측정 결과가 근거가 되는 장치만 추가함(2026-12-21) |

## 9. 논의 필요 사항