# RFP Insight Architecture

2026-12-16 · FastAPI와 LangGraph를 구현하기 위한 `src/` 구조입니다. API 형식은 [API.md](API.md)를 따릅니다.

## 1. 기술 스택

| 구분 | 역할 | 스택 |
| --- | --- | --- |
| **BE** | 언어 | Python 3.12 |
| | API | FastAPI, Pydantic 2 |
| | 에이전트 | LangGraph 1.x, LangChain 1.x |
| | DB | PostgreSQL 17, SQLAlchemy 2.x, psycopg 3, AsyncPostgresSaver |
| | 배포 | Docker Compose, GCP VM (g2-standard-4), x86_64 |
| **AI** | LLM | OpenAI API. 로컬 모델은 미정 |
| | LLM 호출 규격 | `ChatOpenAI` |
| | 로컬 서빙 프레임워크 | 미정 (유력 후보: vLLM) |
| | 임베딩 모델 | 미정 |
| | 벡터 DB | 미정 (유력 후보: pgvector) |
| | 실행 기록 관리 | Langfuse Cloud |

## 2. 폴더와 의존 방향

그림에서 **파란색은 새로 만들 파일**, **회색은 이미 있는 폴더와 데이터·검색 파트가 맡은 부분**입니다.

- 실선 화살표: import 방향.
- 점선 화살표: `main.py`가 서버를 켤 때 한 번 객체를 만들어 연결하는 관계. 
- `공통`은 모든 폴더가 import하므로 화살표를 생략했습니다. 
- 새로 만드는 폴더는 `api/`, `schemas/`, `services/`, `db/` 4개입니다.

> 새로 만들 파일 및 폴더는 실제 구현이 진행되면 회색으로 칠합니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TB
  MAIN["<b>main.py</b><br/>DB, 그래프,<br/>chat_service를<br/>준비하고 앱을 생성"]:::new

  subgraph COMMON["공통 · 모든 폴더가 사용"]
    CFG["<b>config.py</b><br/>환경변수와 .env에서<br/>설정값을 읽음"]:::old
    EXC["<b>exceptions.py</b><br/>error를<br/>공통 형식으로<br/>바꿔서 응답"]:::new
  end

  subgraph API["api/ · HTTP"]
    ROUTER["<b>router.py</b><br/>endpoint를<br/>/api로 묶고<br/>서버 상태를 응답"]:::new
    subgraph EP["endpoints/"]
      E1["<b>auth.py</b><br/>로그인, 로그아웃을<br/>처리하고<br/>내 정보를 응답"]:::new
      E2["<b>chat.py</b><br/>대화를 생성·조회하고<br/>질문을 받아<br/>답변을 SSE로 전송"]:::new
      E3["<b>documents.py</b><br/>공고의 PDF,<br/>metadata,<br/>summary를 응답"]:::new
    end
    DEPS["<b>deps.py</b><br/>로그인을 확인하고<br/>DB 세션을 열며<br/>service 객체를 endpoint에 주입"]:::new
  end

  subgraph SCH["schemas/ · 요청 및 응답 스키마"]
    S1["<b>auth.py<br/>chat.py<br/>documents.py</b><br/>요청을 검증하고<br/>응답 형식을 정의"]:::new
  end

  subgraph SVC["services/"]
    AS["<b>auth_service.py</b><br/>비밀번호를 확인하고<br/>로그인한 사용자를<br/>찾음"]:::new
    CS["<b>chat_service.py</b><br/>대화를 생성·조회하고<br/>그래프를 실행해<br/>질문과 답변을 저장"]:::new
    DS["<b>document_service.py</b><br/>공고의 PDF 위치,<br/>metadata,<br/>summary를 찾음"]:::new
  end

  subgraph AG["agents/ · LangGraph"]
    G["<b>graph.py</b><br/>node를 연결하고<br/>다음 node를 결정"]:::new
    N["<b>nodes.py</b><br/>단계별 작업을 실행<br/><b>state.py</b><br/>그래프 상태를 정의<br/><b>prompts.py</b><br/>LLM 지시문을 보관"]:::new
    T["<b>tools/</b><br/>공고를 조회·검색하고<br/>계산하거나 되물음<br/>(도구 6개)"]:::new
  end

  subgraph DB["db/ · PostgreSQL"]
    D1["<b>crud.py</b><br/>데이터를<br/>조회하고 저장"]:::new
    D2["<b>models.py</b><br/>테이블을 정의<br/><b>database.py</b><br/>DB에 연결"]:::new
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

## 3. 사용자 질문이 처리되는 흐름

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
    PG[("PostgreSQL<br/>대화, 공고, 요약,<br/>그래프 상태")]:::old
    VDB[("벡터 DB<br/>미정")]:::old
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

## 4. 에이전트 그래프와 파일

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
    T1["<b>notices.py</b><br/>select_rfp_with_metadata<br/>select_metadata_with_doc_ids<br/>select_summary_with_doc_ids"]:::new
    T2["<b>retrieve.py</b><br/>retrieve_with_query_and_doc_ids"]:::new
    T3["<b>calculate.py</b><br/>calculate"]:::new
    T4["<b>ask_user.py</b><br/>ask_user"]:::new
  end

  TN -.-> T1 & T2 & T3
  ASK -.-> T4

  classDef new fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
```

## 5. 결정

| 항목 | 결정 |
| --- | --- |
| 배포 | Docker Compose로 `api`와 `db` 컨테이너를 따로 실행. DB 데이터는 volume에 보관하고, `data/raw/PDF/`는 `api`에 읽기 전용으로 연결 |
| DB | SQLAlchemy `AsyncSession`. 이미지는 `pgvector/pgvector`를 써서 벡터 DB를 pgvector로 정해도 그대로 사용 가능 |
| DB 드라이버 | psycopg 3 하나로 통일. `AsyncPostgresSaver`에 필요하고 SQLAlchemy도 지원 |
| 체크포인터 | `AsyncPostgresSaver`. 앱 테이블과 같은 데이터베이스에 저장하고, 서버를 켤 때 `setup()`으로 테이블을 준비 |
| 사용자의 대화 이력 | PostgreSQL에 저장. 서버를 재시작해도 유지 |
| service 객체 | `auth_service`, `document_service`는 `deps.py`가 요청마다 DB 세션을 넣어 생성. `chat_service`는 `main.py`가 서버를 켤 때 한 번 생성하고, DB 세션은 필요할 때 직접 엶 |
| 답변 중인 대화 | 대화 번호만 `chat_service`의 메모리에 기록. 따라서 **uvicorn worker는 1개로 고정** |
| `doc_id` | 형식: `R{숫자}`. 예시: `R023`. |
| PDF 찾기 | `documents.file_name`의 확장자를 `.pdf`로 바꿔 `data/raw/PDF/`에서 찾음. 적재할 때 파일명을 NFC로 맞추고 누락을 검사 |
| `documents` 컬럼 이름 | API 이름(`title`, `organization` 등). 적재할 때 한 번만 변환 |
| 미정 | 벡터 DB, 임베딩 모델, 로컬 LLM과 서빙 도구 |

## 6. 논의 필요 사항

1. `pipelines/` 폴더의 존재 의의와 역할. 홍식님께서 처음에 레포 구조 만드실 때 어떤 목적으로 이 폴더를 만드셨는 지에 대해서 의견 공유가 필요. 이 폴더의 역할에 따라 다른 폴더가 `pipelines/`를 import해도 되는 지, 그 의존 구조를 정할 수 있다. 