# RFP Insight Backlog

FastAPI와 LangGraph 개발 순서입니다. 응답 형식은 [API.md](API.md), 구조는 [ARCHITECTURE.md](ARCHITECTURE.md)를 따릅니다.

## 1. 단계 표와 바로가기

화살표 글자가 순서의 근거입니다. 파란색은 핵심 기능(`POST /conversations/{conversation_id}/messages`), 회색은 다른 파트의 결과물입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TB
  S0["<b>0. 검색 계약 협의</b>"]
  S1["<b>1. container 생성 </b><br/><b>api mock</b>"]
  S2["<b>2. 사용자 인증</b><br/><b>conversation 생성</b>"]
  S3["<b>3. message 전송, 조회</b><br/><b>mock 그래프로 고정된 메시지만 전송</b>"]:::core
  S4["<b>4. 공고 테이블 직접 조회 기능</b><br/>"]
  S5["<b>5. 에이전트</b><br/><b>기본 답변만 가능</b>"]:::core
  S6["<b>6. 에이전트</b><br/><b>출처 검증 기능</b><br/><b>abstain 기능</b>"]:::core
  S7["<b>7. 에이전트</b><br/><b>되묻기 기능</b><br/>"]:::core
  S8["<b>8. PDF 문서 조회</b>"]
  S9["<b>9. 실제 벡터 검색</b><br/><b>50문항 평가</b>"]
  S10["<b>10. 대화 목록 조회</b><br/>"]
  DATA[("데이터 파트<br/>metadata<br/>summary")]:::ext
  RAG[("검색 파트<br/>벡터 검색")]:::ext

  S1 -- "DB 연결" --> S2
  S1 -- "DB 연결" --> S4
  S2 -- "cookie, conversation_id 생성" --> S3
  DATA -. "안정된 뒤 테이블 스키마 확정" .-> S4
  S3 -- "그래프 로직 구체화" --> S5
  S0 -- "검색 함수 형식 확정" --> S5
  S4 -- "도구가 쓰는 조회 함수가 준비됨" --> S5
  S3 -- "저장된 message" --> S10
  S5 -- "검증할 답변이 생김" --> S6
  S5 -- "AI 메시지에 출처 목록 실제로 연결" --> S8
  S6 --> S7
  S6 -- "평가할 에이전트가 준비됨" --> S9
  RAG -. "검색 함수가 계약대로 구현됨" .-> S9

  classDef core fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  classDef ext fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

| 단계 | Endpoint | Milestone | 상태 | 끝나면 가능한 것 |
| --- | --- | --- | --- | --- |
| [0. 검색 계약](#0-검색-계약) | | | 구현 완료, 팀 확인 중 | 검색 구현과 에이전트를 따로 개발 |
| [1. 실행 기반](#1-실행-기반) | `GET /health`<br/>나머지는 mock | M2 | 완료 | Docker로 로컬 실행, **Frontend 연동 시작** |
| [2. 인증, conversation 생성](#2-인증-conversation-생성) | `POST /auth/login`<br/>`POST /auth/logout`<br/>`GET /auth/me`<br/>`POST /conversations` | M2 | 완료 | login |
| [3. message 전송, 조회](#3-message-전송-조회) | `POST /conversations/{conversation_id}/messages`<br/>`GET /conversations/{conversation_id}/messages` | M2 | 구현 완료, 리뷰 중 | 질문 저장, 재시도, 되묻기에 이어서 답하기, 새로고침 후 대화 복원 |
| [4. 공고 데이터](#4-공고-데이터) | `GET /documents/{doc_id}/metadata`<br/>`GET /documents/{doc_id}/summary` | M2 | 예정 | 공고 정보 조회 |
| [5. 에이전트 기본 답변](#5-에이전트-기본-답변) | `POST /conversations/{conversation_id}/messages` | M2 | 예정 | **핵심 기능 시연** |
| [6. 출처 검증, abstain](#6-출처-검증-abstain) | `POST /conversations/{conversation_id}/messages` | M2 | 예정 | 근거 없는 답변 차단 |
| [7. 되묻기](#7-되묻기) | `POST /conversations/{conversation_id}/messages` | M2 | 예정 | 모호한 질문 처리 |
| [8. PDF 조회](#8-pdf-조회) | `GET /documents/{doc_id}/raw` | M2 | 예정 | citation에서 원문 확인 |
| [9. 실제 검색으로 교체, 평가](#9-실제-검색으로-교체-평가) | | | 예정 | 50문항 평가 |
| [10. 대화 목록 조회](#10-대화-목록-조회) | `GET /conversations` | M3 | 예정 | 사이드바에서 지난 대화 열기 |

## 2. 단계별 상세

`TC-MSG-01` 같은 번호는 diagram과 표가 함께 쓰는 테스트케이스입니다. 실행 중인 `api`, `db` 컨테이너에 실제 HTTP 요청을 보내 확인하는 **E2E 단위만** 적고, 함수 하나를 확인하는 unit test는 `tests/`에만 둡니다.

- 결과: `Pass`, `Fail`, 아직 실행하지 않았으면 `-`
- 경로: API.md처럼 앞의 `/api`를 생략
- **질문**: `POST /conversations/{conversation_id}/messages`로 `content`를 보내는 것

`Case`는 API.md [`POST /conversations/{conversation_id}/messages`](API.md#6-post-conversationsconversation_idmessages)의 응답 번호입니다.

2단계부터는 맡은 endpoint의 mock을 실제 구현으로 바꾸고, `src/api/mock_responses.py`와 `tests/test_mock_endpoints.py`에서 해당 부분을 지웁니다.

### 0. 검색 계약

**목표**: 검색 함수의 입력과 출력을 고정해, 검색이 완성되기 전에도 에이전트를 개발합니다.

**완료 기준**
- [x] `src/retrieval/contract.py`에 입출력 형식을 정의한다.
- [x] 샘플 검색이 `tests/test_retrieval_contract.py`를 통과한다.
- [ ] 검색, 데이터 담당자가 계약에 동의한다.

> `doc_ids` 방식과 벡터 DB(Chroma 컨테이너)는 합의했습니다. 관련 없는 결과를 검색에서 거를지 `grade`에서만 거를지는 2026-12-19 회의에서 정합니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  TOOL["에이전트 도구"] -- "query, doc_ids, top_k" --> C{{"<b>Retriever</b><br/>contract.py"}}
  C -- "지금" --> SAMPLE["<b>SampleRetriever</b><br/>가상 공고 3건에서<br/>질문의 단어가 있는<br/>chunk를 찾음"]:::now
  C -. "9단계" .-> REAL["<b>실제 검색</b><br/>벡터 검색"]:::ext

  classDef now fill:#DCFCE7,stroke:#16A34A,color:#14532D
  classDef ext fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```

**테스트케이스**: endpoint가 없는 단계라 E2E 테스트케이스가 없습니다.

### 1. 실행 기반

**목표**: `docker compose up` 하나로 FastAPI와 PostgreSQL을 실행하고, 모든 endpoint가 예시 응답을 반환합니다.

**완료 기준**
- [x] `GET /api/health`가 200을 반환한다.
- [x] 모든 error가 `{code, message}` 형식이다.
- [x] 빈 데이터베이스에 연결된다. 테이블은 만들지 않는다.
- [x] `GET /health` 외의 모든 endpoint가 API.md의 예시를 하나씩 고정으로 반환한다.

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
  alt TC-RUN-02: DB 설정 없음
    API--xCompose: 시작 실패, 설정 안내
  else TC-RUN-03: 틀린 password
    API->>PostgreSQL: SELECT 1
    API--xCompose: 시작 실패, password 숨김
  else TC-RUN-01: 올바른 DB 설정
    API->>PostgreSQL: SELECT 1
    PostgreSQL-->>API: 1
    API-->>Compose: 시작 완료
  end
  Note over PostgreSQL: TC-RUN-01: 테이블 0개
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
  alt TC-RUN-01: GET /api/health
    Web->>API: GET /api/health
    API-->>Web: 200 status: ok
  else TC-RUN-04: 없는 경로, 허용하지 않은 method
    Web->>API: GET /api/none
    API-->>Web: 404 NOT_FOUND
  else TC-RUN-05: 잘못된 입력값
    Web->>API: 형식에 맞지 않는 요청
    API-->>Web: 422 INVALID_INPUT
  else 처리되지 않은 exception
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
  flowchart:
    wrappingWidth: 400
---
flowchart LR
  WEB["<b>Web</b><br/>어떤 값을 보내도<br/>같은 응답"] --> AUTH["<b>auth.py</b>"]:::mock & CHAT["<b>chat.py</b>"]:::mock & DOC["<b>documents.py</b>"]:::mock

  AUTH --> A1["<b>TC-RUN-06</b><br/>POST /auth/login<br/>GET /auth/me<br/>POST /auth/logout"]
  CHAT --> C1["<b>TC-RUN-07</b><br/>POST /conversations<br/>POST /conversations/{conversation_id}/messages"]
  CHAT --> C2["<b>TC-RUN-08</b><br/>GET /conversations<br/>GET /conversations/{conversation_id}/messages"]
  DOC --> D1["<b>TC-RUN-09</b><br/>GET /documents/{doc_id}/raw<br/>GET /documents/{doc_id}/metadata<br/>GET /documents/{doc_id}/summary"]

  classDef mock fill:#FEF3C7,stroke:#D97706,color:#78350F
```

- mock 응답은 API.md의 각 endpoint의 Case 1 응답입니다. 
- 단, `GET /conversations/{conversation_id}/messages`만 `has_more`가 `false`인 Case 2입니다.
- pytest가 API.md의 예시를 읽어 mock과 비교하므로, API.md를 고치면 mock도 함께 고칩니다.
- 현재 mock 응답 단계에서는 cookie를 검사하지 않으므로 `GET /auth/me`는 logout 뒤에도 200을 응답합니다.
- 현재 단계에서 401, 404, 409와 clarification, abstain은 나오지 않습니다. 
- 요청 형식이 틀리면 422를 응답합니다.
- 2단계부터는 남은 mock도 login해야 응답하고, 서버를 켤 때 테이블을 만듭니다. 그래서 아래 TC-RUN-01의 3번, TC-RUN-06 ~ 09는 1단계 기준 결과이며, 바뀐 동작은 2단계의 TC-DB, TC-AUTH가 확인합니다.

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-RUN-01 | 정상 | Docker 실행 중 | 1. `docker compose up --build -d --wait`<br/>2. `GET /health`<br/>3. `db`에서 테이블 목록 조회 | 1. 두 컨테이너 모두 healthy<br/>2. 200 `{"status": "ok"}`<br/>3. 테이블 0개 | Pass |
| TC-RUN-02 | 예외 | 이미지 build 완료 | `RFP_DATABASE_URL` 없이 `api` 시작 | 시작 실패, log에 `RFP_DATABASE_URL` 설정 안내 | Pass |
| TC-RUN-03 | 예외 | `db` 실행 중 | 틀린 DB password로 `api` 시작 | 시작 실패, log에 password 없음 | Pass |
| TC-RUN-04 | 예외 | 앱 실행 중 | 1. 없는 경로: `GET /none`<br/>2. 허용하지 않은 method: `DELETE /health` | 모두 404 `NOT_FOUND` | Pass |
| TC-RUN-05 | 경계/공백 | 앱 실행 중 | 1. 빈 `content`로 질문<br/>2. 4,001자로 질문<br/>3. 1자로 질문<br/>4. 4,000자로 질문 | 1. 422 `INVALID_INPUT`<br/>2. 422 `INVALID_INPUT`<br/>3. 200<br/>4. 200 | Pass |
| TC-RUN-06 | 정상 | 앱 실행 중 | 1. `POST /auth/login`<br/>2. `GET /auth/me`<br/>3. `POST /auth/logout` | 1. 200 김입찰, `session` cookie 발급<br/>2. 200 김입찰<br/>3. 204, cookie 삭제 | Pass |
| TC-RUN-07 | 정상 | 앱 실행 중 | 1. `POST /conversations`<br/>2. `c_7`에 질문: "스마트 가로등 사업 예산 얼마야?" | 1. 201 `c_7`<br/>2. `accepted` → `status` 7개 → `result`가 0.3초 간격으로 도착 | Pass |
| TC-RUN-08 | 정상 | 앱 실행 중 | 1. `GET /conversations`<br/>2. `GET /conversations/c_7/messages` | 1. 200 `c_7`, `c_5`<br/>2. 200 `m_101`, `m_102`, `has_more: false` | Pass |
| TC-RUN-09 | 정상 | 앱 실행 중 | 1. `GET /documents/R023/raw`<br/>2. `GET /documents/R023/metadata`<br/>3. `GET /documents/R023/summary` | 1. 200 `application/pdf`, 화면에 표시(`inline`)<br/>2. 200 metadata<br/>3. 200 항목 7개 | Pass |
| TC-RUN-10 | 정상 | `.env`에 `POSTGRES_*`, `RFP_LOG_LEVEL=DEBUG`, `RFP_DATA_DIR`을 기본값과 다르게 입력, DB volume 없음 | 1. `docker compose up -d --wait`<br/>2. `api` log 확인<br/>3. `api` 컨테이너에서 `/app/data` 조회, 파일 쓰기 | 1. 입력한 계정과 DB 이름으로 연결되어 healthy<br/>2. `log_level=DEBUG`가 표시되고 password는 없음<br/>3. 지정한 폴더가 보이고 쓰기는 실패 | Pass |
| TC-RUN-11 | 예외 | 이미지 build 완료 | 1. `RFP_LOG_LEVEL=LOUD`로 시작<br/>2. `RFP_DATA_DIR`에 없는 폴더를 넣고 시작 | 1. 시작 실패, 쓸 수 있는 값 안내<br/>2. 시작 실패, 폴더를 새로 만들지 않음 | Pass |

### 2. 인증, conversation 생성

**목표**: login한 consultant가 자기 conversation을 만듭니다.

**완료 기준**
- [x] 계정 등록 명령(`python -m src add-consultant`)으로 만든 계정으로 login한다.
- [x] `deps.py`의 cookie 검증을 이후 모든 endpoint가 함께 쓴다.
- [x] `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `POST /conversations`의 응답이 API.md와 같다.
- [x] 테이블 구조를 Alembic revision으로 관리하고, 서버를 켤 때 최신으로 맞춘다. 규칙은 [development.md](development.md#db-구조-버전)를 따른다.

**서버 시작과 계정 등록**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor Admin as 관리자
  participant CLI as add-consultant
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  alt TC-DB-01: 빈 DB로 시작
    API->>PostgreSQL: alembic upgrade head
    PostgreSQL-->>API: 테이블 생성, 버전 0001
  else TC-DB-01: 다시 시작
    API->>PostgreSQL: alembic upgrade head
    PostgreSQL-->>API: 이미 최신이라 변경 없음
  else TC-DB-02: DB가 코드보다 최신
    API->>PostgreSQL: alembic upgrade head
    API--xAdmin: 시작 실패, 모르는 revision 안내
  else TC-AUTH-09: RFP_SESSION_SECRET 없음, 32자 미만
    API--xAdmin: 시작 실패, 설정 안내
  end
  Admin->>CLI: email, 이름, 비밀번호
  alt TC-AUTH-01: 새 email
    CLI->>PostgreSQL: 비밀번호 hash 저장
    CLI-->>Admin: OK consultant_id
  else TC-AUTH-08: 이미 등록된 email, 8자 미만 비밀번호
    CLI-->>Admin: FAIL, 저장하지 않음
  end
```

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
  alt TC-AUTH-01: email, password 일치
    API->>PostgreSQL: consultant 조회
    API-->>Web: 200 + Set-Cookie: session
  else TC-AUTH-02: 없는 email 또는 틀린 password
    API->>PostgreSQL: consultant 조회
    API-->>Web: 401 INVALID_CREDENTIALS (둘 다 같은 응답)
  else TC-AUTH-03: 빈 값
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
  alt TC-AUTH-01: 유효한 cookie
    Web->>API: GET /auth/me
    API-->>Web: 200 consultant
  else TC-AUTH-04: cookie 없음, 위조, 7일 지남
    Web->>API: GET /auth/me
    API-->>Web: 401 NOT_AUTHENTICATED
  else TC-AUTH-05: conversation 생성
    Web->>API: POST /conversations
    API->>PostgreSQL: conversation 저장
    API-->>Web: 201 conversation_id
  else TC-AUTH-06: logout
    Web->>API: POST /auth/logout
    API-->>Web: 204 + cookie 삭제
  else TC-AUTH-07: DB 중단
    Web->>API: POST /conversations
    API--xPostgreSQL: 연결 실패
    API-->>Web: 500 INTERNAL_ERROR (내부 내용 숨김)
  end
```

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-DB-01 | 정상 | DB volume 없음 | 1. `docker compose up --build -d --wait`<br/>2. `db`에서 테이블 목록과 `alembic_version` 조회<br/>3. `api` 재시작 후 log 확인 | 1. 두 컨테이너 모두 healthy<br/>2. `consultants`, `conversations`, `alembic_version`. 버전 `0001`<br/>3. `Running upgrade`가 다시 나오지 않음 | Pass |
| TC-DB-02 | 예외 | 앱 실행 중 | 1. `db`에서 `alembic_version`을 `9999`로 변경<br/>2. `api` 재시작 | 2. 시작 실패, log에 `9999`와 development.md 안내 | Pass |
| TC-AUTH-01 | 정상 | `python -m src add-consultant`로 계정 등록, logout 상태 | 1. 등록된 email, password로 `POST /auth/login`<br/>2. 받은 cookie로 `GET /auth/me` | 1. 200, `session` cookie 발급(`HttpOnly`, 7일)<br/>2. 200, 1과 같은 consultant | Pass |
| TC-AUTH-02 | 예외 | 등록된 계정 존재, logout 상태 | 1. 틀린 password로 `POST /auth/login`<br/>2. 없는 email로 `POST /auth/login` | 둘 다 401 `INVALID_CREDENTIALS`, 같은 문구, cookie 없음 | Pass |
| TC-AUTH-03 | 경계/공백 | logout 상태 | 1. email을 비우고 `POST /auth/login`<br/>2. password를 비우고 `POST /auth/login` | 둘 다 422 "이메일과 비밀번호를 입력해 주세요." | Pass |
| TC-AUTH-04 | 예외 | 등록된 계정 존재 | 1. cookie 없이 `GET /auth/me`<br/>2. 서명을 바꾼 cookie로 `GET /auth/me`<br/>3. 발급한 지 7일 지난 cookie로 `GET /auth/me`<br/>4. cookie 없이 `POST /conversations`<br/>5. cookie 없이 `POST /auth/logout` | 모두 401 `NOT_AUTHENTICATED` | Pass |
| TC-AUTH-05 | 정상 | login 상태 | `POST /conversations` 두 번 | 둘 다 201, 서로 다른 `conversation_id` | Pass |
| TC-AUTH-06 | 정상 | login 상태 | 1. `POST /auth/logout`<br/>2. `GET /auth/me` | 1. 204, cookie 삭제<br/>2. 401 `NOT_AUTHENTICATED` | Pass |
| TC-AUTH-07 | 예외 | login 상태 | 1. `db` 컨테이너 중지<br/>2. `POST /conversations`<br/>3. `db`를 다시 시작하고 `POST /conversations` | 1. -<br/>2. 500 `INTERNAL_ERROR`, DB 정보 없음<br/>3. 201 | Pass |
| TC-AUTH-08 | 예외 | 계정 1개 등록 | 1. 대소문자만 다른 같은 email로 `add-consultant`<br/>2. 7자 비밀번호로 `add-consultant` | 둘 다 `FAIL`과 이유 표시, 종료 코드 1, 계정 수 그대로 | Pass |
| TC-AUTH-09 | 예외 | 이미지 build 완료 | 1. `.env`에 `RFP_SESSION_SECRET` 없이 `docker compose up -d`<br/>2. `RFP_SESSION_SECRET`을 31자로 넣고 `api` 시작 | 1. 컨테이너를 만들지 않고 `.env`에 설정하라는 안내<br/>2. 시작 실패, log에 32자 안내, 값은 없음 | Pass |

### 3. message 전송, 조회

**목표**: LLM 없이 `POST /conversations/{conversation_id}/messages`의 SSE, 저장, 중복 질문 차단, 재시도, resume을 완성하고, `GET /conversations/{conversation_id}/messages`로 저장된 대화를 조회합니다.

**완료 기준**
- [x] `accepted`, `status`, `result`, `error` event가 API.md 형식대로 나간다.
- [x] mock 그래프도 LangGraph로 만들어, 5단계에서 그래프만 바꾼다.
- [x] `api` 컨테이너를 재시작해도 clarification에 이어서 답할 수 있다.
- [x] `GET /conversations/{conversation_id}/messages`가 저장된 message를 `limit`, `before`로 나눠 반환한다. 답변 중이면 `is_answering: true`이고, 새로고침과 재시도 button이 이 값을 쓴다.

mock 그래프는 고정 응답만 주므로 `error` event와 재시도는 `tests/test_chat_service.py`의 자동 테스트로만 확인했습니다. E2E는 [5단계](#5-에이전트-기본-답변)의 TC-HIS-04, TC-MSG-07에서 실제 그래프로 확인하고, abstain은 [6단계](#6-출처-검증-abstain)의 TC-ABS-02에서 확인합니다.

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
  running --> running: TC-MSG-06 새 질문은 409
  running --> idle: TC-MSG-01 answer<br/>TC-ABS-02 abstain
  running --> asking: TC-MSG-03 clarification
  asking --> running: TC-MSG-03 ~ 05<br/>어떤 content든 resume
  running --> failed: TC-AGT-10 exception<br/>TC-MSG-08 서버 종료
  failed --> running: TC-MSG-07, 08<br/>같은 content는<br/>message_id 재사용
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
  participant Agent as mock 그래프
  participant PostgreSQL@{ "type": "database" }
  Web->>API: POST /conversations/c_7/messages
  alt TC-MSG-06, 10, 11: stream 시작 전 실패
    API-->>Web: 401, 404, 409, 422 JSON
  else stream 시작
    API->>PostgreSQL: user message 저장
    API-->>Web: event: accepted
    API->>Agent: 별도 task로 실행
    Agent-->>API: 진행 단계
    API-->>Web: event: status
    alt TC-MSG-01, 03: 정상 종료
      API->>PostgreSQL: assistant message 저장
      API-->>Web: event: result
    else TC-AGT-10: exception
      API-->>Web: event: error (AGENT_FAILED)
    else TC-MSG-09: connection 끊김
      Web--xAPI: disconnect
      Agent-->>API: 끝까지 실행
      API->>PostgreSQL: assistant message 저장
    end
  end
```

mock 그래프(`src/agents/mock_graph.py`)는 질문 내용을 보지 않습니다. "가로등 사업 마감 언제야?"만 되묻고(Case 9), 그 외에는 항상 Case 3의 답변을 줍니다. `status`를 0.3초 간격으로 7번 보내므로 답변 하나에 약 2초가 걸리고, **답변 중**은 질문을 보낸 뒤 이 2초 사이를 말합니다.

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-DB-03 | 정상 | DB volume 없음 | 1. `docker compose up --build -d --wait`<br/>2. `db`에서 테이블 목록과 `alembic_version` 조회 | 1. 두 컨테이너 모두 healthy<br/>2. `messages`와 `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`가 추가됨. 버전 `0002` | Pass |
| TC-MSG-01 | 정상 | login 상태, 새 conversation | 1. 질문: "스마트 가로등 사업 예산 얼마야?"<br/>2. `GET /conversations/{conversation_id}/messages` | 1. `accepted` → `status` 7번 → `result`(answer, Case 3)<br/>2. 질문, 답변 순서로 2건, `is_answering: false` | Pass |
| TC-MSG-03 | 정상 | login 상태, 새 conversation | 1. 질문: "가로등 사업 마감 언제야?"<br/>2. option 전송: "R023: 스마트 가로등 통합관제" | 1. `result`(clarification, Case 9), `options` 2개<br/>2. `result`(answer) 도착 | Pass |
| TC-MSG-04 | 예외 | login 상태, 마지막 message가 clarification | 다른 질문 전송: "클라우드 공고 있어?" | 새 질문이 아니라 clarification의 답으로 처리(resume)하고 `result` 1회 | Pass |
| TC-MSG-05 | 정상 | login 상태, 마지막 message가 clarification | 1. `api` 컨테이너 재시작<br/>2. option 전송: "R023: 스마트 가로등 통합관제" | 1. 정상 시작<br/>2. 이어서 `result`(answer) | Pass |
| TC-MSG-06 | 예외 | login 상태, 답변 중인 conversation | 같은 conversation에 새 질문 전송 | 409 `CONVERSATION_BUSY`, 앞 질문의 답변은 정상 완료 | Pass |
| TC-MSG-08 | 예외 | login 상태, 답변 중인 conversation | 1. `api` 컨테이너를 강제 종료(`docker compose kill api`)하고 다시 시작<br/>2. `GET /conversations/{conversation_id}/messages`<br/>3. 같은 질문을 다시 전송 | 1. 정상 시작<br/>2. 마지막이 질문, `is_answering: false`<br/>3. 409가 아니라 `accepted`부터 다시 시작, `message_id`는 처음과 같고 `result`(answer) 도착 | Pass |
| TC-MSG-09 | 예외 | login 상태, 새 conversation | 1. 질문을 보내고 `accepted`를 받은 뒤 연결 끊기<br/>2. 답변이 끝날 시간 뒤 `GET /conversations/{conversation_id}/messages` | 1. -<br/>2. 마지막이 답변, `is_answering: false` | Pass |
| TC-MSG-10 | 예외 | consultant 2명 등록 | 1. cookie 없이 질문<br/>2. 없는 conversation에 질문<br/>3. 다른 consultant의 conversation에 질문 | 1. 401 `NOT_AUTHENTICATED`<br/>2. 404 `NOT_FOUND`<br/>3. 404 `NOT_FOUND` | Pass |
| TC-MSG-11 | 경계/공백 | login 상태, 새 conversation | 1. 빈 `content`로 질문<br/>2. 4,001자로 질문<br/>3. 4,000자로 질문 | 1. 422 "질문을 입력해 주세요."<br/>2. 422 "질문은 4,000자까지 보낼 수 있습니다."<br/>3. `accepted`부터 정상 진행 | Pass |

`docker compose restart api`는 진행 중인 답변이 끝날 때까지 기다린 뒤 종료하므로, TC-MSG-08은 강제 종료로 확인합니다. TC-MSG-02(abstain)는 6단계의 TC-ABS-02와 같아 지웠고, TC-MSG-07(재시도)은 5단계로 옮겼습니다.

**지난 message 조회**

새로고침하거나 주소로 conversation을 직접 열면 Frontend가 이 API로 화면을 채웁니다.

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
  alt TC-HIS-01: 최신 page
    Web->>API: GET /conversations/c_7/messages?limit=2
    API-->>Web: 200 m_103, m_104, has_more: true
  else TC-HIS-02: 이전 page
    Web->>API: GET /conversations/c_7/messages?before=m_103
    API-->>Web: 200 m_101, m_102, has_more: false
  else TC-HIS-03: 답변 중
    Web->>API: GET /conversations/c_7/messages
    API-->>Web: 200 is_answering: true
  else TC-MSG-08: 답변 없이 끝난 질문
    Web->>API: GET /conversations/c_7/messages
    API-->>Web: 200 마지막이 user message, is_answering: false
  else TC-HIS-05: 다른 consultant의 conversation
    Web->>API: GET /conversations/c_9/messages
    API-->>Web: 404 NOT_FOUND
  else TC-HIS-06: 잘못된 before, limit
    Web->>API: GET /conversations/c_7/messages?limit=0
    API-->>Web: 422 INVALID_INPUT
  end
```

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-HIS-01 | 정상 | login 상태, message가 4건인 conversation | `GET /conversations/{conversation_id}/messages?limit=2` | 200, 최신 2건이 오래된 순으로 표시, `has_more: true` | Pass |
| TC-HIS-02 | 정상 | TC-HIS-01에 이어서 | `before`에 TC-HIS-01의 첫 `message_id`를 넣어 조회 | 200, 이전 2건, `has_more: false` | Pass |
| TC-HIS-03 | 정상 | login 상태, 답변 중인 conversation | 1. `GET /conversations/{conversation_id}/messages`<br/>2. 답변이 끝난 뒤 다시 조회 | 1. 마지막이 질문, `is_answering: true`<br/>2. 마지막이 답변, `is_answering: false` | Pass |
| TC-HIS-05 | 예외 | consultant 2명 등록 | 다른 consultant의 conversation으로 `GET /conversations/{conversation_id}/messages` | 404 `NOT_FOUND` | Pass |
| TC-HIS-06 | 경계/공백 | login 상태, message가 있는 conversation | 1. `limit=0`<br/>2. `limit=101`<br/>3. 없는 `message_id`를 `before`에 입력<br/>4. `limit=1`, `limit=100` | 1. 422 `INVALID_INPUT`<br/>2. 422 `INVALID_INPUT`<br/>3. 422 `INVALID_INPUT`<br/>4. 200 | Pass |

TC-HIS-04(답변 생성에 실패한 conversation 조회)는 5단계로 옮겼습니다. 서버 종료로 답변 없이 끝난 질문의 조회는 TC-MSG-08의 2번에서 확인합니다.

### 4. 공고 데이터

**목표**: 공고 metadata와 summary를 적재하고, endpoint와 에이전트 도구가 같은 함수로 조회합니다.

**완료 기준**
- [ ] 데이터 파트 결과물로 `documents`, `summaries` 테이블을 확정한다.
- [ ] 적재 script를 다시 실행해도 중복되지 않는다.
- [ ] `GET /documents/{doc_id}/metadata`, `GET /documents/{doc_id}/summary`의 응답이 API.md와 같다.
- [ ] 원문에 마감 시각이 없는 공고는 `deadline_at`을 날짜만(`YYYY-MM-DD`) 반환한다. `src/schemas/documents.py`의 `deadline_at` 타입도 날짜를 받게 바꾼다.

> 시작 전 확인
> - 데이터 파트 결과물이 안정됐는지 확인합니다. 늦어지면 5단계를 `retrieve`, `calculate` 도구부터 시작합니다.
> - summary를 생성할 담당자를 정합니다. 현재 schema만 있고 생성 코드는 없습니다.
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
  Script->>PostgreSQL: TC-DOC-01: 두 번 적재해도 건수 같음
  alt TC-DOC-02: 공고 있음
    Web->>API: GET /documents/R023/metadata
    API-->>Web: 200 metadata
  else TC-DOC-03: 일부 값 없음
    Web->>API: GET /documents/R047/metadata
    API-->>Web: 200 (없는 값은 null)
    Web->>API: GET /documents/R031/metadata
    API-->>Web: 200 (deadline_at은 날짜만)
  else TC-DOC-04: summary 있음
    Web->>API: GET /documents/R023/summary
    API-->>Web: 200 items
  else TC-DOC-05: summary만 없음
    Web->>API: GET /documents/R047/summary
    API-->>Web: 404 SUMMARY_NOT_FOUND
  else TC-DOC-06: 공고 없음
    Web->>API: GET /documents/R999/summary
    API-->>Web: 404 NOT_FOUND
  end
```

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-DOC-01 | 정상 | `documents`, `summaries` 테이블이 비어 있음 | 적재 script를 두 번 실행 | 두 번 모두 성공하고 건수가 같음 | - |
| TC-DOC-02 | 정상 | login 상태, 테스트용 공고 적재 | `GET /documents/R023/metadata` | 200, 적재한 값과 같음(Case 1) | - |
| TC-DOC-03 | 경계/공백 | login 상태, 테스트용 공고 적재 | 1. 일부 값이 없는 공고: `GET /documents/R047/metadata`<br/>2. 마감 시각이 없는 공고: `GET /documents/R031/metadata` | 1. 200, 없는 값은 `null`(Case 3)<br/>2. 200, `deadline_at`이 `2027-01-07`처럼 날짜만(Case 2) | - |
| TC-DOC-04 | 정상 | login 상태, 테스트용 공고 적재 | `GET /documents/R023/summary` | 200, 항목이 정해진 순서로 표시되고 문서에 없는 항목은 `values: []` | - |
| TC-DOC-05 | 예외 | login 상태, 테스트용 공고 적재 | summary가 없는 공고: `GET /documents/R047/summary` | 404 `SUMMARY_NOT_FOUND` | - |
| TC-DOC-06 | 예외 | login 상태, 테스트용 공고 적재 | 1. 없는 공고: `GET /documents/R999/metadata`<br/>2. 없는 공고: `GET /documents/R999/summary` | 둘 다 404 `NOT_FOUND` | - |
| TC-DOC-07 | 예외 | logout 상태, 테스트용 공고 적재 | 1. `GET /documents/R023/metadata`<br/>2. `GET /documents/R023/summary` | 둘 다 401 `NOT_AUTHENTICATED` | - |

### 5. 에이전트 기본 답변

**목표**: 실제 LLM이 도구를 골라 citation이 있는 답변을 만듭니다.

**완료 기준**
- [ ] mock 그래프를 실제 그래프로 바꾸고 3단계 테스트가 그대로 통과한다.
- [ ] 샘플 공고로 Case 2 ~ 8을 재현한다.
- [ ] 자동 테스트는 정해진 응답을 내는 가짜 LLM으로 실행한다.
- [ ] 3단계에서 옮겨 온 TC-HIS-04, TC-MSG-07로 답변 생성 실패와 재시도를 실제 그래프로 확인한다.

> 시작 전 확인: 상세 설계를 먼저 검토받습니다. 이 단계부터 `OPENAI_API_KEY`가 필요합니다.
>
> 그래프 실행의 시간 제한(timeout)을 이 단계에서 정합니다. 지금은 제한이 없어, LLM 호출이 끝나지 않으면 그 conversation은 서버를 재시작할 때까지 409 `CONVERSATION_BUSY`입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  Q1["<b>TC-AGT-01</b><br/>보안 요구사항<br/>정리해줘"] --> R["retrieve"]
  Q2["<b>TC-AGT-02</b><br/>예산 얼마야?"] --> SUM["select_summary"]
  Q3["<b>TC-AGT-03</b><br/>두 사업 예산<br/>비교해줘"] --> SUM
  Q4["<b>TC-AGT-04</b><br/>1월 10일까지<br/>마감하는 공고"] --> RFP["select_rfp"]
  Q5["<b>TC-AGT-05</b><br/>예산 100억<br/>넘는 공고"] --> RFP
  Q6["<b>TC-AGT-06</b><br/>마감까지<br/>며칠 남았어?"] --> SUM2["select_summary"] --> CALC["calculate"]
  Q7["<b>TC-AGT-07</b><br/>공고번호<br/>알려줘"] --> META["select_metadata"]
  Q8["<b>TC-AGT-08</b><br/>안녕"] --> NONE["도구 없음"]

  R --> A1["Case 2<br/>page, quote"]
  SUM --> A2["Case 3, 4<br/>page"]
  RFP --> A3["Case 5, 6<br/>목록 또는 없음"]
  CALC --> A4["Case 7<br/>page, 계산 결과"]
  META --> A5["answer<br/>page는 null"]
  NONE --> A6["Case 8<br/>citation 없음"]

  classDef tool fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  class R,SUM,SUM2,RFP,META,CALC tool
```

문장은 실행할 때마다 달라질 수 있으므로 값과 citation으로 판단합니다.

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-AGT-01 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "스마트 가로등 통합관제 보안 요구사항 정리해줘" | 암호화 저장과 2단계 인증을 답함. citation은 `R023`의 31, 32쪽이고 `quote`가 있음 | - |
| TC-AGT-02 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "스마트 가로등 통합관제 예산 얼마야?" | 3억 5천만 원. citation은 `R023`의 12쪽 | - |
| TC-AGT-03 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "스마트 가로등 통합관제와 유지보수 예산 비교해줘" | 유지보수가 1억 3천만 원 더 많음. citation은 `R023`의 12쪽, `R031`의 8쪽 | - |
| TC-AGT-04 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "1월 10일까지 마감하는 가로등 공고 보여줘" | `R023`, `R031` 2건. citation의 `page`는 `null` | - |
| TC-AGT-05 | 경계/공백 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "예산 100억 넘는 가로등 공고 있어?" | 조건에 맞는 공고가 없다고 답함. citation 없음 | - |
| TC-AGT-06 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "스마트 가로등 통합관제 마감까지 며칠 남았어?" | 2027년 1월 5일까지 남은 일수가 오늘 날짜 기준으로 맞음. citation은 `R023`의 3쪽 | - |
| TC-AGT-07 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "스마트 가로등 통합관제 공고번호 알려줘" | 20261201234. citation은 `R023`, `page`는 `null` | - |
| TC-AGT-08 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 질문: "안녕" | 인사로 답함. citation 없음 | - |
| TC-AGT-09 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 1. 질문: "스마트 가로등 통합관제 예산 얼마야?"<br/>2. 같은 conversation에 질문: "그 사업 보안 요구사항은?" | 1. 3억 5천만 원<br/>2. 사업명을 말하지 않아도 `R023`의 보안 요구사항을 답함 | - |
| TC-AGT-10 | 예외 | 잘못된 `OPENAI_API_KEY`로 `api` 실행, login 상태 | 질문: "안녕" | `error`(`AGENT_FAILED`). 응답과 log에 key 없음 | - |
| TC-HIS-04 | 예외 | TC-AGT-10에 이어서 | `GET /conversations/{conversation_id}/messages` | 200, 마지막이 질문, `is_answering: false` | - |
| TC-MSG-07 | 예외 | TC-HIS-04에 이어서 | 1. 올바른 `OPENAI_API_KEY`로 `api` 재시작<br/>2. 같은 질문 "안녕"을 다시 전송 | 1. 정상 시작<br/>2. `accepted`의 `message_id`가 TC-AGT-10과 같고, `result`(answer) 도착 | - |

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
  GR -- "<b>TC-ABS-01</b> 아니요" --> RW((rewrite))
  RW -- "새 질의로 재검색" --> TN
  GR -- "<b>TC-ABS-02</b> 재작성 2회 도달" --> X11["abstain · Case 11<br/>관련 내용 없음"]:::stop
  AG -- "도구 호출" --> TN
  AG -- "<b>TC-ABS-03</b> 도구 호출 6회 도달" --> X12["abstain · Case 12<br/>정보 부족"]:::stop
  AG -- "답변 준비" --> ANS((answer))
  ANS --> V{"verify<br/>출처 맞음?"}
  V -- "예" --> OK["답변"]:::ok
  V -- "<b>TC-ABS-04</b> 첫 실패" --> ANS
  V -- "<b>TC-ABS-05</b> 두 번째 실패" --> X13["abstain · Case 13<br/>출처 확인 불가"]:::stop

  classDef stop fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
  classDef ok fill:#DCFCE7,stroke:#16A34A,color:#14532D
```

TC-ABS-03 ~ 05는 실제 LLM으로 항상 같은 상황을 만들 수 없어, 정해진 응답을 내는 가짜 LLM으로 `api`를 실행합니다.

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-ABS-01 | 정상 | login 상태, 샘플 공고 3건 | 본문과 다른 표현으로 질문: "스마트 가로등 통합관제 해킹 대비는 어떻게 해야 해?" | `search` status가 2번 이상 온 뒤 answer. citation은 `R023`의 31쪽 또는 32쪽 | - |
| TC-ABS-02 | 예외 | login 상태, 샘플 공고 3건 | 질문: "스마트 가로등 통합관제 작년 낙찰자 누구야?" | abstain(Case 11 문구), citation 없음 | - |
| TC-ABS-03 | 예외 | 가짜 LLM이 도구 호출만 반복, login 상태 | 질문: "스마트 가로등 통합관제 예산 얼마야?" | 도구를 6번 호출한 뒤 abstain(Case 12 문구) | - |
| TC-ABS-04 | 예외 | 가짜 LLM이 첫 답변에만 틀린 출처를 넣음, login 상태 | 질문: "스마트 가로등 통합관제 예산 얼마야?" | `answer`, `verify` status가 2번씩 온 뒤 answer | - |
| TC-ABS-05 | 예외 | 가짜 LLM이 모든 답변에 틀린 출처를 넣음, login 상태 | 질문: "스마트 가로등 통합관제 예산 얼마야?" | abstain(Case 13 문구), 틀린 답변은 전송되지 않음 | - |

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
  N -- "<b>TC-ASK-01</b> 1건" --> OK["바로 답변"]:::ok
  N -- "<b>TC-ASK-02, 07</b><br/>2 ~ 5건" --> C9["Case 9<br/>options 표시"]:::ask
  N -- "<b>TC-ASK-03, 07</b><br/>6건 이상,<br/>대상을 알 수 없음" --> C10["Case 10<br/>기관명이나<br/>사업명 질문"]:::ask
  C9 & C10 --> IN{"사용자 답"}
  IN -- "<b>TC-ASK-04</b> option 선택" --> OK2["원래 질문에 답변"]:::ok
  IN -- "<b>TC-ASK-05</b> 직접 입력" --> OK2
  IN -- "<b>TC-ASK-06</b> 다른 질문" --> AG["agent가 판단<br/>답변 또는 다시 질문"]

  classDef ok fill:#DCFCE7,stroke:#16A34A,color:#14532D
  classDef ask fill:#FEF3C7,stroke:#D97706,color:#78350F
```

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-ASK-01 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 후보가 1건인 질문: "학사정보시스템 보안 요구사항 알려줘" | 되묻지 않고 answer. citation은 `R047`의 9쪽 | - |
| TC-ASK-02 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 후보가 2건인 질문: "가로등 사업 마감 언제야?" | clarification(Case 9), `options`에 `R023`, `R031` | - |
| TC-ASK-03 | 정상 | login 상태, 샘플 공고 3건, 새 conversation | 대상을 알 수 없는 질문: "그 공고 요약해줘" | clarification(Case 10), `options: []` | - |
| TC-ASK-04 | 정상 | TC-ASK-02의 clarification을 받은 상태 | option 전송: "R023: 스마트 가로등 통합관제" | 2027년 1월 5일 17시. citation은 `R023` | - |
| TC-ASK-05 | 정상 | TC-ASK-02의 clarification을 받은 상태 | 직접 입력: "유지보수 쪽이요" | 2027년 1월 7일 15시. citation은 `R031` | - |
| TC-ASK-06 | 예외 | TC-ASK-02의 clarification을 받은 상태 | 다른 질문 전송: "클라우드 공고 있어?" | 공고를 임의로 골라 마감일을 답하지 않음. 새 질문에 답하거나 다시 되물음 | - |
| TC-ASK-07 | 경계/공백 | login 상태, 이름이 비슷한 공고를 5건, 6건씩 적재 | 1. 후보가 5건인 질문<br/>2. 후보가 6건인 질문 | 1. clarification, `options` 5개<br/>2. clarification, `options: []` | - |

### 8. PDF 조회

**목표**: citation을 클릭하면 공고 원문 PDF를 표시합니다.

**완료 기준**
- [ ] 브라우저에서 `#page=12`로 해당 page가 열린다.
- [x] `data/raw/PDF/`를 `api` 컨테이너에 읽기 전용으로 연결한다. 1단계에서 `RFP_DATA_DIR` 폴더 전체를 연결했다.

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
  alt TC-PDF-01: PDF 있음 (한글 파일명 포함)
    API->>Disk: PDF 읽기
    API-->>Web: 200 application/pdf, inline
  else TC-PDF-02: 공고 없음
    API-->>Web: 404 NOT_FOUND
  else TC-PDF-03: 공고는 있지만 PDF 없음
    API->>Disk: PDF 읽기 실패
    API-->>Web: 404 NOT_FOUND
  end
```

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-PDF-01 | 정상 | login 상태, 파일명이 한글인 공고 적재 | `GET /documents/R023/raw` | 200 `application/pdf`, `inline`. 원본 PDF와 내용이 같음 | - |
| TC-PDF-02 | 예외 | login 상태 | 없는 공고: `GET /documents/R999/raw` | 404 `NOT_FOUND` | - |
| TC-PDF-03 | 예외 | login 상태, 공고는 적재했지만 PDF 파일이 없음 | `GET /documents/R023/raw` | 404 `NOT_FOUND` | - |
| TC-PDF-04 | 정상 | 브라우저에서 login한 상태 | 주소창에 `/api/documents/R023/raw#page=12` 입력 | download하지 않고 PDF 12쪽을 표시 | - |
| TC-PDF-05 | 예외 | logout 상태 | `GET /documents/R023/raw` | 401 `NOT_AUTHENTICATED` | - |

### 9. 실제 검색으로 교체, 평가

**목표**: 샘플을 실제 데이터와 검색으로 바꾸고 품질을 측정합니다.

**완료 기준**
- [ ] `compose.yaml`에 Chroma 컨테이너를 추가하고 `api`가 HTTP로 연결한다.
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
  REAL["실제 검색"] --> T1{"계약 테스트<br/>통과?"}
  T1 -- "아니요" --> FIX["계약에 맞게 수정"] --> REAL
  T1 -- "예" --> SWAP["SampleRetriever<br/>교체"]
  SWAP --> EV["50문항 실행"]
  EV --> E1["<b>TC-EVAL-01</b><br/>단순 사실 10"] & E2["<b>TC-EVAL-02</b><br/>문서 1개 10"] & E3["<b>TC-EVAL-03</b><br/>여러 문서 10"] & E4["<b>TC-EVAL-04</b><br/>문서에 없음 10"] & E5["<b>TC-EVAL-05</b><br/>맥락 유지 10"]
  E1 & E2 & E3 & E4 & E5 --> REC["유형별 점수 기록"]
```

- 계약 테스트는 `tests/test_retrieval_contract.py`입니다.
- 평가 자료의 `doc_id`는 API와 같은 `R023` 형식이며, 점수는 평가 자료 README의 채점 규칙을 따릅니다.
- 맥락 유지 문항은 `history`를 먼저 넣고 질문합니다.

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-EVAL-01 | 정상 | login 상태, 실제 공고와 검색 연결 | 단순 사실 10문항을 문항마다 새 conversation에서 질문 | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 ~ 2점)를 기록 | - |
| TC-EVAL-02 | 정상 | login 상태, 실제 공고와 검색 연결 | 문서 1개 참고 10문항을 문항마다 새 conversation에서 질문 | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 ~ 2점)를 기록 | - |
| TC-EVAL-03 | 정상 | login 상태, 실제 공고와 검색 연결 | 여러 문서 참고 10문항을 문항마다 새 conversation에서 질문 | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 ~ 2점)를 기록 | - |
| TC-EVAL-04 | 예외 | login 상태, 실제 공고와 검색 연결 | 문서에 없는 질문 10문항을 문항마다 새 conversation에서 질문 | 8문항은 정보가 없다고 답함. 1문항은 질문의 틀린 내용을 바로잡고, 1문항은 문서에 있는 것만 답함 | - |
| TC-EVAL-05 | 정상 | login 상태, 실제 공고와 검색 연결 | 맥락 유지 10문항을 `history` 다음에 이어서 질문 | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 ~ 2점)를 기록 | - |

### 10. 대화 목록 조회

**목표**: 사이드바에 지난 conversation 목록을 보여 줍니다.

**완료 기준**
- [ ] `GET /conversations`는 message가 있는 conversation만 최근 활동순으로 최대 50개 반환한다.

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
  alt TC-LIST-01: 질문한 conversation만
    Web->>API: GET /conversations
    API-->>Web: 200 최근 활동순, 빈 conversation 제외
  else TC-LIST-02: 없음, 51개
    Web->>API: GET /conversations
    API-->>Web: 200 conversations: [] 또는 최근 50개
  end
```

**테스트케이스**

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-LIST-01 | 정상 | login 상태, 질문한 conversation 2개와 빈 conversation 1개 | `GET /conversations` | 200, 질문한 2개만 최근 활동순으로 표시, `title`은 첫 질문의 앞 30자 | - |
| TC-LIST-02 | 경계/공백 | conversation이 없는 계정, 질문한 conversation이 51개인 계정 | 1. conversation이 없는 계정으로 `GET /conversations`<br/>2. 51개인 계정으로 `GET /conversations` | 1. 200 `conversations: []`<br/>2. 200, 최근 50개 | - |
