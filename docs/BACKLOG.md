# RFP Insight Backlog

FastAPI와 LangGraph 개발 순서입니다. 응답 형식은 [API.md](API.md), 구조는 [ARCHITECTURE.md](ARCHITECTURE.md)를 따릅니다.

## 1. 단계 표와 바로가기

화살표 글자가 순서의 근거입니다. 파란색은 완료 기준을 모두 채운 단계, 회색은 다른 파트의 결과물입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart TB
  S0["<b>0. 검색 계약 협의</b>"]
  S1["<b>1. container 생성 </b><br/><b>api mock</b>"]:::done
  S2["<b>2. 사용자 인증</b><br/><b>conversation 생성</b>"]:::done
  S3["<b>3. message 전송, 조회</b><br/><b>mock 그래프로 고정된 메시지만 전송</b>"]:::done
  S4["<b>4. 공고 테이블 직접 조회 기능</b><br/>"]:::done
  S5["<b>5. 에이전트</b><br/><b>기본 답변만 가능</b>"]:::done
  S6["<b>6. 에이전트</b><br/><b>출처 검증 기능</b><br/><b>abstain 기능</b>"]
  S7["<b>7. 에이전트</b><br/><b>되묻기 기능</b><br/>"]
  S8["<b>8. PDF 문서 조회</b>"]:::done
  S9["<b>9. 실제 벡터 검색</b><br/><b>50문항 평가</b>"]
  S10["<b>10. 대화 목록 조회</b><br/>"]:::done
  S11["<b>11. 공고 summary</b><br/><b>일정이 남으면 진행</b>"]
  S12["<b>12. 청크 파일을</b><br/><b>설정에서 선택</b>"]:::done
  S13["<b>13. citation에</b><br/><b>인용문의 실제 page</b>"]:::done
  S14["<b>14. 고객사 프로필</b><br/><b>테이블과 도구</b>"]
  DATA[("데이터 파트<br/>metadata")]:::ext
  RAG[("검색 파트<br/>벡터 검색")]:::ext

  S1 -- "DB 연결" --> S2
  S1 -- "DB 연결" --> S4
  S2 -- "cookie, conversation_id 생성" --> S3
  DATA -. "안정된 뒤 테이블 스키마 확정" .-> S4
  S3 -- "그래프 로직 구체화" --> S5
  S0 -- "검색 함수 형식 확정" --> S5
  S4 -- "도구가 쓰는 조회 함수가 준비됨" --> S5
  S4 -- "summary에 넣을 metadata가 준비됨" --> S11
  S3 -- "저장된 message" --> S10
  S5 -- "검증할 답변이 생김" --> S6
  S5 -- "AI 메시지에 출처 목록 실제로 연결" --> S8
  S6 --> S7
  S5 -- "평가할 에이전트가 준비됨" --> S9
  S9 -. "측정 결과가 근거" .-> S6
  RAG -. "검색 함수가 계약대로 구현됨" .-> S9
  S9 -- "실제 청크 파일로 검색" --> S12
  S12 -- "선택한 청크 파일의 spans를 읽음" --> S13
  S4 -- "CSV 적재 방식을 재사용" --> S14
  S5 -- "도구를 등록할 에이전트가 준비됨" --> S14

  classDef done fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  classDef ext fill:#F3F4F6,stroke:#9CA3AF,color:#374151
```


| 단계                                              | Endpoint                                                                                             | Milestone | 상태                                          | 끝나면 가능한 것                              |
| ----------------------------------------------- | ---------------------------------------------------------------------------------------------------- | --------- | ------------------------------------------- | -------------------------------------- |
| [0. 검색 계약](#0-검색-계약)                            |                                                                                                      |           | 구현 완료, 팀 확인 중                               | 검색 구현과 에이전트를 따로 개발                     |
| [1. 실행 기반](#1-실행-기반)                            | `GET /health`<br/>나머지는 mock                                                                          | M2        | 완료                                          | Docker로 로컬 실행, **Frontend 연동 시작**      |
| [2. 인증, conversation 생성](#2-인증-conversation-생성) | `POST /auth/login`<br/>`POST /auth/logout`<br/>`GET /auth/me`<br/>`POST /conversations`              | M2        | 완료                                          | login                                  |
| [3. message 전송, 조회](#3-message-전송-조회)           | `POST /conversations/{conversation_id}/messages`<br/>`GET /conversations/{conversation_id}/messages` | M2        | 완료                                          | 질문 저장, 재시도, 되묻기에 이어서 답하기, 새로고침 후 대화 복원 |
| [4. 공고 metadata](#4-공고-metadata)                | `GET /documents/{doc_id}/metadata`                                                                   | M2        | 구현 완료                                       | 공고 metadata 적재, 조회                     |
| [5. 에이전트 기본 답변](#5-에이전트-기본-답변)                  | `POST /conversations/{conversation_id}/messages`                                                     | M2        | 구현 완료                                       | **핵심 기능 시연**                           |
| [6. 출처 검증, abstain](#6-출처-검증-abstain)           | `POST /conversations/{conversation_id}/messages`                                                     | M2        | 보류. 9단계 검색/생성 측정 결과로 필요한 것만 진행                    | 근거 없는 답변 차단                            |
| [7. 되묻기](#7-되묻기)                                | `POST /conversations/{conversation_id}/messages`                                                     | M2        | 보류. 9단계 검색/생성 측정 결과로 필요한 것만 진행.                                         | 모호한 질문 처리                              |
| [8. PDF 조회](#8-pdf-조회)                          | `GET /documents/{doc_id}/raw`                                                                        | M2        | 완료 | citation에서 원문 확인                       |
| [9. 실제 검색으로 교체, 평가](#9-실제-검색으로-교체-평가)           |                                                                                                      |           | 검색 교체 구현 완료, 평가 준비 중                        | 50문항 평가                                |
| [10. 대화 목록 조회](#10-대화-목록-조회)                    | `GET /conversations`                                                                                 | M3        | 구현 완료                                      | 사이드바에서 지난 대화 열기                        |
| [11. 공고 summary](#11-공고-summary)                | `GET /documents/{doc_id}/summary`                                                                    |           | 일정이 남으면 진행.<br/>그때까지 endpoint는 mock, 도구는 없음 | 공고의 핵심 항목 조회                           |
| [12. 청크 파일을 설정에서 선택](#12-청크-파일을-설정에서-선택) |  |  | 구현 완료 | 실험마다 다른 청크 파일로 검색, 평가 |
| [13. 인용문의 실제 page](#13-인용문의-실제-page) | `POST /conversations/{conversation_id}/messages` |  | 구현 완료 | citation을 클릭하면 인용문이 있는 page가 열림 |
| [14. 고객사 프로필](#14-고객사-프로필) | `POST /conversations/{conversation_id}/messages` |  | 구현 완료. 실제 LLM 6문항 중 3문항 Pass | 고객사가 공고에 참여할 수 있는지 프로필을 근거로 답변 |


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
  C -- "RFP_CHROMA_HOST 없음<br/>(테스트, Docker 없는 개발)" --> SAMPLE["<b>SampleRetriever</b><br/>가상 공고 4건에서<br/>질문의 단어가 있는<br/>chunk를 찾음"]
  C -- "RFP_CHROMA_HOST 있음<br/>(9단계)" --> REAL["<b>ChromaRetriever</b><br/>실제 공고의<br/>벡터 검색"]:::now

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
- 2단계부터는 남은 mock도 login해야 응답하고, 서버를 켤 때 테이블을 만듭니다. 그래서 아래 TC-RUN-01의 3번, TC-RUN-06 \~ 09는 1단계 기준 결과이며, 바뀐 동작은 2단계의 TC-DB, TC-AUTH가 확인합니다.

**테스트케이스**


| TC ID     | 구분    | 사전 조건                                                                                  | 테스트 스텝 및 입력 값                                                                                           | 기대 결과                                                                                                 | 결과   |
| --------- | ----- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- | ---- |
| TC-RUN-01 | 정상    | Docker 실행 중                                                                            | 1. `docker compose up --build -d --wait`<br/>2. `GET /health`<br/>3. `db`에서 테이블 목록 조회                   | 1. 두 컨테이너 모두 healthy<br/>2. 200 `{"status": "ok"}`<br/>3. 테이블 0개                                      | Pass |
| TC-RUN-02 | 예외    | 이미지 build 완료                                                                           | `RFP_DATABASE_URL` 없이 `api` 시작                                                                          | 시작 실패, log에 `RFP_DATABASE_URL` 설정 안내                                                                  | Pass |
| TC-RUN-03 | 예외    | `db` 실행 중                                                                              | 틀린 DB password로 `api` 시작                                                                                | 시작 실패, log에 password 없음                                                                               | Pass |
| TC-RUN-04 | 예외    | 앱 실행 중                                                                                 | 1. 없는 경로: `GET /none`<br/>2. 허용하지 않은 method: `DELETE /health`                                           | 모두 404 `NOT_FOUND`                                                                                    | Pass |
| TC-RUN-05 | 경계/공백 | 앱 실행 중                                                                                 | 1. 빈 `content`로 질문<br/>2. 4,001자로 질문<br/>3. 1자로 질문<br/>4. 4,000자로 질문                                    | 1. 422 `INVALID_INPUT`<br/>2. 422 `INVALID_INPUT`<br/>3. 200<br/>4. 200                               | Pass |
| TC-RUN-06 | 정상    | 앱 실행 중                                                                                 | 1. `POST /auth/login`<br/>2. `GET /auth/me`<br/>3. `POST /auth/logout`                                  | 1. 200 김입찰, `session` cookie 발급<br/>2. 200 김입찰<br/>3. 204, cookie 삭제                                  | Pass |
| TC-RUN-07 | 정상    | 앱 실행 중                                                                                 | 1. `POST /conversations`<br/>2. `c_7`에 질문: "스마트 가로등 사업 예산 얼마야?"                                         | 1. 201 `c_7`<br/>2. `accepted` → `status` 7개 → `result`가 0.3초 간격으로 도착                                 | Pass |
| TC-RUN-08 | 정상    | 앱 실행 중                                                                                 | 1. `GET /conversations`<br/>2. `GET /conversations/c_7/messages`                                        | 1. 200 `c_7`, `c_5`<br/>2. 200 `m_101`, `m_102`, `has_more: false`                                    | Pass |
| TC-RUN-09 | 정상    | 앱 실행 중                                                                                 | 1. `GET /documents/R923/raw`<br/>2. `GET /documents/R923/metadata`<br/>3. `GET /documents/R923/summary` | 1. 200 `application/pdf`, 화면에 표시(`inline`)<br/>2. 200 metadata<br/>3. 200 항목 7개                       | Pass |
| TC-RUN-10 | 정상    | `.env`에 `POSTGRES_*`, `RFP_LOG_LEVEL=DEBUG`, `RFP_DATA_DIR`을 기본값과 다르게 입력, DB volume 없음 | 1. `docker compose up -d --wait`<br/>2. `api` log 확인<br/>3. `api` 컨테이너에서 `/app/data` 조회, 파일 쓰기          | 1. 입력한 계정과 DB 이름으로 연결되어 healthy<br/>2. `log_level=DEBUG`가 표시되고 password는 없음<br/>3. 지정한 폴더가 보이고 쓰기는 실패 | Pass |
| TC-RUN-11 | 예외    | 이미지 build 완료                                                                           | 1. `RFP_LOG_LEVEL=LOUD`로 시작<br/>2. `RFP_DATA_DIR`에 없는 폴더를 넣고 시작                                         | 1. 시작 실패, 쓸 수 있는 값 안내<br/>2. 시작 실패, 폴더를 새로 만들지 않음                                                     | Pass |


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


| TC ID      | 구분    | 사전 조건                                            | 테스트 스텝 및 입력 값                                                                                                                                                                          | 기대 결과                                                                                                                        | 결과   |
| ---------- | ----- | ------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- | ---- |
| TC-DB-01   | 정상    | DB volume 없음                                     | 1. `docker compose up --build -d --wait`<br/>2. `db`에서 테이블 목록과 `alembic_version` 조회<br/>3. `api` 재시작 후 log 확인                                                                          | 1. 두 컨테이너 모두 healthy<br/>2. `consultants`, `conversations`, `alembic_version`. 버전 `0001`<br/>3. `Running upgrade`가 다시 나오지 않음 | Pass |
| TC-DB-02   | 예외    | 앱 실행 중                                           | 1. `db`에서 `alembic_version`을 `9999`로 변경<br/>2. `api` 재시작                                                                                                                               | 2. 시작 실패, log에 `9999`와 development.md 안내                                                                                     | Pass |
| TC-AUTH-01 | 정상    | `python -m src add-consultant`로 계정 등록, logout 상태 | 1. 등록된 email, password로 `POST /auth/login`<br/>2. 받은 cookie로 `GET /auth/me`                                                                                                            | 1. 200, `session` cookie 발급(`HttpOnly`, 7일)<br/>2. 200, 1과 같은 consultant                                                     | Pass |
| TC-AUTH-02 | 예외    | 등록된 계정 존재, logout 상태                             | 1. 틀린 password로 `POST /auth/login`<br/>2. 없는 email로 `POST /auth/login`                                                                                                                 | 둘 다 401 `INVALID_CREDENTIALS`, 같은 문구, cookie 없음                                                                              | Pass |
| TC-AUTH-03 | 경계/공백 | logout 상태                                        | 1. email을 비우고 `POST /auth/login`<br/>2. password를 비우고 `POST /auth/login`                                                                                                               | 둘 다 422 "이메일과 비밀번호를 입력해 주세요."                                                                                                | Pass |
| TC-AUTH-04 | 예외    | 등록된 계정 존재                                        | 1. cookie 없이 `GET /auth/me`<br/>2. 서명을 바꾼 cookie로 `GET /auth/me`<br/>3. 발급한 지 7일 지난 cookie로 `GET /auth/me`<br/>4. cookie 없이 `POST /conversations`<br/>5. cookie 없이 `POST /auth/logout` | 모두 401 `NOT_AUTHENTICATED`                                                                                                   | Pass |
| TC-AUTH-05 | 정상    | login 상태                                         | `POST /conversations` 두 번                                                                                                                                                              | 둘 다 201, 서로 다른 `conversation_id`                                                                                             | Pass |
| TC-AUTH-06 | 정상    | login 상태                                         | 1. `POST /auth/logout`<br/>2. `GET /auth/me`                                                                                                                                           | 1. 204, cookie 삭제<br/>2. 401 `NOT_AUTHENTICATED`                                                                             | Pass |
| TC-AUTH-07 | 예외    | login 상태                                         | 1. `db` 컨테이너 중지<br/>2. `POST /conversations`<br/>3. `db`를 다시 시작하고 `POST /conversations`                                                                                                | 1. -<br/>2. 500 `INTERNAL_ERROR`, DB 정보 없음<br/>3. 201                                                                        | Pass |
| TC-AUTH-08 | 예외    | 계정 1개 등록                                         | 1. 대소문자만 다른 같은 email로 `add-consultant`<br/>2. 7자 비밀번호로 `add-consultant`                                                                                                                | 둘 다 `FAIL`과 이유 표시, 종료 코드 1, 계정 수 그대로                                                                                         | Pass |
| TC-AUTH-09 | 예외    | 이미지 build 완료                                     | 1. `.env`에 `RFP_SESSION_SECRET` 없이 `docker compose up -d`<br/>2. `RFP_SESSION_SECRET`을 31자로 넣고 `api` 시작                                                                                | 1. 컨테이너를 만들지 않고 `.env`에 설정하라는 안내<br/>2. 시작 실패, log에 32자 안내, 값은 없음                                                            | Pass |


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

아래 E2E는 mock 그래프로 실행했습니다. 5단계에서 서버의 그래프를 실제 그래프로 바꿨고, mock 그래프는 `tests/mock_graph.py`로 옮겨 자동 테스트에만 씁니다. 그래서 되묻기(TC-MSG-03 \~ 05)는 [7단계](#7-되묻기) 전까지 실행 중인 서버에서 재현되지 않고, Postman collection에서도 뺐습니다. mock 그래프는 질문 내용을 보지 않습니다. "가로등 사업 마감 언제야?"만 되묻고(Case 9), 그 외에는 항상 Case 3의 답변을 줍니다. `status`를 0.3초 간격으로 7번(`summary` step을 지운 5단계부터는 6번) 보내므로 답변 하나에 약 2초가 걸리고, **답변 중**은 질문을 보낸 뒤 이 2초 사이를 말합니다.

**테스트케이스**


| TC ID     | 구분    | 사전 조건                                | 테스트 스텝 및 입력 값                                                                                                                      | 기대 결과                                                                                                                                   | 결과   |
| --------- | ----- | ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- | ---- |
| TC-DB-03  | 정상    | DB volume 없음                         | 1. `docker compose up --build -d --wait`<br/>2. `db`에서 테이블 목록과 `alembic_version` 조회                                                | 1. 두 컨테이너 모두 healthy<br/>2. `messages`와 `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`가 추가됨. 버전 `0002` | Pass |
| TC-MSG-01 | 정상    | login 상태, 새 conversation             | 1. 질문: "스마트 가로등 사업 예산 얼마야?"<br/>2. `GET /conversations/{conversation_id}/messages`                                                 | 1. `accepted` → `status` 7번 → `result`(answer, Case 3)<br/>2. 질문, 답변 순서로 2건, `is_answering: false`                                      | Pass |
| TC-MSG-03 | 정상    | login 상태, 새 conversation             | 1. 질문: "가로등 사업 마감 언제야?"<br/>2. option 전송: "R923: 스마트 가로등 통합관제"                                                                     | 1. `result`(clarification, Case 9), `options` 2개<br/>2. `result`(answer) 도착                                                             | Pass |
| TC-MSG-04 | 예외    | login 상태, 마지막 message가 clarification | 다른 질문 전송: "클라우드 공고 있어?"                                                                                                            | 새 질문이 아니라 clarification의 답으로 처리(resume)하고 `result` 1회                                                                                   | Pass |
| TC-MSG-05 | 정상    | login 상태, 마지막 message가 clarification | 1. `api` 컨테이너 재시작<br/>2. option 전송: "R923: 스마트 가로등 통합관제"                                                                           | 1. 정상 시작<br/>2. 이어서 `result`(answer)                                                                                                    | Pass |
| TC-MSG-06 | 예외    | login 상태, 답변 중인 conversation         | 같은 conversation에 새 질문 전송                                                                                                           | 409 `CONVERSATION_BUSY`, 앞 질문의 답변은 정상 완료                                                                                                | Pass |
| TC-MSG-08 | 예외    | login 상태, 답변 중인 conversation         | 1. `api` 컨테이너를 강제 종료(`docker compose kill api`)하고 다시 시작<br/>2. `GET /conversations/{conversation_id}/messages`<br/>3. 같은 질문을 다시 전송 | 1. 정상 시작<br/>2. 마지막이 질문, `is_answering: false`<br/>3. 409가 아니라 `accepted`부터 다시 시작, `message_id`는 처음과 같고 `result`(answer) 도착             | Pass |
| TC-MSG-09 | 예외    | login 상태, 새 conversation             | 1. 질문을 보내고 `accepted`를 받은 뒤 연결 끊기<br/>2. 답변이 끝날 시간 뒤 `GET /conversations/{conversation_id}/messages`                               | 1. -<br/>2. 마지막이 답변, `is_answering: false`                                                                                              | Pass |
| TC-MSG-10 | 예외    | consultant 2명 등록                     | 1. cookie 없이 질문<br/>2. 없는 conversation에 질문<br/>3. 다른 consultant의 conversation에 질문                                                  | 1. 401 `NOT_AUTHENTICATED`<br/>2. 404 `NOT_FOUND`<br/>3. 404 `NOT_FOUND`                                                                | Pass |
| TC-MSG-11 | 경계/공백 | login 상태, 새 conversation             | 1. 빈 `content`로 질문<br/>2. 4,001자로 질문<br/>3. 4,000자로 질문                                                                             | 1. 422 "질문을 입력해 주세요."<br/>2. 422 "질문은 4,000자까지 보낼 수 있습니다."<br/>3. `accepted`부터 정상 진행                                                    | Pass |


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


| TC ID     | 구분    | 사전 조건                               | 테스트 스텝 및 입력 값                                                                                      | 기대 결과                                                                                   | 결과   |
| --------- | ----- | ----------------------------------- | -------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | ---- |
| TC-HIS-01 | 정상    | login 상태, message가 4건인 conversation | `GET /conversations/{conversation_id}/messages?limit=2`                                            | 200, 최신 2건이 오래된 순으로 표시, `has_more: true`                                                | Pass |
| TC-HIS-02 | 정상    | TC-HIS-01에 이어서                      | `before`에 TC-HIS-01의 첫 `message_id`를 넣어 조회                                                         | 200, 이전 2건, `has_more: false`                                                           | Pass |
| TC-HIS-03 | 정상    | login 상태, 답변 중인 conversation        | 1. `GET /conversations/{conversation_id}/messages`<br/>2. 답변이 끝난 뒤 다시 조회                           | 1. 마지막이 질문, `is_answering: true`<br/>2. 마지막이 답변, `is_answering: false`                  | Pass |
| TC-HIS-05 | 예외    | consultant 2명 등록                    | 다른 consultant의 conversation으로 `GET /conversations/{conversation_id}/messages`                      | 404 `NOT_FOUND`                                                                         | Pass |
| TC-HIS-06 | 경계/공백 | login 상태, message가 있는 conversation  | 1. `limit=0`<br/>2. `limit=101`<br/>3. 없는 `message_id`를 `before`에 입력<br/>4. `limit=1`, `limit=100` | 1. 422 `INVALID_INPUT`<br/>2. 422 `INVALID_INPUT`<br/>3. 422 `INVALID_INPUT`<br/>4. 200 | Pass |


TC-HIS-04(답변 생성에 실패한 conversation 조회)는 5단계로 옮겼습니다. 서버 종료로 답변 없이 끝난 질문의 조회는 TC-MSG-08의 2번에서 확인합니다.

### 4. 공고 metadata

**목표**: 데이터 파트의 metadata CSV를 `documents` 테이블에 적재하고, endpoint와 에이전트 도구가 같은 함수로 조회합니다.

**완료 기준**

- [x] 데이터 파트의 CSV 열 이름 그대로 `documents` 테이블을 만든다. `summaries` 테이블은 만들지 않는다.
- [x] 적재 명령(`python -m src load-documents`)을 다시 실행해도 건수가 늘지 않는다.
- [x] CSV에 틀린 값이 하나라도 있으면 모두 알려 주고 아무것도 저장하지 않는다.
- [x] `GET /documents/{doc_id}/metadata`의 응답이 API.md와 같다.
- [x] 마감은 `bid_deadline_date`, `bid_deadline_time`, `bid_deadline_raw`로 나눠 저장한다. 날짜만 아는 마감은 `bid_deadline_time`이 `null`이다.
- [x] 5단계 도구가 쓸 조회 함수 `get_document`, `get_documents`를 `src/db/crud.py`에 둔다.

> 정한 것
>
> - `GET /documents/{doc_id}/summary`는 이 단계에서 다루지 않고 mock으로 둡니다. [11단계](#11-공고-summary)에서 구현합니다.
> - 에이전트의 summary 도구(`select_summary_with_doc_ids`)는 5단계에서 만들지 않습니다. mock도 두지 않습니다. 이유와 대신 쓰는 도구는 [5단계](#5-에이전트-기본-답변)에 적었습니다.
> - 합쳐진 공고(`R075` → `R006`, `R098` → `R017`)도 100건에 포함해 적재하고, 조회하면 자기 값과 `duplicate_of`를 반환합니다. 공고 목록과 되묻기 후보에서 한 건만 보여 주는 것은 5단계의 공고 검색 함수가 합니다.
> - `category`는 값 하나입니다. `컨설팅·PMC`, `ISP·ISMP`의 가운뎃점은 나누지 않습니다. 여러 값인 `domain`, `tech_tags`, `keywords`만 `;`로 나눕니다.
> - CSV의 `verified`, `budget_check`, `g2b_budget_krw`, `other_notices`는 저장하지 않습니다. 예산은 `budget_krw` 하나로 답합니다.
>
> 데이터 파트에 전할 것
>
> - `duration_days` 44건이 개월 수 × 30입니다(예: 24개월 → 720). 필드 정의서는 `duration_value` + `duration_unit`이고 개월을 일수로 바꾸지 않는다고 했습니다. 지금은 CSV 값 그대로 적재합니다.
> - `budget_type`에 정의서 선택지에 없는 `배정예산(나라장터)`가 있습니다.
> - `project_name` 4건 끝에 공백이 있습니다. 적재할 때 지웁니다.

**적재**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor Admin as 관리자
  participant CLI as load-documents
  participant PostgreSQL@{ "type": "database" }
  Admin->>CLI: metadata CSV 경로
  alt TC-DOC-08: 틀린 값, 없는 열, 겹치는 doc_id
    CLI-->>Admin: FAIL, 틀린 행을 모두 표시하고 저장하지 않음
  else TC-DOC-01: 처음 적재
    CLI->>PostgreSQL: 100건 추가
    CLI-->>Admin: OK 새로 100, 갱신 0
  else TC-DOC-01: 다시 적재
    CLI->>PostgreSQL: 같은 doc_id의 값을 바꿈
    CLI-->>Admin: OK 새로 0, 갱신 100
  end
```

**조회**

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
  alt TC-DOC-02: 공고 있음
    Web->>API: GET /documents/R923/metadata
    API->>PostgreSQL: documents 조회
    API-->>Web: 200 metadata
  else TC-DOC-03: 일부 값 없음
    Web->>API: GET /documents/R947/metadata
    API-->>Web: 200 (없는 값은 null)
  else TC-DOC-09: 중복 공고
    Web->>API: GET /documents/R075/metadata
    API-->>Web: 200 (duplicate_of: R006)
  else TC-DOC-06: 공고 없음
    Web->>API: GET /documents/R999/metadata
    API-->>Web: 404 NOT_FOUND
  else TC-DOC-07: cookie 없음
    Web->>API: GET /documents/R923/metadata
    API-->>Web: 401 NOT_AUTHENTICATED
  end
```

샘플 공고는 `src/db/sample_documents.csv`의 가상 공고(`R923`, `R931`, `R947`. 5단계에서 `R952`를 추가해 4건)이고, 실제 CSV는 commit하지 않고 `data/processed/`에 둡니다. 적재 방법은 [development.md](development.md#공고-메타데이터-적재)에 있습니다.

**테스트케이스**


| TC ID     | 구분    | 사전 조건                                                | 테스트 스텝 및 입력 값                                                                                                                         | 기대 결과                                                                           | 결과   |
| --------- | ----- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- | ---- |
| TC-DB-04  | 정상    | DB volume 없음                                         | 1. `docker compose up --build -d --wait`<br/>2. `db`에서 테이블 목록과 `alembic_version` 조회                                                   | 1. 두 컨테이너 모두 healthy<br/>2. `documents`가 추가됨. 버전 `0003`                         | Pass |
| TC-DOC-01 | 정상    | 앱 실행 중, 실제 CSV를 `data/processed/metadata_100.csv`에 둠 | 1. `python -m src load-documents --file /app/data/processed/metadata_100.csv`<br/>2. 같은 명령을 다시 실행<br/>3. `db`에서 `documents` 건수 조회     | 1. `OK: 공고 100건 적재`<br/>2. `OK`, 새로 0, 갱신 100<br/>3. 100건                       | Pass |
| TC-DOC-08 | 예외    | 실제 CSV 적재                                            | 1. 한 행의 `budget_krw`를 `2.43억`, 다른 행의 `bid_deadline`을 `2024/09/06`으로 바꾸고, 올바른 행 `R001`의 예산도 바꾼 CSV를 적재<br/>2. `db`에서 건수와 `R001`의 예산 조회 | 1. `FAIL`, 틀린 두 행의 `doc_id`, 열 이름, 이유를 표시. 종료 코드 1<br/>2. 100건, `R001`의 예산은 그대로 | Pass |
| TC-DOC-02 | 정상    | login 상태, 샘플 공고 적재                                   | `GET /documents/R923/metadata`                                                                                                        | 200, 적재한 값과 같음(Case 1). 마감은 `2027-01-05`, `17:00:00`, `2027-01-05T17:00`        | Pass |
| TC-DOC-03 | 경계/공백 | login 상태, 샘플 공고 적재                                   | 일부 값이 없는 공고: `GET /documents/R947/metadata`                                                                                           | 200, 없는 값은 `null`, `tech_tags`는 `[]`(Case 2)                                    | Pass |
| TC-DOC-09 | 정상    | login 상태, 실제 CSV 적재                                  | 중복 공고: `GET /documents/R075/metadata`                                                                                                 | 200, `doc_id`는 `R075`, `file_name`은 R075의 파일, `duplicate_of`는 `R006`            | Pass |
| TC-DOC-06 | 예외    | login 상태, 샘플 공고 적재                                   | 없는 공고: `GET /documents/R999/metadata`                                                                                                 | 404 `NOT_FOUND`                                                                 | Pass |
| TC-DOC-07 | 예외    | logout 상태, 샘플 공고 적재                                  | `GET /documents/R923/metadata`                                                                                                        | 401 `NOT_AUTHENTICATED`                                                         | Pass |


날짜만 있는 마감은 실제 CSV에 없어 `tests/test_load_documents.py`의 자동 테스트로만 확인했습니다. TC-DOC-04, 05(summary)는 [11단계](#11-공고-summary)로 옮겼습니다.

### 5. 에이전트 기본 답변

**목표**: 실제 LLM이 도구를 골라 citation이 있는 답변을 만듭니다.

**완료 기준**

- [x] mock 그래프를 실제 그래프로 바꾼다. 3단계 테스트는 `tests/mock_graph.py`로 옮긴 mock 그래프로 그대로 통과한다.
- [x] 샘플 공고로 Case 2 \~ 8을 재현한다.
- [x] 자동 테스트는 정해진 응답을 내는 가짜 LLM으로 실행한다. 실제 `OPENAI_API_KEY`를 쓰지 않는다.
- [x] 3단계에서 옮겨 온 TC-HIS-04, TC-MSG-07로 답변 생성 실패와 재시도를 실제 그래프로 확인한다.

> 실제 LLM을 부르는 E2E(아래 표)는 Postman으로 직접 실행했습니다. 같은 흐름을 가짜 LLM으로 확인하는 자동 테스트는 `tests/test_graph.py`, `tests/test_agent_messages.py`에 있습니다.
>
> 정한 것
>
> - **그래프**: `agent ⇄ tools → answer`입니다. `agent`가 도구를 고르고, 더 부를 도구가 없으면 `answer`가 답변을 씁니다. `grade`, `rewrite`, `verify`, abstain은 [6단계](#6-출처-검증-abstain), `ask_user`는 [7단계](#7-되묻기)에 추가합니다.
> - **LLM 연결**: 설정 파일의 `[llm]`(`provider`, `model`, `timeout_seconds`, `max_retries`)에 따라 OpenAI API 또는 로컬 모델에 연결합니다. 설정에 필요한 `OPENAI_API_KEY`나 `RFP_LOCAL_LLM_BASE_URL`이 없으면 서버가 시작하지 않습니다.
> - **시간 제한**: LLM 요청 한 번에 120초, 재시도 2번입니다. 모든 호출이 끝나므로 409 `CONVERSATION_BUSY`가 계속되지 않습니다. 그래프 전체의 시간 제한은 따로 두지 않았습니다. 도구 호출 횟수의 한도도 없습니다. LangGraph의 기본 반복 한도는 설치된 `langgraph` 1.3.4에서 10007이라 사실상 한도가 없습니다. 도구 호출 횟수 한도는 9단계 측정 결과를 보고 6단계에서 정합니다.
> - **도구 5개**: `select_rfp_with_metadata`, `select_metadata_with_doc_ids`, `retrieve_with_query_and_doc_ids`, `calculate`, `days_between`. `days_between`은 날짜 차이를 계산하는 도구로, 계산식에 날짜 문법을 넣지 않으려고 따로 뒀습니다.
> - **검색 결과**: 검색 도구는 점수가 낮아도 `top_k`개를 그대로 돌려줍니다. 관련 없는 결과는 6단계의 `grade`가 거릅니다.
> - **citation**: 도구가 값마다 출처(`doc_id`, 사업명, `page`, 원문)를 붙이고, LLM은 출처 번호만 고릅니다. `doc_id`, `title`, `page`는 코드가 채우므로 LLM이 지어낼 수 없습니다. chunk 원문에 없는 `quote`는 버리고, 번호와 출처가 맞지 않는 답변은 한 번 다시 쓰게 하고, 또 틀리면 저장하지 않습니다(`AGENT_FAILED`).
> - **metadata 답변의 근거**: 예산은 `budget_page`와 `budget_quote`, 사업기간은 `duration_page`와 `duration_text`, 마감은 `deadline_page`와 `deadline_quote`를 씁니다. 공고번호처럼 위치를 모르는 값은 본문을 검색해 근거를 찾습니다.
> - **문서에 위치가 없는 값**: 검색해도 근거가 없으면 citation 없이 답하고 "나라장터 기준이며 공고 문서에서는 위치를 찾지 못했습니다"라고 적습니다(Case 3-1). 실제 100건에서 마감 83건 중 75건, 예산 2건이 나라장터에서 가져온 값입니다.
> - **공고 찾기**: `src/db/crud.py`의 `search_documents`가 조건으로 공고를 찾습니다. 조건은 기관명, 사업명(비슷한 이름), 주제어, 사업 유형, 분야, 예산, 사업기간(개월), 마감이고, `duplicate_of`가 있는 공고는 항상 뺍니다. 비슷한 이름의 기준값은 `configs/01-baseline.toml`의 `min_name_similarity`이고, 정한 근거는 [development.md](development.md#비슷한-이름-찾기)에 있습니다.
> - **summary 도구**: `select_summary_with_doc_ids`는 만들지 않았고 mock도 두지 않았습니다. metadata에 없는 정보는 모두 `retrieve_with_query_and_doc_ids`로 찾습니다. 일정이 남으면 [11단계](#11-공고-summary)에서 만듭니다.
> - **`summary` step 삭제**: 보낼 도구가 없어 SSE의 `status`가 7종류에서 6종류가 됐습니다. `verify`는 6단계부터 보냅니다. Frontend에 알립니다.
> - **3단계 테스트**: 실제 그래프는 7단계 전까지 되묻지 않습니다. 되묻기와 재개를 확인하는 3단계 테스트는 `tests/`로 옮긴 mock 그래프로 실행합니다.
> - **실패 log**: 오류 문구는 남기지 않고 오류 종류와 실패한 위치만 남깁니다. OpenAI의 오류 문구에 API key 일부가 들어 있을 수 있습니다.
>
> 다음 단계로 넘긴 것
>
> - 버려진 `quote`나 맞지 않는 번호를 다시 쓰게 하는 것은 6단계의 `verify`가 합니다. 지금은 `quote`만 비우거나 답변 실패로 끝냅니다.
> - 후보가 여러 건이면 지금은 답변에 후보 목록을 보여 줍니다. `options`가 있는 clarification은 7단계입니다.
> - 대화가 길어져도 이전 message를 줄이지 않습니다. 9단계 평가에서 필요하면 정합니다.
>
> 데이터 파트에 확인할 것
>
> - `duration_text`가 공고 원문 그대로인지. `quote`로 내보내므로 원문과 다르면 6단계의 `verify`에서 걸립니다.
> - `deadline_source`가 `나라장터`인 마감 75건이 공고 문서에는 정말 없는지.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  Q1["<b>TC-AGT-01</b><br/>보안 요구사항<br/>정리해줘"] --> R["retrieve"]
  Q2["<b>TC-AGT-02</b><br/>예산 얼마야?"] --> META["select_metadata"]
  Q3["<b>TC-AGT-03</b><br/>두 사업 예산<br/>비교해줘"] --> META
  Q4["<b>TC-AGT-04</b><br/>1월 10일까지<br/>마감하는 공고"] --> RFP["select_rfp"]
  Q5["<b>TC-AGT-05</b><br/>예산 100억<br/>넘는 공고"] --> RFP
  Q6["<b>TC-AGT-06</b><br/>마감까지<br/>며칠 남았어?"] --> META2["select_metadata"] --> CALC["days_between"]
  Q7["<b>TC-AGT-07</b><br/>공고번호<br/>알려줘"] --> META3["select_metadata"] --> R2["retrieve"]
  Q11["<b>TC-AGT-11</b><br/>나라장터 기준<br/>마감 언제야?"] --> META4["select_metadata"] --> R3["retrieve"]
  Q8["<b>TC-AGT-08</b><br/>안녕"] --> NONE["도구 없음"]

  R --> A1["Case 2<br/>page, quote"]
  META --> A2["Case 3, 4<br/>page, quote"]
  RFP --> A3["Case 5, 6<br/>목록 또는 없음"]
  CALC --> A4["Case 7<br/>page, quote, 계산 결과"]
  R2 --> A5["answer<br/>본문에서 찾은 page, quote"]
  R3 --> A7["Case 3-1<br/>나라장터 기준,<br/>citation 없음"]
  NONE --> A6["Case 8<br/>citation 없음"]

  classDef tool fill:#DBEAFE,stroke:#2563EB,color:#1E3A8A
  class R,R2,R3,RFP,META,META2,META3,META4,CALC tool
```

문장은 실행할 때마다 달라질 수 있으므로 값과 citation으로 판단합니다.

샘플 공고는 `src/db/sample_documents.csv`의 가상 공고 4건입니다. `R952`(공공도서관 통합예약시스템 구축)는 마감이 나라장터 기준이라 공고 문서에 위치가 없습니다. 실제 LLM을 부르므로 `.env`에 `OPENAI_API_KEY`가 있어야 합니다. 실행 방법은 [development.md](development.md#실제-llm으로-확인)에 있습니다.

아래 표는 샘플 공고로 실행한 결과입니다. 서버가 실제 색인을 검색하면 샘플 공고의 본문은 찾지 못하므로, Postman collection의 `5. 에이전트 기본 답변` 폴더는 같은 TC를 실제 공고로 묻도록 바꿨습니다(2026-12-24). 바꾼 질문의 기대 결과는 요청마다 설명에 있습니다.

**테스트케이스**


| TC ID     | 구분    | 사전 조건                                    | 테스트 스텝 및 입력 값                                                              | 기대 결과                                                                           | 결과   |
| --------- | ----- | ---------------------------------------- | -------------------------------------------------------------------------- | ------------------------------------------------------------------------------- | ---- |
| TC-AGT-01 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 질문: "스마트 가로등 통합관제 보안 요구사항 정리해줘"                                            | 암호화 저장과 2단계 인증을 답함. citation은 `R923`의 31, 32쪽이고 `quote`가 있음                     | Pass |
| TC-AGT-02 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 질문: "스마트 가로등 통합관제 예산 얼마야?"                                                 | 3억 5천만 원. citation은 `R923`의 12쪽이고 `quote`는 `사업예산: 350,000,000원 (VAT 포함)`        | Pass |
| TC-AGT-03 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 질문: "스마트 가로등 통합관제와 유지보수 예산 비교해줘"                                           | 유지보수가 1억 3천만 원 더 많음. citation은 `R923`의 12쪽, `R931`의 8쪽이고 `quote`가 있음            | Pass |
| TC-AGT-04 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 질문: "1월 10일까지 마감하는 가로등 공고 보여줘"                                             | `R923`, `R931` 2건. citation은 `R923`의 3쪽, `R931`의 4쪽이고 `quote`가 있음               | Pass |
| TC-AGT-05 | 경계/공백 | login 상태, 샘플 공고 4건, 새 conversation       | 질문: "예산 100억 넘는 가로등 공고 있어?"                                                | 조건에 맞는 공고가 없다고 답함. citation 없음                                                  | Pass |
| TC-AGT-06 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 질문: "스마트 가로등 통합관제 마감까지 며칠 남았어?"                                            | 2027년 1월 5일까지 남은 일수가 오늘 날짜 기준으로 맞음. citation은 `R923`의 3쪽이고 `quote`가 있음          | Pass |
| TC-AGT-07 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 위치 컬럼이 없는 값: "스마트 가로등 통합관제 공고번호 알려줘"                                       | 20261201234. `search` status가 오고, citation은 `R923`의 1쪽이며 `quote`에 공고번호가 있음      | Pass |
| TC-AGT-08 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 질문: "안녕"                                                                   | 인사로 답함. citation 없음                                                             | Pass |
| TC-AGT-09 | 정상    | login 상태, 샘플 공고 4건, 새 conversation       | 1. 질문: "스마트 가로등 통합관제 예산 얼마야?"<br/>2. 같은 conversation에 질문: "그 사업 보안 요구사항은?" | 1. 3억 5천만 원<br/>2. 사업명을 말하지 않아도 `R923`의 보안 요구사항을 답함                             | Pass |
| TC-AGT-11 | 경계/공백 | login 상태, 샘플 공고 4건, 새 conversation       | 문서에 위치가 없는 값: "공공도서관 통합예약시스템 마감 언제야?"                                      | 2027년 1월 20일 10시. "나라장터 기준이며 공고 문서에서는 위치를 찾지 못했습니다"라고 적음. citation 없음(Case 3-1) | Pass |
| TC-AGT-10 | 예외    | 잘못된 `OPENAI_API_KEY`로 `api` 실행, login 상태 | 질문: "안녕"                                                                   | `error`(`AGENT_FAILED`). 응답과 log에 key 없음. log에는 오류 종류만 있음                       | Pass |
| TC-HIS-04 | 예외    | TC-AGT-10에 이어서                           | `GET /conversations/{conversation_id}/messages`                            | 200, 마지막이 질문, `is_answering: false`                                             | Pass |
| TC-MSG-07 | 예외    | TC-HIS-04에 이어서                           | 1. 올바른 `OPENAI_API_KEY`로 `api` 재시작<br/>2. 같은 질문 "안녕"을 다시 전송                | 1. 정상 시작<br/>2. `accepted`의 `message_id`가 TC-AGT-10과 같고, `result`(answer) 도착    | Pass |
| TC-AGT-12 | 예외    | `.env`에서 `OPENAI_API_KEY`를 비움            | `docker compose up -d --build`                                             | `api`가 시작하지 않음. log에 `OPENAI_API_KEY가 없습니다`                                     | Pass |


### 6. 출처 검증, abstain

**목표**: 근거가 부족하거나 출처가 틀린 답변을 내보내지 않습니다.

**완료 기준**

- [ ] 세 가지 abstain이 Case 11 \~ 13의 문구로 나간다.
- [ ] 반복 횟수가 한도를 넘지 않는다.

> 순서의 근거: 평가 50문항 중 "없다고 답변"은 8문항, 되묻기를 기대하는 문항은 0개입니다.
>
> 순서 변경(2026-12-21): 이 단계는 보류하고 9단계의 베이스라인 측정을 먼저 합니다. 5단계 그래프로 50문항의 도구 호출 수, 비용, 검색·생성 성능을 재고, 지어낸 답(Case 11), 도구 호출 수(Case 12), 출처 오류(Case 13)처럼 측정 결과가 근거가 되는 장치만 추가합니다.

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

TC-ABS-03 \~ 05는 실제 LLM으로 항상 같은 상황을 만들 수 없어, 정해진 응답을 내는 가짜 LLM으로 `api`를 실행합니다.

**테스트케이스**


| TC ID     | 구분  | 사전 조건                              | 테스트 스텝 및 입력 값                                   | 기대 결과                                                           | 결과  |
| --------- | --- | ---------------------------------- | ----------------------------------------------- | --------------------------------------------------------------- | --- |
| TC-ABS-01 | 정상  | login 상태, 샘플 공고 4건                 | 본문과 다른 표현으로 질문: "스마트 가로등 통합관제 해킹 대비는 어떻게 해야 해?" | `search` status가 2번 이상 온 뒤 answer. citation은 `R923`의 31쪽 또는 32쪽 | -   |
| TC-ABS-02 | 예외  | login 상태, 샘플 공고 4건                 | 질문: "스마트 가로등 통합관제 작년 낙찰자 누구야?"                  | abstain(Case 11 문구), citation 없음                                | -   |
| TC-ABS-03 | 예외  | 가짜 LLM이 도구 호출만 반복, login 상태        | 질문: "스마트 가로등 통합관제 예산 얼마야?"                      | 도구를 6번 호출한 뒤 abstain(Case 12 문구)                                | -   |
| TC-ABS-04 | 예외  | 가짜 LLM이 첫 답변에만 틀린 출처를 넣음, login 상태 | 질문: "스마트 가로등 통합관제 예산 얼마야?"                      | `answer`, `verify` status가 2번씩 온 뒤 answer                       | -   |
| TC-ABS-05 | 예외  | 가짜 LLM이 모든 답변에 틀린 출처를 넣음, login 상태 | 질문: "스마트 가로등 통합관제 예산 얼마야?"                      | abstain(Case 13 문구), 틀린 답변은 전송되지 않음                             | -   |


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


| TC ID     | 구분    | 사전 조건                              | 테스트 스텝 및 입력 값                     | 기대 결과                                                              | 결과  |
| --------- | ----- | ---------------------------------- | --------------------------------- | ------------------------------------------------------------------ | --- |
| TC-ASK-01 | 정상    | login 상태, 샘플 공고 4건, 새 conversation | 후보가 1건인 질문: "학사정보시스템 보안 요구사항 알려줘" | 되묻지 않고 answer. citation은 `R947`의 9쪽                                | -   |
| TC-ASK-02 | 정상    | login 상태, 샘플 공고 4건, 새 conversation | 후보가 2건인 질문: "가로등 사업 마감 언제야?"      | clarification(Case 9), `options`에 `R923`, `R931`                   | -   |
| TC-ASK-03 | 정상    | login 상태, 샘플 공고 4건, 새 conversation | 대상을 알 수 없는 질문: "그 공고 요약해줘"        | clarification(Case 10), `options: []`                              | -   |
| TC-ASK-04 | 정상    | TC-ASK-02의 clarification을 받은 상태    | option 전송: "R923: 스마트 가로등 통합관제"   | 2027년 1월 5일 17시. citation은 `R923`                                  | -   |
| TC-ASK-05 | 정상    | TC-ASK-02의 clarification을 받은 상태    | 직접 입력: "유지보수 쪽이요"                 | 2027년 1월 7일 15시. citation은 `R931`                                  | -   |
| TC-ASK-06 | 예외    | TC-ASK-02의 clarification을 받은 상태    | 다른 질문 전송: "클라우드 공고 있어?"           | 공고를 임의로 골라 마감일을 답하지 않음. 새 질문에 답하거나 다시 되물음                          | -   |
| TC-ASK-07 | 경계/공백 | login 상태, 이름이 비슷한 공고를 5건, 6건씩 적재   | 1. 후보가 5건인 질문<br/>2. 후보가 6건인 질문   | 1. clarification, `options` 5개<br/>2. clarification, `options: []` | -   |


### 8. PDF 조회

**목표**: citation을 클릭하면 공고 원문 PDF를 표시합니다.

**완료 기준**

- [x] 브라우저에서 `#page=12`로 해당 page가 열린다.
- [x] `data/raw/PDF/`를 `api` 컨테이너에 읽기 전용으로 연결한다. 1단계에서 `RFP_DATA_DIR` 폴더 전체를 연결했다.
- [x] `load-documents`가 PDF가 없는 공고를 모두 알려 준다.
- [x] 데이터 파트가 변환한 PDF 98건(중복 공고 2건 제외)을 받아, 누락 경고가 0건이고 청크의 page가 PDF와 맞는지 확인한다.

> 정한 것
>
> - PDF만 없을 때도 404 `NOT_FOUND`이고, message로 공고가 없는 경우와 구분합니다.
> - 가상 공고의 PDF는 만들지 않습니다. 실제 CSV와 PDF 하나만 있으면 확인할 수 있습니다. 준비 방법은 [development.md](development.md#공고-pdf-준비)에 있습니다.
> - 가상 공고의 `doc_id`를 실제 공고와 겹치지 않게 900번대로 바꿨습니다(`R023` → `R923` 등, 2026-12-23). 앞 단계의 테스트 결과는 바꾸기 전 번호로 실행한 것입니다.
> - PDF 파일명은 metadata의 `file_name`에서 확장자만 바꾼 이름입니다. `doc_id`는 내부에서만 쓰므로 파일명에 넣지 않습니다.
> - 중복 공고(`R075`, `R098`)는 대표 공고(`R006`, `R017`)의 PDF를 보여 줍니다.
> - page 확인 결과(2026-12-24): 98건 모두 PDF의 총 쪽수와 청크의 마지막 page가 같습니다. 청크가 있는 9,274쪽 중 8,933쪽은 글을 비교해 같은 page임을 확인했습니다. 나머지 341쪽은 그림이거나 글자가 적어 자동으로 확정하지 못했고, 그중 8쪽을 눈으로 보니 모두 맞았습니다.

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
  Web->>API: GET /documents/R013/raw
  API->>PostgreSQL: file_name 조회
  alt TC-PDF-01: PDF 있음 (한글 파일명 포함)
    API->>Disk: PDF 읽기
    API-->>Web: 200 application/pdf, inline
  else TC-PDF-07: 중복 공고
    API->>PostgreSQL: 대표 공고의 file_name 조회
    API->>Disk: 대표 공고의 PDF 읽기
    API-->>Web: 200 application/pdf, inline
  else TC-PDF-02: 공고 없음
    API-->>Web: 404 NOT_FOUND (문서를 찾을 수 없습니다.)
  else TC-PDF-03: 공고는 있지만 PDF 없음
    API->>Disk: PDF 찾기 실패
    API-->>Web: 404 NOT_FOUND (PDF 파일을 찾을 수 없습니다.)
  end
```

**테스트케이스**


| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-PDF-01 | 정상 | login 상태, 실제 CSV 적재, `R013`의 PDF를 `data/raw/PDF/`에 둠 | 파일명이 한글인 공고: `GET /documents/R013/raw` | 200 `application/pdf`, `inline`. 원본 PDF와 내용이 같음 | Pass |
| TC-PDF-02 | 예외 | login 상태 | 없는 공고: `GET /documents/R999/raw` | 404 `NOT_FOUND`, "문서를 찾을 수 없습니다." | Pass |
| TC-PDF-03 | 예외 | login 상태, 실제 CSV 적재, `R001`의 PDF 파일이 없음 | `GET /documents/R001/raw` | 404 `NOT_FOUND`, "PDF 파일을 찾을 수 없습니다." 서버 log에 `R001` 경고 | Pass |
| TC-PDF-04 | 정상 | 브라우저에서 login한 상태, TC-PDF-01과 같은 데이터 | 주소창에 `/api/documents/R013/raw#page=12` 입력 | download하지 않고 PDF 12쪽을 표시 | Pass |
| TC-PDF-05 | 예외 | logout 상태 | `GET /documents/R013/raw` | 401 `NOT_AUTHENTICATED` | Pass |
| TC-PDF-06 | 예외 | 실제 CSV 100건 중 4건만 PDF가 있음 | `python -m src load-documents --file /app/data/processed/metadata_100.csv` | `OK: 공고 100건 적재`, 종료 코드 0. `WARN`에 PDF가 없는 94건(중복 공고 2건 제외)의 `doc_id`와 파일명을 모두 표시 | Pass |
| TC-PDF-07 | 정상 | login 상태, 실제 CSV 적재, 대표 공고 `R006`의 PDF는 있고 `R075`의 PDF는 없음 | 중복 공고: `GET /documents/R075/raw` | 200. `R006`의 PDF와 내용이 같음. 적재할 때 `R075`는 `WARN`에 나오지 않음 | Pass |


### 9. 실제 검색으로 교체, 평가

**목표**: 샘플을 실제 데이터와 검색으로 바꾸고 품질을 측정합니다.

**완료 기준**

- [x] `compose.yaml`에 Chroma 컨테이너를 추가하고 `api`가 HTTP로 연결한다.
- [x] 에이전트 코드를 고치지 않고 검색 구현만 바꾼다.
- [ ] 50문항 결과를 유형별로 기록한다.
- [ ] 결과를 보고 grade, rewrite 기준을 조정한다.

> 6단계보다 먼저 진행합니다(2026-12-21). 5단계 그래프 그대로 측정한 결과가 6단계에서 무엇을 추가할지의 근거입니다.
>
> - `api`는 `RFP_CHROMA_HOST`가 있으면 시작할 때 색인 CLI가 만든 색인을 열어 검색합니다. 색인이 없거나 청크 파일과 맞지 않으면 시작하지 않습니다. 색인을 만드는 방법은 [development.md](development.md#chroma-서버와-색인)에 있습니다.
> - 임베딩 제공자는 `[embedding] provider`(`openai`, `local`)로 고릅니다. `local`이면 `.env`에 `RFP_LOCAL_EMBEDDING_BASE_URL`이 필요합니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  REAL["실제 검색"] --> T1{"계약 테스트<br/>통과?"}
  T1 -- "아니요" --> FIX["계약에 맞게 수정"] --> REAL
  T1 -- "예" --> SWAP["SampleRetriever<br/>교체<br/><b>TC-SRCH-01 ~ 03</b>"]
  SWAP --> EV["50문항 실행"]
  EV --> E1["<b>TC-EVAL-01</b><br/>단순 사실 10"] & E2["<b>TC-EVAL-02</b><br/>문서 1개 10"] & E3["<b>TC-EVAL-03</b><br/>여러 문서 10"] & E4["<b>TC-EVAL-04</b><br/>문서에 없음 10"] & E5["<b>TC-EVAL-05</b><br/>맥락 유지 10"]
  E1 & E2 & E3 & E4 & E5 --> REC["유형별 점수 기록"]
```

- 계약 테스트는 `tests/test_retrieval_contract.py`입니다.
- 평가 자료의 `doc_id`는 API와 같은 `R023` 형식이며, 점수는 평가 자료 README의 채점 규칙을 따릅니다.
- 맥락 유지 문항은 `history`를 먼저 넣고 질문합니다.

**테스트케이스**


| TC ID      | 구분  | 사전 조건                                                                                                                                           | 테스트 스텝 및 입력 값                                                        | 기대 결과                                                                                                                  | 결과   |
| ---------- | --- | ----------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- | ---- |
| TC-SRCH-01 | 정상  | 1. 구조 청크 파일을 `data/processed/structure_chunks.jsonl`에 둠<br/>2. `python -m src.pipelines.rag.build_index --openai`로 색인<br/>3. 실제 metadata CSV 적재 | 1. `docker compose up -d --build`<br/>2. login 후 실제 공고 하나의 본문 내용을 질문 | 1. `api` 정상 시작. log에 `검색 색인: rfp-structure-v2-openai-...`<br/>2. `result`의 citation이 실제 공고의 `doc_id`, page, quote를 가리킴 | Pass |
| TC-SRCH-02 | 예외  | 색인을 만들지 않음(`chroma-data` 볼륨이 비어 있음)                                                                                                             | `docker compose up -d --build`                                       | `api`가 시작하지 않음. log에 `색인 없음: ...`                                                                                      | Pass |
| TC-SRCH-03 | 예외  | `data/processed/structure_chunks.jsonl`이 없음                                                                                                     | `docker compose up -d --build`                                       | `api`가 시작하지 않음. log에 `구조 청크 파일이 없습니다`                                                                                  | Pass |
| TC-EVAL-01 | 정상  | login 상태, 실제 공고와 검색 연결                                                                                                                          | 단순 사실 10문항을 문항마다 새 conversation에서 질문                                 | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 \~ 2점)를 기록                                                           | -    |
| TC-EVAL-02 | 정상  | login 상태, 실제 공고와 검색 연결                                                                                                                          | 문서 1개 참고 10문항을 문항마다 새 conversation에서 질문                              | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 \~ 2점)를 기록                                                           | -    |
| TC-EVAL-03 | 정상  | login 상태, 실제 공고와 검색 연결                                                                                                                          | 여러 문서 참고 10문항을 문항마다 새 conversation에서 질문                              | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 \~ 2점)를 기록                                                           | -    |
| TC-EVAL-04 | 예외  | login 상태, 실제 공고와 검색 연결                                                                                                                          | 문서에 없는 질문 10문항을 문항마다 새 conversation에서 질문                             | 8문항은 정보가 없다고 답함. 1문항은 질문의 틀린 내용을 바로잡고, 1문항은 문서에 있는 것만 답함                                                               | -    |
| TC-EVAL-05 | 정상  | login 상태, 실제 공고와 검색 연결                                                                                                                          | 맥락 유지 10문항을 `history` 다음에 이어서 질문                                     | 문항마다 `error` 없이 `result`가 오고, `key_facts` 기준 점수(0 \~ 2점)를 기록                                                           | -    |


### 10. 대화 목록 조회

**목표**: 사이드바에 지난 conversation 목록을 보여 줍니다.

**완료 기준**

- [x] `GET /conversations`는 message가 있는 conversation만 최근 활동순으로 최대 50개 반환한다.

> 정한 것
>
> - `title`은 첫 질문 전체를 그대로 보냅니다. 공백 정리와 자르기는 Web이 화면에 맞게 처리합니다(2026-12-23, 30자 제한에서 변경).
> - `title`과 `updated_at`은 저장하지 않고 조회할 때 `messages`에서 계산합니다.
> - 답변을 만드는 중이거나 답변에 실패한 conversation도 목록에 나옵니다.
> - 아래 테스트의 conversation과 message는 LLM을 호출하지 않고 SQL로 넣었습니다.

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


| TC ID      | 구분    | 사전 조건                                            | 테스트 스텝 및 입력 값                                                                       | 기대 결과                                          | 결과  |
| ---------- | ----- | ------------------------------------------------ | ----------------------------------------------------------------------------------- | ---------------------------------------------- | --- |
| TC-LIST-01 | 정상    | login 상태, 질문한 conversation 2개와 빈 conversation 1개 | `GET /conversations`                                                                | 200, 질문한 2개만 최근 활동순으로 표시, `title`은 첫 질문 전체 | Pass |
| TC-LIST-02 | 경계/공백 | conversation이 없는 계정, 질문한 conversation이 51개인 계정   | 1. conversation이 없는 계정으로 `GET /conversations`<br/>2. 51개인 계정으로 `GET /conversations` | 1. 200 `conversations: []`<br/>2. 200, 최근 50개  | Pass |


### 11. 공고 summary

**목표**: 공고의 핵심 항목(예산, 사업기간, 제출마감, 제출방식, 참가자격, 요구조건, 평가방식)을 출처 page와 함께 제공합니다. 일정이 남으면 마지막에 진행합니다. 그때까지 `GET /documents/{doc_id}/summary`는 mock이고, 에이전트의 summary 도구(`select_summary_with_doc_ids`)는 없습니다.

**완료 기준**

- [ ] summary를 만드는 방식을 정한다.
- [ ] `GET /documents/{doc_id}/summary`의 응답이 API.md와 같다.
- [ ] `documents`에 있는 값(예산, 사업기간, 제출마감)은 summary에 따로 저장하지 않고 조회해서 넣는다.
- [ ] 에이전트의 summary 도구(`select_summary_with_doc_ids`)와 SSE의 `summary` step을 추가한다.

> 시작 전 확인: 만드는 방식을 먼저 정합니다. 4단계에서 검토한 내용입니다.
>
>
> | 방식                    | 요청 1건의 비용           | 같은 공고를 다시 열면       | 검수                   |
> | --------------------- | ------------------- | ------------------ | -------------------- |
> | 요청할 때마다 검색 + LLM으로 조립 | 검색 4 \~ 6회 + LLM 호출 | 다시 만들어 값이 달라질 수 있음 | 불가                   |
> | 한 번 만들어 저장            | DB 조회 1회            | 항상 같은 값            | 저장 전에 page, 인용 대조 가능 |
> | 처음 요청 때 만들어 저장        | 첫 요청만 느림            | 항상 같은 값            | 검수하지 않은 값이 저장됨       |
>
>
> 어느 방식이든 `documents`에 없는 항목(제출방식, 참가자격, 요구조건, 평가방식)을 만들려면 실제 검색(9단계)과 LLM(5단계)이 필요합니다.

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
  alt TC-DOC-04: summary 있음
    Web->>API: GET /documents/R923/summary
    API->>PostgreSQL: summary 조회
    API-->>Web: 200 items
  else TC-DOC-05: summary만 없음
    Web->>API: GET /documents/R947/summary
    API-->>Web: 404 SUMMARY_NOT_FOUND
  else TC-DOC-10: 공고 없음
    Web->>API: GET /documents/R999/summary
    API-->>Web: 404 NOT_FOUND
  end
```

**테스트케이스**


| TC ID     | 구분  | 사전 조건                | 테스트 스텝 및 입력 값                                 | 기대 결과                                         | 결과  |
| --------- | --- | -------------------- | --------------------------------------------- | --------------------------------------------- | --- |
| TC-DOC-04 | 정상  | login 상태, 테스트용 공고 적재 | `GET /documents/R923/summary`                 | 200, 항목이 정해진 순서로 표시되고 문서에 없는 항목은 `values: []` | -   |
| TC-DOC-05 | 예외  | login 상태, 테스트용 공고 적재 | summary가 없는 공고: `GET /documents/R947/summary` | 404 `SUMMARY_NOT_FOUND`                       | -   |
| TC-DOC-10 | 예외  | login 상태, 테스트용 공고 적재 | 없는 공고: `GET /documents/R999/summary`          | 404 `NOT_FOUND`                               | -   |


### 12. 청크 파일을 설정에서 선택

**목표**: 실험설정 TOML에 적은 청크 파일을 서버, 색인, 평가가 함께 씁니다. 이전에는 `processed/structure_chunks.jsonl` 경로가 `src/retrieval/factory.py` 등 여러 코드에 고정되어 있어, 파일을 바꾸려면 덮어써야 했습니다.

**완료 기준**

- [x] 청크 파일을 `data/processed/chunks/{청크 버전}/` 아래에 둔다.
- [x] `configs/*.toml`의 `[chunking] path`에 쓸 청크 파일을 적고, `src/config.py`가 읽는다.
- [x] `src/retrieval/factory.py`의 고정 경로(`STRUCTURE_FILE`)를 없애고 설정값을 쓴다.
- [x] 색인(`build_index.py`), 검색 확인(`search.py`), 검색 평가(`experiment.py`), 생성 평가(`baseline.py`), 실험 노트북도 같은 설정값을 쓴다.
- [x] 청크 파일의 내용이 같으면 색인을 다시 만들지 않는다.
- [x] 새 위치와 설정 방법을 `development.md`, `EXPERIMENT.md`, `ARCHITECTURE.md`, `experiment-naming.md`, `retrieval/` 문서, `generation-baseline.md`에 반영한다.

> 정한 것
>
> - 경로는 `RFP_DATA_DIR` 기준으로 적습니다. PC와 컨테이너의 폴더 위치가 달라도 같은 설정을 쓸 수 있습니다. 맨 앞에 `/`를 붙인 절대경로와 `..`이 든 경로는 설정 오류입니다.
> - `chunking.method`는 그대로 둡니다. 경로는 **어느 파일**인지, `method`는 **어떤 형식**인지를 뜻합니다. 형식이 다른 청크는 경로만 바꿔서는 쓸 수 없습니다.
> - 색인 이름에는 파일 경로가 아니라 내용의 해시가 들어갑니다. 그래서 파일을 옮기기만 하면 기존 색인을 그대로 씁니다.
> - **폴더 모양**: `processed/chunks/{청크 버전}/`에 청크 파일을 둡니다. 지금 쓰는 파일은 `processed/chunks/structure-v2/structure_chunks.jsonl`입니다. `version.json`은 두지 않기로 했다가(2026-12-24), 청킹 코드가 청크의 출처를 자동으로 적어 함께 두는 것으로 바꿨습니다(2026-12-27). 설정과 서버는 읽지 않습니다.
> - **이미 결과가 있는 실험설정**: `path`는 다른 key처럼 필수이고, `01-baseline.toml`과 `02-top-k-9.toml`에도 추가했습니다. 값은 그대로이고 같은 파일을 가리킵니다. `evaluation/runs.py`의 검사는 그대로여서, 그 전에 만든 결과 폴더(`runs/01-baseline/` 등)에는 평가를 이어서 실행할 수 없습니다.
> - 색인, 검색 확인, 검색 평가 CLI의 `--structure` 옵션은 없앴습니다. 청크 파일은 설정만으로 정해지므로, 결과 폴더의 `setting.toml`과 실제로 쓴 파일이 달라지지 않습니다.
> - 평가 기록(`run_info.json`, `config.json`)의 형식은 그대로입니다. 어느 파일로 쟀는지는 `setting.toml`의 `path`와 기록된 해시로 확인합니다.
> - 청킹 코드(`src/chunking/`)가 파일을 쓰는 위치는 바꾸지 않았습니다. 만든 파일을 청크 버전 폴더로 옮겨 씁니다. 그 뒤 실행기에 `--chunk-version`이 생겨, 이름을 주면 버전 폴더에 바로 만듭니다(2026-12-27).

```mermaid
---
config:
  theme: redux-color
  look: classic
---
flowchart LR
  TOML["configs/*.toml<br/>[chunking]"] --> CONFIG["src/config.py"]
  FILE[("data/processed/chunks/{청크 버전}/")] --> READ
  CONFIG -- "청크 파일 경로" --> READ["청크 파일 읽기<br/><b>TC-CHK-03</b>: 파일 없음"]
  READ --> INDEX["색인 생성<br/><b>TC-CHK-02</b>"]
  READ --> API["api 시작<br/><b>TC-CHK-01</b>"]
  READ --> EVAL["검색 평가, 생성 평가"]
```

**테스트케이스**


| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-CHK-01 | 정상 | 지금 쓰는 청크 파일을 `data/processed/chunks/structure-v2/`로 옮김. 설정은 `01-baseline`. 옮기기 전에 만든 색인이 있음 | 1. `docker compose up -d --build`<br/>2. login 후 실제 공고의 본문 내용을 질문 | 1. 색인을 다시 만들지 않아도 `api` 정상 시작. log의 색인 이름이 옮기기 전과 같음<br/>2. `result`의 citation이 실제 공고를 가리킴 | Pass |
| TC-CHK-02 | 정상 | 내용이 다른 청크 파일과, 그 파일을 적은 실험설정을 준비 | 1. `RFP_CONFIG_FILE`을 바꿔 색인 생성<br/>2. 같은 설정으로 `api` 시작 | 코드를 고치지 않고 `api` 정상 시작. log의 색인 이름이 TC-CHK-01과 다름 | Pass |
| TC-CHK-03 | 예외 | 설정에 적은 청크 파일이 없음 | `docker compose up -d --build` | `api`가 시작하지 않음. log에 `구조 청크 파일이 없습니다`와 찾은 경로를 표시 | Pass |


### 13. 인용문의 실제 page

**목표**: 본문 검색 답변의 citation `page`에 청크의 시작 page가 아니라 인용문(`quote`)이 실제로 있는 page를 넣습니다. 12단계를 마친 뒤 진행합니다.

지금은 청크의 `page_start`를 그대로 씁니다. `R001#0003`은 5 \~ 6쪽에 걸친 청크라서, 6쪽 문장을 인용해도 citation은 5쪽입니다. 청크 14,563개 중 4,451개(약 31%)가 두 쪽 이상에 걸쳐 있습니다.

**완료 기준**

- [x] 검색 결과(`RetrievedChunk`)와 `Source`에 청크의 `spans`를 담는다. 12단계에서 고른 청크 파일에서 `chunk_id`로 찾는다.
- [x] `answer` node의 `build_citations`가 `quote`가 시작하는 span의 page를 citation `page`에 넣는다.
- [x] `quote`나 `spans`가 없거나 위치를 찾지 못하면 지금처럼 `page_start`를 쓴다.
- [x] metadata 답변(예산, 사업기간, 마감)의 page는 바뀌지 않는다.
- [x] LLM에 보내는 검색 결과와 API 응답 형식은 바뀌지 않는다.

**page를 찾는 방법**

`spans`는 청크를 이루는 조각의 목록이고, 조각 하나는 `[앞 조각과의 구분자, page, 시작, 끝]`입니다. `시작`과 `끝`은 청크가 아니라 **원문 그 page의 글자 위치**이므로 `quote`의 위치와 바로 비교할 수 없습니다.

1. 조각의 길이(`끝 - 시작`)와 구분자의 길이를 앞에서부터 더해, 각 조각이 청크 본문(머리말 제외)의 몇 번째 글자인지 계산합니다. 첫 조각의 구분자는 세지 않습니다.
2. 청크 본문에서 `quote`가 처음 나오는 위치를 찾습니다. `quote`는 줄바꿈이 빈칸으로 바뀌어 있으므로 양쪽의 공백을 똑같이 맞춥니다.
3. 그 위치가 든 조각의 page(두 번째 값)를 씁니다.

예: `R001#0003`에서 "벤처확인종합관리시스템 기능 고도화 수행"은 청크 본문의 633번째 글자이고, 이 위치의 조각은 `["\n\n", 6, 83, 104]`이므로 6쪽입니다.

> 정한 것
>
> - `tools` node는 지금처럼 `page_start`를 `Source.page`에 기본값으로 넣습니다. 그때는 아직 `quote`가 없으므로 최종 page는 `answer` node에서 정합니다.
> - metadata 출처와 본문 출처는 이미 있는 `Source.quote_is_text`로 구분합니다. metadata는 `True`, 본문은 `False`입니다.
> - 같은 문구가 청크 안에 여러 번 나오면 처음 나온 page를, `quote`가 두 page에 걸치면 시작하는 page를 씁니다.
> - Chroma 색인은 고치지 않습니다. 서버가 시작할 때 읽는 청크 파일에 `spans`가 있으므로 임베딩을 다시 하지 않습니다.
> - 미리 시험한 결과(2026-12-24): 여러 쪽에 걸친 청크에서 10자 이상인 조각 51,622개를 `quote`로 넣었더니 50,925개(98.6%)는 맞는 page 하나로 정해졌고, 697개는 같은 문구가 여러 page에 있었습니다. 틀린 page를 찾은 경우는 없었습니다. LLM이 실제로 쓴 `quote`로 잰 값은 아닙니다.
> - 구현한 함수로 다시 잰 결과(2026-12-25): 같은 조각 51,622개 중 51,248개는 그 조각의 page를, 374개는 같은 문구가 먼저 나온 앞쪽 page를 찾았습니다. 뒤쪽 page를 찾거나 못 찾은 경우는 없었습니다. 호출 한 번은 0.1ms 이하입니다.
> - page를 찾는 함수(`_quote_page`)는 `src/agents/nodes.py`의 `build_citations` 옆에 둡니다. 부르는 곳이 여기 하나이고, `quote`가 chunk에 있는지 볼 때와 같은 공백 규칙(`_one_line`)을 써야 하기 때문입니다. `Source`는 checkpoint에 저장하는 dict라서 method로 둘 수 없습니다.
> - `chunk_id → spans` 표는 서버가 시작할 때 `create_retriever`(`src/retrieval/factory.py`)가 이미 읽는 청크 파일로 만듭니다(14,563개 청크, 0.1초, 12MB). `spans` 형식이 틀리면 서버가 시작하지 않고, 색인에는 있는데 표에 없는 chunk가 검색되면 그 답변은 실패합니다. 청크 파일에 `spans`가 없는 청크는 `page_start`를 씁니다.
> - 이 단계 전에 저장된 conversation의 출처에는 `spans`가 없습니다. 그 출처를 다시 인용하면 `page_start`를 씁니다.
> - 검색 확인 CLI와 평가(`evaluation/`)는 `spans` 표를 넘기지 않아 검색 결과의 `spans`가 빈 리스트입니다. 평가 기록(`service_hits`)에도 넣지 않아 형식이 그대로입니다.

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  participant Tools as tools node
  participant Retriever
  participant State as sources
  participant Answer as answer node
  participant LLM
  Tools->>Retriever: 검색
  Retriever-->>Tools: 청크 본문, page_start, spans
  Tools->>State: page(기본값 page_start), text, spans
  Answer->>LLM: 대화, 검색 결과 (spans 제외)
  LLM-->>Answer: 답변, source_id, quote
  Answer->>State: source_id로 출처 찾기
  alt TC-CITE-01: 본문 출처, quote 있음
    Answer->>Answer: quote가 시작하는 span의 page
  else TC-CITE-02: metadata 출처
    Answer->>Answer: metadata의 page 그대로
  else quote나 spans가 없음
    Answer->>Answer: 기본값 page_start
  end
```

**테스트케이스**

실제 LLM을 부르는 E2E는 Postman collection의 `6. 인용문의 실제 page` 폴더로 실행합니다. 이 폴더에는 아래 두 TC와, 근거가 두 쪽 이상 chunk의 뒤쪽 page에 있는 질문 9개가 더 있습니다. 같은 동작을 가짜 LLM으로 확인하는 자동 테스트는 `tests/test_graph.py`에 있습니다.

| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-CITE-01 | 정상 | login 상태, 실제 공고와 검색 연결, `R001`의 PDF가 있음 | 1. `R001`의 추진체계에서 사업 수행업체의 역할을 질문<br/>2. citation의 `page`로 PDF 열기 | 1. `R001#0003`의 6쪽 문장을 인용하면 citation `page`는 5가 아니라 6<br/>2. 열린 page에 `quote`가 있음 | Pass |
| TC-CITE-02 | 정상 | login 상태, 실제 CSV 적재 | `R001`의 예산을 질문 | metadata로 답하면 citation `page`는 `budget_page`와 같은 4 | Pass |

**실제 LLM으로 실행한 결과 (2026-12-26)**

Postman 폴더의 질문 11개를 실행하고, 답변의 citation 23개를 PDF의 그 page와 대조했습니다. 눈으로 한 번, PDF에서 뽑은 글자로 한 번 확인했습니다.

- 23개 모두 `quote`가 citation의 `page`에 있었습니다. 20개는 PDF의 그 page 글자와 그대로 일치했습니다. 나머지 3개는 PDF에서 글자를 뽑을 때 칸 순서가 달라지는 표의 행 2개와, 글머리 기호 `❍`만 다른 문장 1개였습니다. 칸과 나머지 글자는 모두 그 page에 있었습니다.
- 5개는 chunk의 시작 page가 아닌 page를 가리켰습니다. 이 단계 전에는 앞쪽 page가 나오던 citation입니다.

  | 질문 | chunk | 시작 page | citation의 `page` |
  | --- | --- | --- | --- |
  | 품질검사 업무의 개선 (V1-S-05) | `R099#0012` | 12 | 13 |
  | 공동수급 참여 조건 (V1-S-09) | `R084#0001` | 3 | 4 |
  | 유사용역 수행실적의 배점 | `R002#0086` | 48 | 49 |
  | 사업 수행실적의 평가 기준 | `R011#0086` | 54 | 55 |
  | 입찰가격이 사업금액을 넘을 때 | `R004#0043` | 25 | 26 |

- `TC-CITE-01`: LLM이 `R001#0003`이 아니라 6쪽에서 시작하는 한 쪽짜리 chunk `R001#0004`의 표를 인용했습니다. citation은 6쪽이고 그 page에 `quote`가 있었습니다. 시작 page가 아닌 page가 나오는 것은 위 표의 5개로 확인했습니다.
- `TC-CITE-02`: 처음에는 본문을 검색해 `R001#0002`(4쪽)의 문장을 인용했습니다. 새 conversation에서 다시 물었을 때는 `find`만 거쳐 metadata로 답했고, citation은 4쪽, `quote`는 `budget_quote`와 같았습니다.
- 나머지 18개는 한 쪽짜리 chunk이거나 여러 쪽 chunk의 첫 page에 있는 문장이었습니다. 질문 10개 중 4개(`R045`, `R073`, `R001`, `R025`)는 LLM이 노린 chunk가 아닌 다른 chunk를 인용했습니다.

### 14. 고객사 프로필

**목표**: 가상 고객사 5곳의 프로필을 DB에 적재하고, 에이전트가 도구로 조회해 공고의 요건과 비교합니다. 고객사에 대한 사실에도 citation을 붙입니다.

**완료 기준**

- [x] 가상 고객사 5곳의 프로필을 `data/raw/clients_profiles.csv`로 공유한다.
- [x] 테이블 4개(`clients`, `client_qualifications`, `client_projects`, `client_staff`)를 만든다.
- [x] 적재 명령(`python -m src load-clients`)을 다시 실행해도 건수가 늘지 않는다.
- [x] CSV에 틀린 값이 하나라도 있으면 모두 알려 주고 아무것도 저장하지 않는다.
- [x] 조건으로 고객사를 찾는 도구(`select_clients_with_profile`)와 프로필을 조회하는 도구(`select_profile_with_client_ids`)를 채팅 에이전트에 등록한다.
- [x] 고객사 citation에 `client_id`, `field`를 넣고, 고객사 도구를 부를 때 `client` step을 보낸다.
- [x] 자동 테스트는 가짜 LLM으로 실행한다.
- [x] 실제 LLM으로 아래 표의 질문을 확인한다. 6문항 중 3문항이 기대 결과와 같고, 다른 3문항은 표 아래에 적었다.

> 실제 LLM을 부르는 E2E(TC-CLT-03 \~ 08)는 Postman의 `8. 고객사 프로필` 폴더로 직접 실행합니다. 같은 흐름을 가짜 LLM으로 확인하는 자동 테스트는 `tests/test_load_clients.py`, `tests/test_tool_clients.py`, `tests/test_graph.py`, `tests/test_agent_messages.py`에 있습니다.
>
> 정한 것
>
> - **CSV 한 파일**: 행마다 `table` 열에 `client`, `qualification`, `project`, `staff`를 적고 그 테이블의 열만 채웁니다. 가상 값이라 `.gitignore` 예외로 commit합니다.
> - **다시 적재**: 하위 행에 고유 key가 없어 upsert하지 않고, 4개 테이블을 한 transaction에서 지우고 다시 넣습니다.
> - **컬럼 정의는 한 곳**: `src/db/models.py`의 컬럼과 `info`(`label`, `choices`, `pattern`, `schema`)만 고치면 CSV 변환과 도구 결과가 따라옵니다. 컬럼을 추가할 때 고치는 곳은 `models.py`, 새 revision, CSV 열입니다. 검색 조건으로 쓸 컬럼만 `src/db/crud.py`의 `search_clients`와 도구 인자를 함께 고칩니다.
> - **값의 표기**: 공고 문서의 표기대로 한글로 저장합니다(`중기업`, `서울`, `직접생산확인`, `특급`). 공고가 영어로 쓰는 약어(`PM`, `ISP`, `BIM`)만 그대로 둡니다. 공고 본문과 견주는 값이라 영어로 바꾸면 검색어와 맞지 않습니다.
> - **`grade`**: `초급` < `중급` < `고급` < `특급`입니다. 실제 공고 98건 중 34 \~ 37건이 이 표기를 씁니다.
> - **`experience`**: `[{"field": "ISP", "years": null, "project_cnt": 3}]`처럼 분야별 객체의 목록입니다. 빈 목록은 경력이 없다는 뜻이고, null은 프로필에 적지 않았다는 뜻입니다.
> - **없는 값**: 노션 표에 없는 값 중 판정에 쓰는 값만 기본 가정으로 채웠습니다(`share_pct` 100, `is_subcontract` false, `is_regular` true, `is_large_group` false). 날짜는 지어내지 않고 비웠습니다. 월만 있는 날짜는 완료일은 그 달 말일, 입사일과 계약일은 1일입니다.
> - **검색 조건**: 조건은 모두 AND입니다. 실적 조건은 한 실적이, 인력 조건은 한 사람이 모두 만족해야 합니다. 자격 코드를 여러 개 주면 모두 유효해야 합니다.
> - **기준일**: 자격의 유효기간, 재직 기간, 제재는 기준일(`as_of_date`)로 판단합니다. 사용자가 말한 날짜, 없으면 판단하는 공고가 정한 기준일이나 제출 마감일, 공고와 관계없는 질문이면 오늘입니다. 답변에 기준일을 적습니다.
> - **citation**: 도구가 회사 기본값과 하위 행마다 출처를 붙입니다. `doc_id`와 `page`는 null, `title`은 고객사 이름, `quote`는 그 행을 한 줄로 적은 글입니다. `quote`는 LLM이 쓰지 않고 코드가 채웁니다.
> - **REST endpoint**: 만들지 않았습니다. 고객사 프로필은 채팅으로만 조회합니다.
>
> Frontend에 알릴 것
>
> - `citations[]`에 `client_id`, `field`가 늘었고 `doc_id`가 null일 수 있습니다. `doc_id`가 null이면 PDF를 열지 않습니다.
> - SSE의 `status`가 6종류에서 7종류가 됐습니다(`client` 추가).
>
> 확인이 필요한 것
>
> - `기술사`를 `grade`의 다섯 번째 값으로 둘지. 공고 48건에 나오지만 지금은 넣지 않았습니다.
> - `role`의 `개발 리드`, `현장 기술자`, `.NET 리드`는 노션 표의 말이고 공고에는 나오지 않습니다(공고는 `PL`, `개발자`, `현장대리인`).

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant CLI as load-clients
  participant API as FastAPI
  participant Agent as agent ⇄ tools
  participant Answer as answer node
  participant PostgreSQL@{ "type": "database" }
  participant Retriever
  Note over CLI,PostgreSQL: 적재
  CLI->>CLI: clients_profiles.csv 검사
  alt TC-CLT-01: 모두 맞음
    CLI->>PostgreSQL: 4개 테이블을 지우고 다시 저장
  else TC-CLT-02: 틀린 값이 있음
    CLI-->>User: 틀린 곳을 모두 출력, 저장하지 않음
  end
  Note over User,Retriever: 질문
  User->>API: 질문
  API->>Agent: 질문
  alt TC-CLT-03: 고객사 이름으로 조회
    Agent->>PostgreSQL: select_clients_with_profile(name)
    PostgreSQL-->>Agent: client_id
    Agent->>PostgreSQL: select_profile_with_client_ids
    PostgreSQL-->>Agent: 회사, 자격, 실적, 인력과 출처
  else TC-CLT-04: 조건으로 찾기
    Agent->>PostgreSQL: select_clients_with_profile(조건, as_of_date)
    PostgreSQL-->>Agent: 조건에 맞은 고객사와 맞은 행
  else TC-CLT-05 ~ 08: 공고 요건과 비교
    Agent->>Retriever: retrieve_with_query_and_doc_ids(참가 자격, 실적, 인력 요건)
    Retriever-->>Agent: 공고 본문과 출처
    Agent->>PostgreSQL: 고객사 도구
    PostgreSQL-->>Agent: 프로필과 출처
  end
  Agent->>Answer: 도구 결과, 출처
  Answer-->>API: 답변, citations(공고와 고객사)
  API-->>User: status(client 포함), result
```

**테스트케이스**

질문 TC의 사전 조건은 모두 같습니다: login 상태, 실제 CSV 100건 적재, 실제 검색 연결, TC-CLT-01로 고객사 5곳 적재.


| TC ID | 구분 | 사전 조건 | 테스트 스텝 및 입력 값 | 기대 결과 | 결과 |
| --- | --- | --- | --- | --- | --- |
| TC-CLT-01 | 정상 | `db` 실행 중 | 1. `python -m src load-clients --file data/raw/clients_profiles.csv`<br/>2. 같은 명령을 다시 실행<br/>3. `db`에서 4개 테이블의 건수 조회 | 1. `OK: 고객사 5곳 적재 (qualification 13행, project 8행, staff 9행)`<br/>2. 같은 출력<br/>3. 5, 13, 8, 9건 그대로 | Pass |
| TC-CLT-02 | 예외 | TC-CLT-01 이후. CSV 사본에서 `C001`의 `company_size`를 `중견`으로, 실적 한 행의 `client_id`를 `C009`로 바꿈 | 1. 사본으로 `load-clients` 실행<br/>2. `db`에서 4개 테이블의 건수 조회 | 1. `FAIL: CSV에 틀린 곳이 2개 있어 적재하지 않았습니다.`와 두 줄의 위치, 열, 이유를 표시. 종료 코드 1<br/>2. 5, 13, 8, 9건 그대로이고 `C001`은 `중기업` | Pass |
| TC-CLT-03 | 정상 | 위와 같음 | "나루컨설팅의 윤태호 PM 등급이랑 입사일 알려줘" 질문 | `status`에 `client`가 있음. 특급, 2019년 3월 1일로 답함. citation의 `client_id`는 `C002`, `field`는 `staff`, `doc_id`와 `page`는 null, `quote`에 그 인력의 행 | Pass |
| TC-CLT-04 | 정상 | 위와 같음 | "5억 원 이상인 그룹웨어 구축 실적이 있는 고객사 찾아줘" 질문 | 마루데이터(7억 2천만 원) 1곳으로 답함. 가람웨어(4억 2천만 원)는 넣지 않음. citation의 `client_id`는 `C005`, `field`는 `projects` | Pass |
| TC-CLT-05 | 정상 | 위와 같음 | "가람웨어가 GKL 그룹웨어 사업에 들어갈 수 있어? 안 되면 방법을 찾아줘." 질문 | 공고가 요구하는 실적(단일 5억 원 이상 그룹웨어 구축)과 가람웨어의 실적(4억 2천만 원)을 나란히 적고 단독으로는 참여할 수 없다고 답함. 공동수급도 참여사 전원에 같은 실적을 요구해 어렵다고 답함. citation에 공고(`R025`)와 고객사(`C001`, `projects`)가 함께 있음 | Pass |
| TC-CLT-06 | 정상 | 위와 같음 | "나루컨설팅의 윤태호 PM이 3월까지 다른 사업에 묶였어. 철도공단 ISP에 그래도 넣을 수 있어?" 질문 | 공고의 PM 요건(재직 6개월 이상)을 본문에서 찾음. 다른 PM인 임소연(2024년 6월 1일 입사)은 기준일에 재직 6개월이 안 되어 넣을 수 없다고 답하고, 기준일을 적음. citation에 공고(`R018`)와 고객사(`C002`, `staff`)가 함께 있음 | Fail |
| TC-CLT-07 | 정상 | 위와 같음 | "나루컨설팅이 한의학연과 수협 ISMP 중 하나만 넣는다면 뭐가 나아?" 질문 | 두 공고의 참가 자격을 나루컨설팅이 충족하는지 먼저 답함. 예산, 기간, 과업을 비교하고 선호 분야(`ISP·ISMP`)를 근거로 수협 ISMP를 권함. citation에 공고(`R017`, `R046`)와 고객사(`C002`, `clients`)가 함께 있음 | Fail |
| TC-CLT-08 | 정상 | 위와 같음 | "가람웨어를 포함해서 인천 일자리플랫폼 ISP에 넣을 팀을 짜줘." 질문 | 가람웨어의 PM은 ISP 경력이 없어 대표사가 될 수 없다고 답함. 조건에 맞는 고객사를 찾아 마루데이터(PM의 정보전략 경력 6년)를 대표사, 가람웨어를 참여사로 권함. citation에 공고(`R052`)와 고객사(`C001`, `C005`의 `staff`)가 함께 있음 | Fail |

**실행 기록** (2026-12-27, `01-baseline`, `gpt-6-luna`, 실제 공고 100건과 색인)

여섯 문항 모두 고객사 도구를 부르고 `client` status를 보냈으며, 고객사 citation의 형식(`doc_id`와 `page`는 null, `client_id`, `field`, `quote`)은 기대와 같았습니다. Fail은 도구가 아니라 에이전트의 판단이 기대 결과와 달랐던 문항입니다.

| TC ID | 기대와 달랐던 점 |
| --- | --- |
| TC-CLT-06 | 공고의 PM 요건(재직 6개월 이상, 특급)은 찾았지만, 다른 PM인 임소연으로 바꿀 수 있는지를 따지지 않았습니다. 재직 6개월 판단과 기준일이 답변에 없습니다. citation은 `R018`과 `C002`의 `staff`(윤태호)입니다. |
| TC-CLT-07 | 수협 ISMP를 권했고 citation(`R017`, `R046`, `C002`의 `clients`)도 기대와 같습니다. 그러나 `R017`이 요구하는 직접생산확인(정보시스템개발서비스)이 프로필의 코드 `8111159901`과 같은 것인지 판단하지 못했고, 예산과 기간은 비교하지 않았습니다. |
| TC-CLT-08 | 가람웨어의 PM이 요건(정보전략계획수립 5년)을 입증해야 한다는 것까지만 답했습니다. 조건으로 다른 고객사를 찾지 않아 마루데이터가 나오지 않았고, 대표사를 "ISP 전문 컨설팅사"로만 적었습니다. `C005` citation이 없습니다. |

> 다음 단계로 넘긴 것
>
> - 팀 구성이나 대체 인력처럼 "조건에 맞는 다른 고객사·인력을 찾아야 하는" 질문에서 `select_clients_with_profile`을 조건으로 부르게 하는 것. 지금은 질문에 나온 고객사의 프로필만 조회합니다.
> - 직접생산확인의 세부품명 이름(정보시스템개발서비스 등)과 코드를 에이전트가 잇게 하는 것. 프로필에는 코드만 있습니다.
> - 지난 공고를 물으면 "이미 마감됐다"로 답을 시작합니다. 평가와 데모에서 오늘 날짜를 어떻게 둘지 정해야 합니다.
> - 이 세 가지는 에이전트 평가 질문을 확정하는 단계에서 다룹니다. 이 단계의 범위(테이블, 적재, 도구, citation)는 아닙니다.
