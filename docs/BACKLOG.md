# RFP Insight Backlog

FastAPI와 LangGraph 개발 순서입니다. 응답 형식은 [API.md](API.md), 구조는 [ARCHITECTURE.md](ARCHITECTURE.md)를 따릅니다.

## 1. 단계 표와 바로가기

화살표 글자가 순서의 근거입니다. 파란색은 핵심 기능(6번 endpoint), 회색은 다른 파트의 결과물입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TB
  S0["<b>0. 검색 계약</b>"]
  S1["<b>1. 실행 기반</b><br/>1번<br/>2 ~ 11번 mock"]
  S2["<b>2. 인증</b><br/><b>conversation 생성</b><br/>2, 3, 4, 5번"]
  S3["<b>3. message 전송</b><br/>6번 · 가짜 그래프"]:::core
  S4["<b>4. 공고 데이터</b><br/>10, 11번"]
  S5["<b>5. 에이전트</b><br/><b>기본 답변</b><br/>6번"]:::core
  S6["<b>6. 출처 검증</b><br/><b>abstain</b><br/>6번"]:::core
  S7["<b>7. 되묻기</b><br/>6번"]:::core
  S8["<b>8. PDF 조회</b><br/>7번"]
  S9["<b>9. 실제 검색으로</b><br/><b>교체, 평가</b>"]
  S10["<b>10. 지난 대화 조회</b><br/>9, 8번"]
  DATA[("데이터 파트<br/>metadata<br/>summary")]:::ext
  RAG[("검색 파트<br/>벡터 검색")]:::ext

  S1 -- "DB 연결" --> S2
  S1 -- "DB 연결" --> S4
  S2 -- "cookie, conversation_id" --> S3
  DATA -. "안정된 뒤 테이블 확정" .-> S4
  S3 -- "그래프만 교체" --> S5
  S0 -- "검색 함수 형식" --> S5
  S4 -- "도구가 쓰는 조회 함수" --> S5
  S3 -- "저장된 message" --> S10
  S5 -- "검증할 답변" --> S6
  S5 -- "citation" --> S8
  S6 -- "평가 문항은<br/>abstain이 우선" --> S7
  S6 -- "평가할 에이전트" --> S9
  RAG -. "계약대로 구현" .-> S9

  classDef core fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  classDef ext fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

| 단계 | Endpoint | Milestone | 상태 | 끝나면 가능한 것 |
| --- | --- | --- | --- | --- |
| [0. 검색 계약](#0-검색-계약) | | | 구현 완료, 팀 확인 중 | 검색 구현과 에이전트를 따로 개발 |
| [1. 실행 기반](#1-실행-기반) | 1, 나머지는 mock | M2 | 완료 | Docker로 로컬 실행, **Frontend 연동 시작** |
| [2. 인증, conversation 생성](#2-인증-conversation-생성) | 2, 3, 4, 5 | M2 | 예정 | login |
| [3. message 전송](#3-message-전송) | 6 | M2 | 예정 | 질문 저장, 재시도, 되묻기에 이어서 답하기 |
| [4. 공고 데이터](#4-공고-데이터) | 10, 11 | M2 | 예정 | 공고 정보 조회 |
| [5. 에이전트 기본 답변](#5-에이전트-기본-답변) | 6 | M2 | 예정 | **핵심 기능 시연** |
| [6. 출처 검증, abstain](#6-출처-검증-abstain) | 6 | M2 | 예정 | 근거 없는 답변 차단 |
| [7. 되묻기](#7-되묻기) | 6 | M2 | 예정 | 모호한 질문 처리 |
| [8. PDF 조회](#8-pdf-조회) | 7 | M2 | 예정 | citation에서 원문 확인 |
| [9. 실제 검색으로 교체, 평가](#9-실제-검색으로-교체-평가) | | | 예정 | 50문항 평가 |
| [10. 지난 대화 조회](#10-지난-대화-조회) | 9, 8 | M3 | 예정 | 새로고침 후 대화 복원 |

## 2. 단계별 상세

`T3-1` 같은 번호는 테스트케이스이며, pytest 함수 이름에도 같은 번호를 씁니다(`test_t3_1_...`). `Case`는 [API.md 6번](API.md#6-post-conversationsconversation_idmessages)의 응답 번호입니다.

2단계부터는 맡은 endpoint의 mock을 실제 구현으로 바꾸고, `src/api/mock_responses.py`와 `tests/test_mock_endpoints.py`에서 해당 부분을 지웁니다.

### 0. 검색 계약

**목표**: 검색 함수의 입력과 출력을 고정해, 검색이 완성되기 전에도 에이전트를 개발합니다.

**완료 기준**
- [x] `src/retrieval/contract.py`에 입출력 형식을 정의한다.
- [x] 샘플 검색이 T0-1 ~ T0-5를 통과한다.
- [ ] 검색, 데이터 담당자가 계약에 동의한다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  TOOL["에이전트 도구"] -- "query, doc_ids, top_k" --> C{{"<b>Retriever</b><br/>contract.py"}}
  C -- "지금" --> SAMPLE["<b>SampleRetriever</b><br/>가상 공고 3건<br/>단어 일치"]:::now
  C -. "9단계" .-> REAL["<b>실제 검색</b><br/>벡터 검색"]:::ext

  SAMPLE --> T1["<b>T0-1</b> 관련 단어<br/>→ score 내림차순"]
  SAMPLE --> T2["<b>T0-2</b> doc_ids 지정<br/>→ 그 공고만"]
  SAMPLE --> T3["<b>T0-3</b> 일치 없음<br/>또는 빈 doc_ids<br/>→ 빈 리스트"]
  SAMPLE --> T4["<b>T0-4</b> top_k = 1<br/>→ 1개"]
  SAMPLE --> T5["<b>T0-5</b> 잘못된 page<br/>→ 검증 오류"]

  classDef now fill:#DCFCE7,stroke:#16A34A,color:#14532D
  classDef ext fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

### 1. 실행 기반

**목표**: `docker compose up` 하나로 FastAPI와 PostgreSQL을 실행하고, 모든 endpoint가 예시 응답을 반환합니다.

**완료 기준**
- [x] `GET /api/health`가 200을 반환한다.
- [x] 모든 error가 `{code, message}` 형식이다.
- [x] 빈 데이터베이스에 연결된다. 테이블은 만들지 않는다.
- [x] 2 ~ 11번이 API.md의 예시를 하나씩 고정으로 반환한다.

**서버 시작**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Compose as Docker Compose
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  Compose->>PostgreSQL: 시작, healthcheck 통과까지 대기
  Compose->>API: 시작
  alt T1-5: DB 설정 없음
    API--xCompose: 시작 실패, 설정 안내
  else T1-6: DB 설정 있음
    API->>PostgreSQL: SELECT 1
    PostgreSQL-->>API: 1
    API-->>Compose: 시작 완료
  end
  Note over PostgreSQL: T1-7: 테이블 0개
```

**요청 처리**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Web
  participant API as FastAPI
  alt T1-1: GET /api/health
    Web->>API: GET /api/health
    API-->>Web: 200 status: ok
  else T1-2: 없는 경로, 허용하지 않은 method
    Web->>API: GET /api/none
    API-->>Web: 404 NOT_FOUND
  else T1-3: 잘못된 입력값
    Web->>API: 형식에 맞지 않는 요청
    API-->>Web: 422 INVALID_INPUT
  else T1-4: 처리되지 않은 exception
    Web->>API: 요청
    API-->>Web: 500 INTERNAL_ERROR (내부 내용 숨김)
  end
```

**mock 응답**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  WEB["<b>Web</b><br/>어떤 값을 보내도<br/>같은 응답"] --> AUTH["<b>auth.py</b>"]:::mock & CHAT["<b>chat.py</b>"]:::mock & DOC["<b>documents.py</b>"]:::mock

  AUTH --> A1["<b>T1-11</b> 2, 3번<br/>cookie 발급, 삭제"]
  AUTH --> A2["<b>T1-8</b> 2, 4번<br/>Case 1"]
  CHAT --> C1["<b>T1-8</b> 5, 8, 9번<br/>Case 1, 1, 2"]
  CHAT --> C2["<b>T1-9</b> 6번<br/>accepted<br/>→ status 7개<br/>→ result"]
  DOC --> D1["<b>T1-10</b> 7번<br/>가상 PDF 40쪽"]
  DOC --> D2["<b>T1-8</b> 10, 11번<br/>Case 1"]

  classDef mock fill:#FEF3C7,stroke:#D97706,color:#78350F
```

- 이 diagram의 Case는 각 endpoint의 응답 번호입니다. 테스트는 API.md의 예시를 읽어 비교하므로, API.md를 고치면 mock도 함께 고칩니다.
- cookie를 검사하지 않으므로 `GET /auth/me`는 logout 뒤에도 200입니다.
- 401, 404, 409와 clarification, abstain은 나오지 않습니다. 요청 형식이 틀리면 422입니다.

### 2. 인증, conversation 생성

**목표**: login한 consultant가 자기 conversation을 만듭니다.

**완료 기준**
- [ ] 계정 등록 script로 만든 계정으로 login한다.
- [ ] `deps.py`의 cookie 검증을 이후 모든 endpoint가 함께 쓴다.
- [ ] 2~5번 응답이 API.md와 같다.

**login**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  Web->>API: POST /auth/login
  alt T2-1: email, password 일치
    API->>PostgreSQL: consultant 조회
    API-->>Web: 200 + Set-Cookie: session
  else T2-2: 없는 email 또는 틀린 password
    API->>PostgreSQL: consultant 조회
    API-->>Web: 401 INVALID_CREDENTIALS (둘 다 같은 응답)
  else T2-3: 빈 값
    API-->>Web: 422 INVALID_INPUT
  end
```

**cookie가 필요한 요청**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  alt T2-4: 유효한 cookie
    Web->>API: GET /auth/me
    API-->>Web: 200 consultant
  else T2-5: cookie 없음, 위조, 7일 지남
    Web->>API: GET /auth/me
    API-->>Web: 401 NOT_AUTHENTICATED
  else T2-6: conversation 생성
    Web->>API: POST /conversations
    API->>PostgreSQL: conversation 저장
    API-->>Web: 201 conversation_id
  else T2-7: logout
    Web->>API: POST /auth/logout
    API-->>Web: 204 + cookie 삭제
  end
```

### 3. message 전송

**목표**: LLM 없이 6번의 SSE, 저장, 중복 질문 차단, 재시도, resume을 완성합니다.

**완료 기준**
- [ ] `accepted`, `status`, `result`, `error` event가 API.md 형식대로 나간다.
- [ ] 가짜 그래프도 LangGraph로 만들어, 5단계에서 그래프만 바꾼다.
- [ ] `api` 컨테이너를 재시작해도 clarification에 이어서 답할 수 있다.

> 시작 전 확인: 상세 설계를 먼저 검토받습니다. `messages`와 checkpointer 테이블을 이 단계에서 만듭니다.

**conversation 하나의 상태**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
stateDiagram-v2
  idle: 질문 대기
  running: 답변 중
  asking: 되묻기 대기
  failed: 답변 없는 질문

  [*] --> idle: conversation 생성
  idle --> running: 질문
  running --> running: T3-4 새 질문은 409
  running --> idle: T3-1 answer, T3-2 abstain
  running --> asking: T3-3 clarification
  asking --> running: T3-5 어떤 content든 resume
  running --> failed: T3-6 exception, 서버 종료
  failed --> running: T3-7 같은 content는 message_id 재사용
```

**요청 하나의 흐름**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Web
  participant API as FastAPI
  participant Agent as 가짜 그래프
  participant PostgreSQL@{ "type": "database" }
  Web->>API: POST /conversations/c_7/messages
  alt T3-8: stream 시작 전 실패
    API-->>Web: 401, 404, 409, 422 JSON
  else stream 시작
    API->>PostgreSQL: user message 저장
    API-->>Web: event: accepted
    API->>Agent: 별도 task로 실행
    Agent-->>API: 진행 단계
    API-->>Web: event: status
    alt T3-1 ~ T3-3: 정상 종료
      API->>PostgreSQL: assistant message 저장
      API-->>Web: event: result
    else T3-6: exception
      API-->>Web: event: error (AGENT_FAILED)
    else T3-9: connection 끊김
      Web--xAPI: disconnect
      Agent-->>API: 끝까지 실행
      API->>PostgreSQL: assistant message 저장
    end
  end
```

### 4. 공고 데이터

**목표**: 공고 metadata와 summary를 적재하고, endpoint와 에이전트 도구가 같은 함수로 조회합니다.

**완료 기준**
- [ ] 데이터 파트 결과물로 `documents`, `summaries` 테이블을 확정한다.
- [ ] 적재 script를 다시 실행해도 중복되지 않는다.
- [ ] 10, 11번 응답이 API.md와 같다.

> 시작 전 확인
> - 데이터 파트 결과물이 안정됐는지 확인합니다. 늦어지면 5단계를 `retrieve`, `calculate` 도구부터 시작합니다.
> - summary를 생성할 담당자를 정합니다. 현재 schema만 있고 생성 코드는 없습니다.
> - 시각 없이 날짜만 있는 마감일을 `deadline_at`에 어떻게 담을지 Frontend와 정합니다.
> - 합쳐진 공고 번호(`R075` → `R006`, `R098` → `R017`)로 조회할 때의 응답을 정합니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Script as 적재 script
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  Script->>PostgreSQL: T4-1: 두 번 적재해도 건수 같음
  alt T4-2: 공고 있음
    Web->>API: GET /documents/R023/metadata
    API-->>Web: 200 metadata
  else T4-3: 일부 값 없음
    Web->>API: GET /documents/R047/metadata
    API-->>Web: 200 (없는 값은 null)
  else T4-4: summary 있음
    Web->>API: GET /documents/R023/summary
    API-->>Web: 200 items
  else T4-5: summary만 없음
    Web->>API: GET /documents/R047/summary
    API-->>Web: 404 SUMMARY_NOT_FOUND
  else T4-6: 공고 없음
    Web->>API: GET /documents/R999/summary
    API-->>Web: 404 NOT_FOUND
  end
```

### 5. 에이전트 기본 답변

**목표**: 실제 LLM이 도구를 골라 citation이 있는 답변을 만듭니다.

**완료 기준**
- [ ] 가짜 그래프를 실제 그래프로 바꾸고 3단계 테스트가 그대로 통과한다.
- [ ] 샘플 공고로 Case 2 ~ 8을 재현한다.
- [ ] 자동 테스트는 정해진 응답을 내는 가짜 LLM으로 실행한다.

> 시작 전 확인: 상세 설계를 먼저 검토받습니다. 이 단계부터 `OPENAI_API_KEY`가 필요합니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  Q1["<b>T5-1</b><br/>보안 요구사항<br/>정리해줘"] --> R["retrieve"]
  Q2["<b>T5-2</b><br/>예산 얼마야?"] --> SUM["select_summary"]
  Q3["<b>T5-3</b><br/>두 사업 예산<br/>비교해줘"] --> SUM
  Q4["<b>T5-4</b><br/>1월 10일까지<br/>마감하는 공고"] --> RFP["select_rfp"]
  Q5["<b>T5-5</b><br/>예산 100억<br/>넘는 공고"] --> RFP
  Q6["<b>T5-6</b><br/>마감까지<br/>며칠 남았어?"] --> SUM2["select_summary"] --> CALC["calculate"]
  Q7["<b>T5-7</b><br/>공고번호<br/>알려줘"] --> META["select_metadata"]
  Q8["<b>T5-8</b><br/>안녕"] --> NONE["도구 없음"]

  R --> A1["Case 2<br/>page, quote"]
  SUM --> A2["Case 3, 4<br/>page"]
  RFP --> A3["Case 5, 6<br/>목록 또는 없음"]
  CALC --> A4["Case 7<br/>page, 계산 결과"]
  META --> A5["answer<br/>page는 null"]
  NONE --> A6["Case 8<br/>citation 없음"]

  classDef tool fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  class R,SUM,SUM2,RFP,META,CALC tool
```

**T5-9 맥락 유지**: 같은 conversation에서 "스마트 가로등 사업 예산 얼마야?" 다음에 "그 사업 보안 요구사항은?"을 물으면 `R023`에서 찾습니다.

### 6. 출처 검증, abstain

**목표**: 근거가 부족하거나 출처가 틀린 답변을 내보내지 않습니다.

**완료 기준**
- [ ] 세 가지 abstain이 Case 11 ~ 13의 문구로 나간다.
- [ ] 반복 횟수가 한도를 넘지 않는다.

> 순서의 근거: 평가 50문항 중 "없다고 답변"은 8문항, 되묻기를 기대하는 문항은 0개입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  TN((tools)) --> GR{"grade<br/>관련 있음?"}
  GR -- "예" --> AG((agent))
  GR -- "<b>T6-1</b> 아니요" --> RW((rewrite))
  RW -- "새 질의로 재검색" --> TN
  GR -- "<b>T6-2</b> 재작성 2회 도달" --> X11["abstain · Case 11<br/>관련 내용 없음"]:::stop
  AG -- "도구 호출" --> TN
  AG -- "<b>T6-3</b> 도구 호출 6회 도달" --> X12["abstain · Case 12<br/>정보 부족"]:::stop
  AG -- "답변 준비" --> ANS((answer))
  ANS --> V{"verify<br/>출처 맞음?"}
  V -- "예" --> OK["답변"]:::ok
  V -- "<b>T6-4</b> 첫 실패" --> ANS
  V -- "<b>T6-5</b> 두 번째 실패" --> X13["abstain · Case 13<br/>출처 확인 불가"]:::stop

  classDef stop fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
  classDef ok fill:#DCFCE7,stroke:#16A34A,color:#14532D
```

### 7. 되묻기

**목표**: 어느 공고인지 알 수 없으면 추측하지 않고 묻습니다.

**완료 기준**
- [ ] Case 9, 10이 나가고, 답을 받으면 원래 질문에 답한다.
- [ ] 후보가 하나면 되묻지 않는다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  Q["가로등 사업<br/>마감 언제야?"] --> N{"후보 공고 수"}
  N -- "<b>T7-1</b> 1건" --> OK["바로 답변"]:::ok
  N -- "<b>T7-2</b> 2 ~ 5건" --> C9["Case 9<br/>options 표시"]:::ask
  N -- "<b>T7-3</b> 6건 이상,<br/>대상을 알 수 없음" --> C10["Case 10<br/>기관명이나<br/>사업명 질문"]:::ask
  C9 & C10 --> IN{"사용자 답"}
  IN -- "<b>T7-4</b> option 선택" --> OK2["원래 질문에 답변"]:::ok
  IN -- "<b>T7-5</b> 직접 입력" --> OK2
  IN -- "<b>T7-6</b> 다른 질문" --> AG["agent가 판단<br/>답변 또는 다시 질문"]

  classDef ok fill:#DCFCE7,stroke:#16A34A,color:#14532D
  classDef ask fill:#FEF3C7,stroke:#D97706,color:#78350F
```

### 8. PDF 조회

**목표**: citation을 클릭하면 공고 원문 PDF를 표시합니다.

**완료 기준**
- [ ] 브라우저에서 `#page=12`로 해당 page가 열린다.
- [ ] `data/raw/PDF/`를 `api` 컨테이너에 읽기 전용으로 연결한다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  participant Disk@{ "type": "database" }
  Web->>API: GET /documents/R023/raw
  API->>PostgreSQL: file_name 조회
  alt T8-1: PDF 있음 (한글 파일명 포함)
    API->>Disk: PDF 읽기
    API-->>Web: 200 application/pdf, inline
  else T8-2: 공고 없음
    API-->>Web: 404 NOT_FOUND
  else T8-3: 공고는 있지만 PDF 없음
    API->>Disk: PDF 읽기 실패
    API-->>Web: 404 NOT_FOUND
  end
```

### 9. 실제 검색으로 교체, 평가

**목표**: 샘플을 실제 데이터와 검색으로 바꾸고 품질을 측정합니다.

**완료 기준**
- [ ] 에이전트 코드를 고치지 않고 검색 구현만 바꾼다.
- [ ] 50문항 결과를 유형별로 기록한다.
- [ ] 결과를 보고 grade, rewrite 기준을 조정한다.

> 5단계가 끝나고 검색 파트 코드가 병합되면 앞당길 수 있습니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  REAL["실제 검색"] --> T1{"<b>T9-1</b><br/>T0-1 ~ T0-5 통과?"}
  T1 -- "아니요" --> FIX["계약에 맞게 수정"] --> REAL
  T1 -- "예" --> SWAP["SampleRetriever<br/>교체"]
  SWAP --> EV["<b>T9-2</b> 50문항 실행"]
  EV --> E1["단순 사실 10"] & E2["문서 1개 10"] & E3["여러 문서 10"] & E4["문서에 없음 10"] & E5["맥락 유지 10"]
  E1 & E2 & E3 & E4 & E5 --> REC["유형별 점수 기록"]
```

- 평가 자료의 `doc_id`는 `공고 번호-차수` 형식이므로 공고번호로 `R023` 형식과 연결합니다.
- 맥락 유지 문항은 `history`를 먼저 넣고 질문합니다.

### 10. 지난 대화 조회

**목표**: 새로고침하거나 다시 접속해도 대화를 이어 갑니다.

**완료 기준**
- [ ] 9번을 먼저 만든다. 답변 중 새로고침과 재시도 button이 `is_answering`을 쓴다.
- [ ] 8번은 message가 있는 conversation만 최근 활동순으로 최대 50개 반환한다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Web
  participant API as FastAPI
  alt T10-1: 최신 page
    Web->>API: GET /conversations/c_7/messages?limit=2
    API-->>Web: 200 m_103, m_104, has_more: true
  else T10-2: 이전 page
    Web->>API: GET /conversations/c_7/messages?before=m_103
    API-->>Web: 200 m_101, m_102, has_more: false
  else T10-3: 답변 중
    Web->>API: GET /conversations/c_7/messages
    API-->>Web: 200 is_answering: true
  else T10-4: 답변 없이 끝난 질문
    Web->>API: GET /conversations/c_7/messages
    API-->>Web: 200 마지막이 user message, is_answering: false
  else T10-5: 다른 consultant의 conversation
    Web->>API: GET /conversations/c_9/messages
    API-->>Web: 404 NOT_FOUND
  else T10-6: 잘못된 before, limit
    Web->>API: GET /conversations/c_7/messages?limit=0
    API-->>Web: 422 INVALID_INPUT
  else T10-7: 목록
    Web->>API: GET /conversations
    API-->>Web: 200 최대 50개, 빈 conversation 제외
  end
```
