# RFP Insight Architecture
**변경 이력**
| 날짜 | 목적 |
| -- | -- |
|2026-12-16 | 최초 생성. FastAPI와 LangGraph를 구현하기 위한 `src/` 구조 추가. API 형식은 [API.md](API.md)를 따릅니다. | 
|2026-12-18 | BACKLOG 2단계 구현. login과 conversation 생성, Alembic으로 테이블 구조 버전 관리. 3장 폴더 구조, 5.1 의존 방향, 8장 결정 갱신 |
|2026-12-19 | BACKLOG 4단계 구현. 공고 metadata 적재와 조회. `documents` 컬럼 이름을 데이터 파트의 CSV 열 이름으로 변경, summary endpoint는 mock 유지, 에이전트의 summary 도구는 두지 않음. 3장, 5.1, 6장, 7장, 8장 갱신 |
|2026-12-21 | 임베딩·검색·평가 베이스라인 구현 및 Chroma 영구 저장 구성. 3장 폴더 구조, 4장 설정, 8장 결정 갱신 |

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
| **AI** | LLM | Qwen3.5-9B |
| | LLM 호출 규격 | `ChatOpenAI` |
| | 로컬 서빙 프레임워크 | 미정 (유력 후보: vLLM) |
| | 임베딩 모델 | 미정 |
| | 벡터 DB | Chroma (별도 컨테이너) |
| | 실행 기록 관리 | Langfuse Cloud |

## 2. 개념적 시스템 구성

```mermaid
flowchart TD
    A[RFP Document] --> B[Document Parsing]
    B --> C[Text Chunking]
    C --> D[Embedding]
    D --> E[(Vector Store)]
    F[User Query] --> G[Retrieval]
    E --> G
    G --> H[LLM / Agent]
    H --> I[Response]
``` 
- TODO: 가로 레이아웃으로 정리하기.

## 3. 폴더 구조

> 폴더 및 파일이 추가되거나 수정되면 이 아키텍처를 수정해야합니다. 

```text
team2-rfp-insight/
├── .github/                  # GitHub 협업 설정
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
│       └── python-ci.yml      # PR 자동 점검
│
├── src/                      # 재사용 가능한 핵심 기능 및 모듈을 관리
│   ├── __main__.py           # 로컬 환경 점검, 계정 등록(add-consultant), 공고 적재(load-documents) CLI
│   ├── main.py               # FastAPI 앱 진입점
│   ├── config.py             # .env와 configs/의 설정 로딩 (4절)
│   ├── exceptions.py         # error를 공통 형식으로 변환
│   ├── api/                  # HTTP endpoint
│   │   ├── router.py         # endpoint를 /api로 묶음, health
│   │   ├── deps.py           # login 확인, DB session, service 주입
│   │   ├── endpoints/        # 구현하지 않은 endpoint는 고정된 예시 응답(mock)을 반환
│   │   │   ├── auth.py       # login, logout, 내 정보
│   │   │   ├── chat.py       # conversation, message (SSE). conversation 목록은 아직 mock
│   │   │   └── documents.py  # 공고 metadata. PDF와 summary는 아직 mock
│   │   ├── mock_responses.py # mock 응답 값. 실제 구현으로 모두 바꾸면 삭제
│   │   └── mock.pdf          # mock용 가상 PDF. 함께 삭제
│   ├── schemas/              # 요청 및 응답 스키마 (auth, chat, documents)
│   ├── services/             # endpoint가 호출하는 기능
│   │   ├── auth_service.py   # 비밀번호 확인, session cookie 값 서명과 검증
│   │   ├── chat_service.py   # conversation 생성, 질문 저장과 그래프 실행, 지난 message 조회
│   │   └── document_service.py # 공고 metadata 조회, metadata CSV 검증과 적재
│   ├── db/                   # PostgreSQL
│   │   ├── database.py       # DB 연결. SQLAlchemy engine과 checkpointer용 psycopg pool
│   │   ├── models.py         # 테이블 정의
│   │   ├── crud.py           # 조회와 저장
│   │   ├── sample_documents.csv # 적재를 확인할 때 쓰는 가상 공고 3건
│   │   ├── migrate.py        # 서버를 켤 때 테이블 구조를 최신 revision으로 맞춤
│   │   └── migrations/       # Alembic 실행 환경(env.py)과 revision(versions/)
│   ├── parsers/              # 문서 파싱
│   ├── chunking/             # 텍스트 분할
│   │   └── embedding_input.py # 청크 JSONL 로딩 및 임베딩 입력 변환
│   ├── embeddings/           # 임베딩 모델 연동
│   │   ├── rfp_demo.py      # 로컬 테스트용 문자 기반 임베딩
│   │   └── rfp_openai.py    # OpenAI 임베딩 모델 생성
│   ├── vectorstore/          # 벡터 데이터 저장 및 관리
│   │   ├── chroma.py        # HTTP 연결, 색인 생성 및 재사용 검증
│   │   └── memory.py        # 테스트 전용 메모리 Chroma
│   ├── retrieval/            # 관련 문서 검색
│   │   ├── contract.py       # 검색 함수의 입출력 형식
│   │   ├── chroma.py        # Retriever 계약에 맞춘 비동기 Chroma 검색 및 결과 변환
│   │   ├── rfp_search.py    # 기관명·사업명 필터와 출처 표시
│   │   ├── sample.py         # 가상 공고를 사용하는 키워드 검색
│   │   └── sample_chunks.jsonl # 샘플 검색용 가상 공고
│   ├── llm/                  # LLM 연동 및 응답 생성
│   ├── agents/               # Agent 구현
│   │   ├── state.py          # 그래프 state, chat_service와 주고받는 형식
│   │   ├── mock_graph.py     # 고정 응답을 주는 LangGraph. BACKLOG.md 5단계에서 실제 그래프로 바꾸고 삭제
│   │   └── tools/            # Agent 도구
│   ├── pipelines/            # 각 모듈의 기능을 하나의 실행 흐름으로 연결
│   │   ├── rfp_index.py     # 최초 색인 CLI와 공통 연결 설정
│   │   └── rfp_baseline.py  # 청크 미리보기 및 기존 색인 검색 CLI
│   └── utils/                # 공통 유틸리티
│       ├── ids.py            # DB의 정수 ID와 API의 c_7, m_102 형식 변환
│       └── rfp_documents.py # 구조 청크 검증 및 LangChain Document 변환
│
├── configs/                  # 모델, 시나리오 및 실행 환경별 설정을 관리
│   └── baseline.toml         # 검색, 임베딩 및 컬렉션 설정
│
├── data/                     # 데이터 관리
│   ├── raw/                  # 원본 문서
│   ├── processed/            # 파싱 및 전처리 결과
│   ├── vectorstore/          # 벡터 인덱스
│   └── evaluation/           # 평가용 데이터 세트
│
├── evaluation/               # 검색 성능 평가
│   ├── experiment.py         # 평가 CLI, 색인 검증 및 실험 설정 기록
│   ├── dataset.py            # V1 질문 파일 검증 및 검색 라벨 연결
│   ├── baseline.py           # 평가용 검색 조건 변환 및 검색 시간 측정
│   ├── evaluate.py           # 조건별 검색 실행, 문항별 기록 및 재채점
│   ├── chunk_lookup.py       # 청크 ID로 원본 청크 조회
│   ├── matching.py           # 검색 결과와 정답 인용 근거 대조
│   ├── scoring.py            # 문항별 점수 계산 및 집계
│   ├── analysis.py           # 실험 결과 비교표 및 실패 사례 분석
│   └── metrics/              # 근거 검색, 문서 순위 및 지연 시간 지표
│
├── notebooks/                # 개별 기능 검증, 데이터 분석 및 모델 실험
├── tests/                    # 구현된 기능의 정상 작동 여부를 검증
│   ├── evaluation/           # 평가 데이터 로딩, 근거 매칭, 지표 및 실험 실행 테스트
│   ├── test_chroma_index.py # 디스크 색인 재사용 및 오류 처리
│   ├── test_chroma_docker.py # 선택 실행하는 컨테이너 재생성 테스트
│   ├── test_chroma_store.py  # Chroma 컬렉션 격리, 검색 및 필터 테스트
│   └── postman/              # Postman에 import해 실행 중인 서버를 직접 확인하는 요청 모음
├── scripts/                  # 실행 및 자동화 스크립트
├── docs/                     # 기술 문서 및 개발 가이드
│   ├── API.md                # API 계약 문서
│   ├── ARCHITECTURE.md       # 기술 스택, 폴더 구조, 설계 결정
│   ├── BACKLOG.md            # 개발 순서, 단계별 완료 기준과 테스트케이스
│   ├── development.md        # 개발환경 및 개인 커널 안내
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
├── .gitignore                # Git 추적 제외 규칙
├── .python-version           # Python 버전 기준
├── .env.example              # 인증정보 없는 설정 예제
├── requirements.txt          # 실행 의존성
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

## 4. 서버 및 모델/RAG 설정 적용

설정값은 `.env`와 `configs/` 두 곳에 나눠 둡니다. 서버를 켤 때 `src/config.py`가 둘을 한 번 읽어 `Settings` 객체 하나로 만들고, 소스코드는 `Settings`에서 필요한 값만 인자로 받습니다.

### 4.1. `.env`와 `configs/`의 역할

| | `.env`                                     | `configs/*.toml` |
| --- | ------------------------------------------ | --- |
| 담는 값 | 실행하는 PC, 서버마다 다른 값과 비밀 값                   | 팀이 함께 정하는 기능, 실험 값 |
| Git | commit하지 않음. 새 key는 `.env.example`에 예시로 추가 | commit함. 값을 바꾸면 PR로 리뷰 |
| 값이 없을 때 | 코드의 기본값을 사용. `RFP_DATABASE_URL`, `RFP_SESSION_SECRET`은 서버 시작에 필수 | 서버가 시작하지 않음. 코드에 기본값을 두지 않음 |
| 우선 순위 | 프로세스 환경변수 → `.env` → 코드의 기본값               | `.env`의 `RFP_CONFIG_FILE`이 가리키는 파일 하나. |

- `RFP_CONFIG_FILE`은 어느 파일을 읽을지만 정합니다.
- 평가처럼 값을 바꿔 실행할 때는 `configs/baseline.toml`을 복사해 변경하고 싶은 설정을 수정한 후, `.env`의 `RFP_CONFIG_FILE`에 그 파일을 명시합니다.

검색 및 평가 CLI는 `retrieval.top_k`, `retrieval.metadata_similarity_threshold`(0~1), `embedding.model`을 모두 검증합니다. CLI가 임베딩 객체를 생성해 벡터 저장소에 넘기고, 기관명·사업명 비교에 사용할 유사도 기준을 검색 모듈에 전달합니다.

검색·평가 CLI는 `--openai`를 사용할 때만 `OPENAI_API_KEY`가 필요합니다. Compose는 이 값을 `api` 컨테이너에 전달합니다. `load_settings()`가 읽은 `Settings.openai_api_key`를 CLI가 임베딩 생성 함수에 전달하며, 임베딩 모듈은 프로세스 환경변수를 변경하지 않습니다.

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
    Main->>Tool: 5단계: 그래프를 만들 때 settings.retrieval.top_k 전달
    Tool->>Tool: retriever.retrieve(query, doc_ids, top_k=4)
  end
```

- 컨테이너 안에는 `.env`가 없습니다. Docker Compose가 `.env`를 읽어 `compose.yaml`의 `environment`로 넘깁니다. 만약 Docker 없이 실행하면 `config.py`가 저장소의 `.env`를 직접 읽습니다.
- 설정은 서버를 켤 때 한 번만 읽습니다. 실행 중에 설정 파일(`.toml`)을 고치면 서버를 다시 시작해야 합니다. docker compose로 서버를 띄웠을 때는 `docker compose watch`로 인해 `configs/`가 수정되면 자동으로 다시 시작합니다.
- `python -m src check`도 같은 `load_settings()`를 불러, 서버를 켜기 전에 설정 파일까지 검사합니다.

### 4.3. 주의할 점

- **비밀 값은 `configs/`에 넣지 않습니다.** Public Repository라서 commit하면 그대로 공개됩니다. API key, password는 `.env`에 둡니다.
- **소스코드에서 설정을 직접 읽지 않습니다.** `os.environ`, `.env`, `configs/`의 파일을 열거나 `src.config`에서 값을 import하지 않고, `Settings`의 값을 인자로 받습니다. 그래야 테스트에서 값을 바꾸기 쉽고, 설정을 읽는 곳이 `src/config.py` 하나로 유지됩니다.
- **`top_k`처럼 검색 방식을 정하는 값은 LLM이 고르는 도구 인자로 열지 않습니다.** 검색 도구의 인자는 `query`, `doc_ids`뿐입니다.
- **`configs/`에 key를 추가하면 `src/config.py`의 model(`FileConfig` 등)에도 추가합니다.** model에 없는 key나 section은 오타로 보고 서버가 시작하지 않습니다. 모든 key가 필수이므로, 평가용으로 만든 다른 설정 파일에도 같은 key를 넣어야 합니다.
- **`src/retrieval/contract.py`의 `top_k=4` 기본값은 함수를 단독으로 부를 때(테스트 등)만 쓰입니다.** 서버에서는 항상 `Settings`의 값을 넘깁니다.
- **환경변수를 추가하면 `.env.example`과 `compose.yaml`의 `environment`에도 추가합니다.** `compose.yaml`에서 빠지면 Docker에서는 `.env`에 적은 값이 아니라 코드의 기본값이 쓰입니다.
- **`RFP_CONFIG_FILE`은 저장소 기준 상대경로(`configs/...`)로 씁니다.** image에는 `configs/`만 복사되므로 PC의 절대경로는 컨테이너에서 찾을 수 없습니다.
- **평가 결과에는 그때 쓴 설정 파일을 함께 남깁니다.** 서버 시작 log에도 `config_file`과 `top_k`가 남습니다.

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
    DS["<b>document_service.py</b><br/>공고 metadata를 찾고<br/>CSV를 검증해 적재<br/>(PDF 위치는 8단계)"]:::old
  end

  subgraph AG["agents/ · LangGraph"]
    G["<b>graph.py</b><br/>node를 연결하고<br/>다음 node를 결정"]:::new
    N["<b>nodes.py</b><br/>단계별 작업을 실행<br/><b>prompts.py</b><br/>LLM 지시문을 보관"]:::new
    ST["<b>state.py</b><br/>그래프 상태와<br/>chat_service와<br/>주고받는 형식을 정의<br/><b>mock_graph.py</b><br/>5단계 전까지<br/>고정 응답을 줌"]:::old
    T["<b>tools/</b><br/>공고를 조회·검색하고<br/>계산하거나 되물음<br/>(도구 5개)"]:::new
  end

  subgraph DB["db/ · PostgreSQL"]
    D1["<b>crud.py</b><br/>데이터를<br/>조회하고 저장"]:::old
    D2["<b>models.py</b><br/>테이블을 정의<br/><b>database.py</b><br/>DB에 연결<br/><b>migrate.py</b><br/>테이블 구조를<br/>최신으로 맞춤"]:::old
  end

  subgraph LLM["llm/"]
    L1["<b>client.py</b><br/>설정에 따라<br/>OpenAI API 또는<br/>로컬 모델에 연결"]:::new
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
  EP --> DEPS
  EP --> SCH
  EP --> SVC
  DEPS --> SVC
  DEPS --> DB
  CS --> AG
  SVC --> DB
  G --> N
  N --> ST
  N --> T
  N --> LLM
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
    - `api/`에서는 `deps.py`만 DB 세션을 열기 위해 `db/database.py`를 import합니다.
    - `agents/`는 FastAPI를 모르므로 평가 시 스크립트로 바로 실행할 수 있어 테스트에 용이합니다. 
2. PostgreSQL 조회와 저장은 `db/crud.py`에만 둡니다. 
    - service와 도구가 같은 함수를 씁니다. 
    - 체크포인트 테이블만 `AsyncPostgresSaver`가 직접 관리합니다.

**참고사항**

1. `src/__main__.py`는 개발환경 점검용 '명령'이며 서버 코드와는 관계없습니다. `src/main.py`는 FastAPI 앱을 만드는 진입점입니다. 

### 5.2. RAG pipeline

> TODO: 파싱 -> 청킹 -> 임베딩 -> 적재 -> 검색 -> [평가] -> 생성 -> [평가] 
파이프라인이 완성되면 여기에 mermaid Flowchart & Subgraph로 표현합니다. 
> 
> TODO: `pipelines/`는 `parsers/`, `chunking/`, `embeddings/`, `vectorstore/`, `retrieval/` 등 개별 기능을 가져와 사용하되, 개별 기능에서는 `pipelines/`를 역으로 import하지 않는 구조를 사용한다. 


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

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TD
  subgraph GRAPH["graph.py · build_graph(checkpointer)"]
    S([START]) --> A((agent))
    A --> RA{route_after_agent}
    RA -- "ask_user 호출" --> ASK((ask_user))
    ASK -- "사용자 답" --> A
    RA -- "도구 호출 없음" --> ANS((answer))
    RA -- "6회 미만" --> TN((tools))
    RA -- "6회 도달" --> X((abstain))
    TN --> GR((grade))
    GR --> RG{route_after_grade}
    RG -- "관련 있음" --> A
    RG -- "관련 없음,<br/>재작성 2회 미만" --> RW((rewrite))
    RG -- "재작성 2회 도달" --> X
    RW -- "새 질의" --> TN
    ANS --> V((verify))
    V --> RV{route_after_verify}
    RV -- "통과" --> E([END])
    RV -- "첫 실패" --> ANS
    RV -- "두 번째 실패" --> X
    X --> E
  end

  subgraph TOOLS["tools/"]
    T1["<b>notices.py</b><br/>select_rfp_with_metadata<br/>select_metadata_with_doc_ids"]:::new
    T2["<b>retrieve.py</b><br/>retrieve_with_query_and_doc_ids"]:::new
    T3["<b>calculate.py</b><br/>calculate"]:::new
    T4["<b>ask_user.py</b><br/>ask_user"]:::new
  end

  TN -.-> T1 & T2 & T3
  ASK -.-> T4

  classDef new fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
```

## 8. 결정

| 항목 | 결정 |
| --- | --- |
| 배포 | Docker Compose로 `api`, `db`, `chroma` 컨테이너를 따로 실행. DB 데이터는 volume에 보관하고, 데이터 폴더(`RFP_DATA_DIR`, 기본값 `data/`)는 `api`의 `/app/data`에 읽기 전용으로 연결 |
| DB | SQLAlchemy `AsyncSession` |
| DB 드라이버 | psycopg 3 하나로 통일. `AsyncPostgresSaver`에 필요하고 SQLAlchemy도 지원 |
| 벡터 DB | `api`는 시작 시 Chroma HTTP 연결만 확인한다. `rfp_index`가 별도로 색인하고 `chroma-data` 볼륨에 저장한다. 9단계 Agent 통합 시 PostgreSQL에서 고른 `doc_ids`로 검색 범위를 지정 |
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
| PDF 찾기 | `documents.file_name`의 확장자를 `.pdf`로 바꿔 `data/raw/PDF/`에서 찾음. 적재할 때 파일명을 NFC로 맞추고 누락을 검사 |
| `documents` 컬럼 이름 | 데이터 파트의 CSV 열 이름 그대로(`project_name`, `agency`, `budget_krw` 등). metadata 응답의 key도 같은 이름이라 변환하지 않음 |
| `documents`에 넣는 값 | 한 값은 한 컬럼에만 둠. 예산은 `budget_krw` 하나(21억이 넘는 공고가 있어 `BIGINT`), 마감은 `bid_deadline_date`, `bid_deadline_time`, `bid_deadline_raw`. `category`는 값 하나, `domain`, `tech_tags`, `keywords`는 `TEXT[]`. CSV의 `verified`, `budget_check`, `g2b_budget_krw`, `other_notices`는 저장하지 않음 |
| 공고 적재 | `python -m src load-documents --file <CSV>`. 같은 `doc_id`는 값을 바꾸고(upsert), 틀린 값이 하나라도 있으면 아무것도 저장하지 않음. 한 문장으로 실행해 `duplicate_of`가 같은 파일의 다른 공고를 가리킬 수 있음 |
| 중복 공고 | 내용이 같은 공고(`R075` = `R006` 등)도 모두 저장하고 `duplicate_of`에 원래 공고를 적음. `doc_id`로 조회하면 자기 값을 반환 |
| summary | 테이블을 두지 않음. `GET /documents/{doc_id}/summary`는 mock이고 만드는 방식은 BACKLOG 11단계에서 정함. 에이전트의 summary 도구는 만들지 않고 mock도 두지 않음. metadata에 없는 정보는 모두 `retrieve_with_query_and_doc_ids`로 찾음. 필요해지기 전에 만들지 않고(YAGNI) 그래프 로직을 단순하게 두기 위함이며, 일정이 남으면 11단계에서 추가 |
| 미정 | 임베딩 모델, 로컬 LLM과 서빙 도구 |

## 9. 논의 필요 사항