# RFP Insight API Contract

Draft v6 · 2026-12-19 · 예시의 공고와 계정은 모두 가상입니다.

## 공통 규칙

### Endpoint 목록

| # | Endpoint | 용도 | 구현 |
| --- | --- | --- | --- |
| 1 | [GET /health](#1-get-health) | server 상태 확인 | M2 |
| 2 | [POST /auth/login](#2-post-authlogin) | login | M2 |
| 3 | [POST /auth/logout](#3-post-authlogout) | logout | M2 |
| 4 | [GET /auth/me](#4-get-authme) | login한 consultant 조회 | M2 |
| 5 | [POST /conversations](#5-post-conversations) | conversation 생성 | M2 |
| 6 | [POST /conversations/{conversation_id}/messages](#6-post-conversationsconversation_idmessages) | 질문 전송 (SSE) | M2 |
| 7 | [GET /documents/{doc_id}/raw](#7-get-documentsdoc_idraw) | PDF 조회 | M2 |
| 8 | [GET /conversations](#8-get-conversations) | conversation 목록 | M3 |
| 9 | [GET /conversations/{conversation_id}/messages](#9-get-conversationsconversation_idmessages) | 지난 message 조회 | M2 |
| 10 | [GET /documents/{doc_id}/metadata](#10-get-documentsdoc_idmetadata) | 공고 metadata | M2 |
| 11 | [GET /documents/{doc_id}/summary](#11-get-documentsdoc_idsummary) | 공고 summary | M2 |

### 형식

| 항목 | 규칙 | 예시 |
| --- | --- | --- |
| Base path | `/api` | `GET /api/health` |
| Local port | 8080 | `http://localhost:8080/api/health` |
| 인증 | `session` cookie. `/health`, `/auth/login` 외 모두 필수 | `Cookie: session=...` |
| JSON key | snake_case | `message_id` |
| 시각 | ISO 8601, KST | `2026-12-19T10:00:05+09:00` |
| 날짜 | 시각을 모르는 값. `YYYY-MM-DD` | `2026-12-01` |
| 시각만 | 날짜와 따로 주는 값. `HH:MM:SS`, KST | `17:00:00` |
| 금액 | 원 단위 Integer | `350000000` |
| SSE | `data`는 한 줄 JSON. `:`로 시작하는 줄은 연결 유지용이므로 무시 | `data: {"step": "search", ...}`, `: ping` |

### Error

성공 응답은 data만, 실패 응답은 항상 아래 형식입니다. `message`는 화면에 그대로 표시할 수 있습니다. 

FastAPI의 기본 error 형식(`{"detail": ...}`)은 쓰지 않습니다. `RequestValidationError`, `HTTPException`, 처리되지 않은 exception의 handler를 모두 위 형식으로 바꿉니다.

```json
{
  "code": "NOT_FOUND",
  "message": "요청한 대상을 찾을 수 없습니다."
}
```

| HTTP | code | 발생 조건 |
| --- | --- | --- |
| 401 | `NOT_AUTHENTICATED` | cookie가 없거나 만료됨 |
| 401 | `INVALID_CREDENTIALS` | email 또는 password가 틀림 |
| 404 | `NOT_FOUND` | 대상이 없거나 다른 consultant의 conversation임 |
| 404 | `SUMMARY_NOT_FOUND` | 공고는 있지만 summary가 아직 없음 |
| 409 | `CONVERSATION_BUSY` | 같은 conversation의 앞 질문을 처리 중. connection이 끊겨도 run이 끝나야 풀림 |
| 422 | `INVALID_INPUT` | 입력값 검증 실패 |
| 500 | `INTERNAL_ERROR` | server 내부 오류 |
| SSE | `AGENT_FAILED` | stream 시작 후 답변 생성 실패 |



모든 endpoint에서 발생할 수 있는 error는 아래 2가지이며, 이후 endpoint별 Case에서는 생략합니다. 다만 401을 받았을 때 화면 처리가 다른 3번([POST /auth/logout](#3-post-authlogout)), 4번([GET /auth/me](#4-get-authme))과 모든 경우를 적는 6번([POST /conversations/{conversation_id}/messages](#6-post-conversationsconversation_idmessages))에는 적습니다.

**401 Unauthorized** (`/health`, `/auth/login` 제외)

```json
{
  "code": "NOT_AUTHENTICATED",
  "message": "로그인이 필요합니다."
}
```

**500 Internal Server Error**

```json
{
  "code": "INTERNAL_ERROR",
  "message": "서버에 문제가 생겼습니다. 잠시 뒤 다시 시도해 주세요."
}
```

---

## 1. GET /health

### Description

server가 실행 중인지 확인합니다.

### Request Header

없음

### Request Body

없음

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| status | 항상 `ok` | String | ❌ | ok |

**Case 1: 성공 (200 OK)**

```json
{
  "status": "ok"
}
```

**Case 2: server 내부 오류 (500 Internal Server Error)**

```json
{
  "code": "INTERNAL_ERROR",
  "message": "서버에 문제가 생겼습니다. 잠시 뒤 다시 시도해 주세요."
}
```

### Sequence Diagram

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
  Web->>API: GET /health
  alt 정상
    API-->>Web: 200 OK
  else server 내부 오류
    API-->>Web: 500 INTERNAL_ERROR
  else server가 꺼짐
    API--xWeb: 응답 없음 또는 502 (JSON 없음)
  end
```

---

## 2. POST /auth/login

### Description

미리 등록된 consultant 계정으로 login하고 `session` cookie를 발급합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Content-Type | String | O | `application/json` |

### Request Body

```json
{
  "email": "consultant1@example.com",
  "password": "demo-password"
}
```

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| consultant_id | consultant 식별자 | Integer | ❌ | 1 |
| name | 이름 | String | ❌ | 김입찰 |
| email | email | String | ❌ | consultant1@example.com |

**Case 1: 성공 (200 OK)**

```http
Set-Cookie: session=eyJpZCI6MX0...; HttpOnly; SameSite=Lax; Path=/; Max-Age=604800
```

```json
{
  "consultant_id": 1,
  "name": "김입찰",
  "email": "consultant1@example.com"
}
```

**Case 2: 계정 불일치 (401 Unauthorized)**

```json
{
  "code": "INVALID_CREDENTIALS",
  "message": "이메일 또는 비밀번호가 올바르지 않습니다."
}
```

**Case 3: 입력값 검증 실패 (422 Unprocessable Entity)**

```json
{
  "code": "INVALID_INPUT",
  "message": "이메일과 비밀번호를 입력해 주세요."
}
```

### Sequence Diagram

**login**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  User->>Web: email, password 입력
  Web->>API: POST /auth/login
  activate API
  API->>PostgreSQL: consultant 조회
  PostgreSQL-->>API: consultant
  alt 일치
    API->>API: id, 발급 시각을<br/>secret key로 서명
    API-->>Web: 200 OK + Set-Cookie: session=...
    Web-->>User: 채팅 화면
  else 불일치
    API-->>Web: 401 INVALID_CREDENTIALS
    Web-->>User: error message 표시
  end
  deactivate API
```

**이후 요청의 cookie 검증**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  User->>Web: 새 채팅에서 첫 질문 입력
  Web->>API: POST /conversations + Cookie: session=...
  activate API
  API->>API: secret key로<br/>서명 재계산, 비교
  alt 서명 일치, 7일 이내
    API->>API: cookie의 id 읽기
    API-->>Web: 201 Created
  else cookie 없음, 위조, 만료
    API-->>Web: 401 NOT_AUTHENTICATED
    Web-->>User: login 화면
  end
  deactivate API
```

---

## 3. POST /auth/logout

### Description

`session` cookie를 삭제합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

body 없음

**Case 1: 성공 (204 No Content)**

```http
Set-Cookie: session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0
```

**Case 2: cookie가 없거나 만료됨 (401 Unauthorized)**

이미 logout된 상태입니다. Web은 실패로 표시하지 않고 login 화면으로 이동합니다.

```json
{
  "code": "NOT_AUTHENTICATED",
  "message": "로그인이 필요합니다."
}
```

### Sequence Diagram

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  User->>Web: logout 클릭
  Web->>API: POST /auth/logout
  alt 유효한 cookie
    API-->>Web: 204 No Content + cookie 삭제
  else cookie 없음, 위조, 만료
    API-->>Web: 401 NOT_AUTHENTICATED
  end
  Web-->>User: login 화면
```

---

## 4. GET /auth/me

### Description

현재 login한 consultant를 조회합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| consultant_id | consultant 식별자 | Integer | ❌ | 1 |
| name | 이름 | String | ❌ | 김입찰 |
| email | email | String | ❌ | consultant1@example.com |

**Case 1: 성공 (200 OK)**

```json
{
  "consultant_id": 1,
  "name": "김입찰",
  "email": "consultant1@example.com"
}
```

**Case 2: login하지 않음 (401 Unauthorized)**

```json
{
  "code": "NOT_AUTHENTICATED",
  "message": "로그인이 필요합니다."
}
```

### Sequence Diagram

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  User->>Web: 접속 또는 새로고침
  Web->>API: GET /auth/me
  alt 유효한 cookie
    API-->>Web: 200 OK
    Web-->>User: 채팅 화면
  else cookie 없음 또는 만료
    API-->>Web: 401 NOT_AUTHENTICATED
    Web-->>User: login 화면
  end
```

---

## 5. POST /conversations

### Description

새 conversation(채팅방)을 만듭니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| conversation_id | conversation 식별자. LangGraph `thread_id`와 같은 값 | String | ❌ | c_7 |

**Case 1: 성공 (201 Created)**

```json
{
  "conversation_id": "c_7"
}
```

### Sequence Diagram

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  User->>Web: 새 채팅에서 첫 질문 입력
  Web->>API: POST /conversations
  API->>PostgreSQL: conversation 저장
  API-->>Web: 201 conversation_id: c_7
  Web->>API: POST /conversations/c_7/messages
```

---

## 6. POST /conversations/{conversation_id}/messages

### Description

질문을 보내고 진행 상태와 답변을 SSE로 받습니다. 마지막 message가 clarification이면 만약 사용자가 직접 입력한 `content`가 전혀 다른 내용의 질문이어도 항상 clarification에 대한 답으로 처리합니다(resume). 해당 답변으로 인해 사용자 추가 입력이 필요한 지 여부는 에이전트가 판단해 다시 사용자의 입력을 요청할 수 있습니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |
| Content-Type | String | O | `application/json` |
| Accept | String | O | `text/event-stream` |

### Request Body

**질문**

```json
{
  "content": "스마트 가로등 사업 예산 얼마야?"
}
```

**clarification에 대한 답** (`options`의 값을 그대로 보내거나 직접 입력)

```json
{
  "content": "R923: 스마트 가로등 통합관제"
}
```

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| content | String | O | 1~4,000자. 공백만 있으면 빈 질문으로 봄 |

`gpt-6-luna`의 최대 입력은 922,000 token이므로, 4,000자는 thread에 쌓인 이전 message를 모두 고려해도 공고 2~3쪽을 붙여 넣을 수 있는 크기입니다. 상한은 환경변수 `RFP_MAX_QUESTION_LENGTH`(기본값 4000)로 조절하며, 422 `message`의 숫자도 함께 바뀝니다. 로컬 모델(미정)이 추가되면 그 모델의 입력 한도에 맞춰 낮춥니다.

### Response

`Content-Type: text/event-stream`

응답 스키마는 `event` 필드의 값에 따라서 달라지며, `event` 필드의 값은 아래 네 종류입니다.

| event | data | 횟수 |
| --- | --- | --- |
| accepted | 저장된 user message | 질문을 저장한 직후, 첫 `status`보다 먼저 1회 |
| status | 진행 단계와 문구 | 0회 이상 |
| result | 최종 message | `result`와 `error` 중 하나가 1회, 이후 stream 종료 |
| error | error | 위와 같음 |

**event: status 일 때 필드 구성**

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| step | 진행 단계. 아래 7종류 중 하나. | String | ❌ | find |
| message | 화면에 그대로 표시할 문구 | String | ❌ | 공고를 찾는 중입니다 |

**step의 종류**
| step | message | 보내는 때 |
| --- | --- | --- |
| `analyze` | 질문을 분석하는 중입니다 | agent node |
| `find` | 공고를 찾는 중입니다 | 공고, metadata 조회 tool |
| `client` | 고객사 정보를 확인하는 중입니다 | 고객사 검색, 프로필 조회 tool |
| `search` | 공고 본문을 검색하는 중입니다 | 본문 검색 tool, rewrite node |
| `calculate` | 계산하는 중입니다 | 계산 tool |
| `answer` | 답변을 작성하는 중입니다 | answer node |
| `verify` | 출처를 확인하는 중입니다 | verify node |

graph가 반복되므로 순서는 정해져 있지 않고, 같은 `step`이 다시 올 수 있습니다.

**event: accepted 또는 event: result** 일 때 필드 구성 (Message)

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| message_id | message 식별자 | String | ❌ | m_102 |
| role | `user`, `assistant` | String | ❌ | assistant |
| type | `answer`, `clarification`, `abstain`. `role`이 `user`이면 null | String | ⭕ | answer |
| content | 본문. Markdown | String | ❌ | 예산은 3억 5천만 원입니다. [1] |
| citations | 출처 목록. 없으면 빈 리스트 `[]` | Array | ❌ | Case 2 참고 |
| citations[].number | `content`의 `[1]`과 대응하는 번호 | Integer | ❌ | 1 |
| citations[].doc_id | 공고 식별자. 고객사 citation은 null이고, PDF를 열지 않음 | String | ⭕ | R923 |
| citations[].title | 공고 citation은 사업명, 고객사 citation은 고객사 이름 | String | ❌ | 스마트 가로등 통합관제 |
| citations[].page | PDF page 번호. 1부터 시작. 공고 citation에 `quote`가 있으면 그 문장이 있는 page. 공고 자체를 가리키는 citation은 null이고 첫 page를 표시. 고객사 citation은 null | Integer | ⭕ | 12 |
| citations[].quote | 근거 원문. 500자 이내. 공고 자체를 가리키는 citation은 null. 고객사 citation은 프로필의 그 행을 한 줄로 적은 글 | String | ⭕ | 사업예산: 350,000,000원 (VAT 포함) |
| citations[].client_id | 고객사 식별자. 공고 citation은 null | String | ⭕ | C001 |
| citations[].field | 고객사 프로필에서 근거가 있는 곳. 아래 4종류 중 하나. 공고 citation은 null | String | ⭕ | projects |

**citation의 종류** `doc_id`와 `client_id` 중 하나만 값이 있습니다.

| 종류 | doc_id | page | client_id | field | quote | 클릭하면 |
| --- | --- | --- | --- | --- | --- | --- |
| 공고의 한 곳 | 있음 | 있음 | null | null | 근거 원문 또는 null | PDF의 그 page 표시 |
| 공고 자체 | 있음 | null | null | null | null | PDF의 첫 page 표시 |
| 고객사 프로필 | null | null | 있음 | 있음 | 프로필의 그 행 | PDF를 열지 않음 |

**field의 종류**
| field | 가리키는 곳 | quote 예시 |
| --- | --- | --- |
| `clients` | 회사 기본값(기업 규모, 소재지, 제재, 선호) | 고객사 번호: C001, 고객사: 가람웨어, 주력 사업: 업무시스템 SI, 기업 규모: 중기업, ... |
| `qualifications` | 자격 1건 | 자격: 직접생산확인, 코드: 8111159901, 유효 종료일: 2025-06-30 |
| `projects` | 실적 1건 | 실적: 그룹웨어 구축, 분류: 그룹웨어, 계약 금액(원): 420,000,000, ... |
| `staff` | 인력 1명 | 이름: 한도윤, 역할: PM, 기술등급: 고급, 입사일: 2020-03-01, ... |
| options | clarification의 선택지. 없으면 빈 리스트 `[]` | Array&lt;String&gt; | ❌ | Case 9 참고 |
| created_at | 생성 시각 | String | ❌ | 2026-12-19T10:00:05+09:00 |

**event: error**

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| code | `AGENT_FAILED` | String | ❌ | AGENT_FAILED |
| message | 화면에 그대로 표시할 문구 | String | ❌ | 답변을 만들지 못했습니다. 다시 시도해 주세요. |

#### Stream 전체 예시 (200 OK)

실제 전송 형태입니다. `event: accepted`가 최초에 오고, `event: status`가 0회 이상 반복되다가 `event: result`가 등장합니다.

```text
event: accepted
data: {"message_id": "m_101", "role": "user", "type": null, "content": "스마트 가로등 사업 예산 얼마야?", "citations": [], "options": [], "created_at": "2026-12-19T10:00:00+09:00"}

event: status
data: {"step": "analyze", "message": "질문을 분석하는 중입니다"}

event: status
data: {"step": "find", "message": "공고를 찾는 중입니다"}

event: status
data: {"step": "client", "message": "고객사 정보를 확인하는 중입니다"}

event: status
data: {"step": "search", "message": "공고 본문을 검색하는 중입니다"}

event: status
data: {"step": "calculate", "message": "계산하는 중입니다"}

event: status
data: {"step": "answer", "message": "답변을 작성하는 중입니다"}

event: status
data: {"step": "verify", "message": "출처를 확인하는 중입니다"}

event: result
data: {"message_id": "m_102", "role": "assistant", "type": "answer", "content": "예산은 3억 5천만 원입니다. [1]", "citations": [{"number": 1, "doc_id": "R923", "title": "스마트 가로등 통합관제", "page": 12, "quote": "사업예산: 350,000,000원 (VAT 포함)", "client_id": null, "field": null}], "options": [], "created_at": "2026-12-19T10:00:05+09:00"}

```

> 여기부터는 `event` 필드는 생략하고 `data` 필드만 표현했습니다. 읽기 쉽게 줄을 나눴으며, 실제 전송은 위 예시처럼 한 줄입니다.

#### event: accepted

**Case 1: 질문 저장** 재시도이면 새로 저장하지 않고 기존 `message_id`를 반환

```json
{
  "message_id": "m_101",
  "role": "user",
  "type": null,
  "content": "스마트 가로등 사업 예산 얼마야?",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:00:00+09:00"
}
```

#### event: result, type: answer

**Case 2: 본문 검색 답변** "그 사업 보안 요구사항 정리해줘"

```json
{
  "message_id": "m_104",
  "role": "assistant",
  "type": "answer",
  "content": "보안 요구사항은 다음과 같습니다.\n\n- 개인정보는 암호화해 저장해야 합니다. [1]\n- 관리자 접속에는 2단계 인증을 적용해야 합니다. [2]",
  "citations": [
    {
      "number": 1,
      "doc_id": "R923",
      "title": "스마트 가로등 통합관제",
      "page": 31,
      "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
      "client_id": null,
      "field": null
    },
    {
      "number": 2,
      "doc_id": "R923",
      "title": "스마트 가로등 통합관제",
      "page": 32,
      "quote": "관리자 계정은 2단계 인증을 적용하여야 한다.",
      "client_id": null,
      "field": null
    }
  ],
  "options": [],
  "created_at": "2026-12-19T10:02:10+09:00"
}
```

**Case 3: metadata 기반 답변** "스마트 가로등 사업 예산 얼마야?"

```json
{
  "message_id": "m_102",
  "role": "assistant",
  "type": "answer",
  "content": "예산은 3억 5천만 원입니다. [1]",
  "citations": [
    {
      "number": 1,
      "doc_id": "R923",
      "title": "스마트 가로등 통합관제",
      "page": 12,
      "quote": "사업예산: 350,000,000원 (VAT 포함)",
      "client_id": null,
      "field": null
    }
  ],
  "options": [],
  "created_at": "2026-12-19T10:00:05+09:00"
}
```

**Case 3-1: 공고 문서에 위치가 없는 값** "공공도서관 통합예약시스템 마감 언제야?"

나라장터에서 가져온 마감처럼 공고 문서에서 위치를 찾지 못한 값은 citation 없이 답하고, 어디 기준인지 `content`에 적습니다.

```json
{
  "message_id": "m_116",
  "role": "assistant",
  "type": "answer",
  "content": "공공도서관 통합예약시스템 구축의 제출 마감은 2027년 1월 20일 10시입니다. 나라장터 기준이며 공고 문서에서는 위치를 찾지 못했습니다.",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:09:00+09:00"
}
```

**Case 4: 여러 공고 비교** "두 사업 예산 비교해줘"

```json
{
  "message_id": "m_106",
  "role": "assistant",
  "type": "answer",
  "content": "유지보수 사업의 예산이 1억 3천만 원 더 많습니다.\n\n| 공고 | 예산 |\n| --- | --- |\n| 스마트 가로등 통합관제 | 3억 5천만 원 [1] |\n| 스마트 가로등 유지보수 | 4억 8천만 원 [2] |",
  "citations": [
    {
      "number": 1,
      "doc_id": "R923",
      "title": "스마트 가로등 통합관제",
      "page": 12,
      "quote": "사업예산: 350,000,000원 (VAT 포함)",
      "client_id": null,
      "field": null
    },
    {
      "number": 2,
      "doc_id": "R931",
      "title": "스마트 가로등 유지보수",
      "page": 8,
      "quote": "사업예산: 480,000,000원 (VAT 포함)",
      "client_id": null,
      "field": null
    }
  ],
  "options": [],
  "created_at": "2026-12-19T10:03:40+09:00"
}
```

**Case 5: 조건에 맞는 공고 목록** "1월 10일까지 마감하는 가로등 공고 보여줘"

```json
{
  "message_id": "m_108",
  "role": "assistant",
  "type": "answer",
  "content": "조건에 맞는 공고는 2건입니다.\n\n1. 스마트 가로등 통합관제 (1월 5일 마감) [1]\n2. 스마트 가로등 유지보수 (1월 7일 마감) [2]",
  "citations": [
    {
      "number": 1,
      "doc_id": "R923",
      "title": "스마트 가로등 통합관제",
      "page": 3,
      "quote": "제출마감: 2027년 1월 5일 17시",
      "client_id": null,
      "field": null
    },
    {
      "number": 2,
      "doc_id": "R931",
      "title": "스마트 가로등 유지보수",
      "page": 4,
      "quote": "제출마감: 2027년 1월 7일 15시",
      "client_id": null,
      "field": null
    }
  ],
  "options": [],
  "created_at": "2026-12-19T10:05:00+09:00"
}
```

**Case 6: 조건에 맞는 공고 없음** "예산 100억 넘는 가로등 공고 있어?"

```json
{
  "message_id": "m_110",
  "role": "assistant",
  "type": "answer",
  "content": "조건에 맞는 공고가 없습니다. 예산 범위를 넓혀서 다시 찾아볼까요?",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:06:00+09:00"
}
```

**Case 7: 계산이 들어간 답변** "마감까지 며칠 남았어?"

```json
{
  "message_id": "m_112",
  "role": "assistant",
  "type": "answer",
  "content": "제출 마감은 2027년 1월 5일 17시이고, 오늘부터 17일 남았습니다. [1]",
  "citations": [
    {
      "number": 1,
      "doc_id": "R923",
      "title": "스마트 가로등 통합관제",
      "page": 3,
      "quote": "제출마감: 2027년 1월 5일 17시",
      "client_id": null,
      "field": null
    }
  ],
  "options": [],
  "created_at": "2026-12-19T10:07:00+09:00"
}
```

**Case 7-1: 고객사 프로필을 본 답변** "가람웨어에 5억 원 이상인 그룹웨어 실적 있어?"

고객사 citation은 `doc_id`와 `page`가 null이고 `client_id`, `field`가 있습니다. 공고 citation과 한 답변에 함께 올 수 있습니다.

```json
{
  "message_id": "m_118",
  "role": "assistant",
  "type": "answer",
  "content": "가람웨어의 그룹웨어 구축 실적은 4억 2천만 원 1건이고, 5억 원 이상인 실적은 없습니다. [1]\n\n가람웨어는 서울에 있는 중기업입니다. [2]",
  "citations": [
    {
      "number": 1,
      "doc_id": null,
      "title": "가람웨어",
      "page": null,
      "quote": "실적: 그룹웨어 구축, 분류: 그룹웨어, 계약 금액(원): 420,000,000, 지분율(%): 100, 완료일: 2023-06-30, 하도급: 아니오",
      "client_id": "C001",
      "field": "projects"
    },
    {
      "number": 2,
      "doc_id": null,
      "title": "가람웨어",
      "page": null,
      "quote": "고객사 번호: C001, 고객사: 가람웨어, 주력 사업: 업무시스템 SI, 기업 규모: 중기업, 본점 소재지: 서울, 상호출자제한기업집단 소속: 아니오, 부정당 제재 종료일: 제재 없음, 선호 분야: 행정·업무지원, 연구·과학, 선호 최소 예산(원): 100,000,000",
      "client_id": "C001",
      "field": "clients"
    }
  ],
  "options": [],
  "created_at": "2026-12-19T10:08:00+09:00"
}
```

**Case 8: 출처가 필요 없는 답변** "안녕"

```json
{
  "message_id": "m_114",
  "role": "assistant",
  "type": "answer",
  "content": "안녕하세요. 찾으시는 입찰 공고나 궁금한 내용을 말씀해 주세요.",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:08:00+09:00"
}
```

#### event: result, type: clarification

**Case 9: 선택지가 있는 clarification** "가로등 사업 마감 언제야?"

```json
{
  "message_id": "m_116",
  "role": "assistant",
  "type": "clarification",
  "content": "어느 공고를 말씀하시는 건가요?",
  "citations": [],
  "options": [
    "R923: 스마트 가로등 통합관제",
    "R931: 스마트 가로등 유지보수"
  ],
  "created_at": "2026-12-19T10:09:00+09:00"
}
```

**Case 10: 선택지가 없는 clarification** "그 공고 요약해줘"

```json
{
  "message_id": "m_118",
  "role": "assistant",
  "type": "clarification",
  "content": "어느 공고를 요약할까요? 기관명이나 사업명을 알려 주세요.",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:10:00+09:00"
}
```

#### event: result, type: abstain

**Case 11: 관련 내용 없음** "그 사업 작년 낙찰자 누구야?"

```json
{
  "message_id": "m_120",
  "role": "assistant",
  "type": "abstain",
  "content": "공고 문서에서 관련 내용을 찾지 못했습니다.",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:11:00+09:00"
}
```

**Case 12: tool 호출 한도 도달**

```json
{
  "message_id": "m_122",
  "role": "assistant",
  "type": "abstain",
  "content": "여러 번 찾아봤지만 답변에 충분한 정보를 모으지 못했습니다. 질문을 나눠서 다시 물어봐 주세요.",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:12:00+09:00"
}
```

**Case 13: citation 검사 실패**

```json
{
  "message_id": "m_124",
  "role": "assistant",
  "type": "abstain",
  "content": "출처를 확인할 수 없어 답변하지 않았습니다. 질문을 바꿔서 다시 물어봐 주세요.",
  "citations": [],
  "options": [],
  "created_at": "2026-12-19T10:13:00+09:00"
}
```

#### event: error (stream 시작 후)

**Case 14: 답변 생성 실패**

```json
{
  "code": "AGENT_FAILED",
  "message": "답변을 만들지 못했습니다. 다시 시도해 주세요."
}
```

#### HTTP error (stream 시작 전, `application/json`)

**Case 15: login하지 않음 (401 Unauthorized)**

```json
{
  "code": "NOT_AUTHENTICATED",
  "message": "로그인이 필요합니다."
}
```

**Case 16: conversation 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "대화를 찾을 수 없습니다."
}
```

**Case 17: 앞 질문 처리 중 (409 Conflict)**

```json
{
  "code": "CONVERSATION_BUSY",
  "message": "앞 질문에 답변하는 중입니다. 답변이 끝난 뒤 다시 보내 주세요."
}
```

**Case 18: 빈 질문 (422 Unprocessable Entity)**

```json
{
  "code": "INVALID_INPUT",
  "message": "질문을 입력해 주세요."
}
```

**Case 19: 질문 길이 초과 (422 Unprocessable Entity)**

```json
{
  "code": "INVALID_INPUT",
  "message": "질문은 4,000자까지 보낼 수 있습니다."
}
```

**Case 20: server 내부 오류 (500 Internal Server Error)**

```json
{
  "code": "INTERNAL_ERROR",
  "message": "서버에 문제가 생겼습니다. 잠시 뒤 다시 시도해 주세요."
}
```

### Sequence Diagram

**질문 전송**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant Agent as LangGraph
  participant PostgreSQL@{ "type": "database" }
  User->>Web: 질문 입력
  Web->>API: POST /conversations/c_7/messages
  activate API
  alt stream 시작 전 실패
    API-->>Web: 401, 404, 409, 422, 500 JSON
    Web-->>User: error message 표시
  else stream 시작
    API->>PostgreSQL: user message 저장
    API-->>Web: event: accepted (user message)
    API->>Agent: run (thread_id = c_7)
    loop node 또는 tool이 바뀔 때마다
      Agent-->>API: 진행 상태
      API-->>Web: event: status
      Web-->>User: 진행 문구 표시
    end
    alt answer
      Agent-->>API: verify를 통과한 답변, citations
      API->>PostgreSQL: assistant message 저장
      API-->>Web: event: result (answer)
      Web-->>User: 답변과 [1] 표시
    else clarification
      Agent-->>API: interrupt (question, options)
      API->>PostgreSQL: assistant message 저장
      API-->>Web: event: result (clarification)
      Web-->>User: 질문과 options button 표시
    else abstain
      Agent-->>API: abstain
      API->>PostgreSQL: assistant message 저장
      API-->>Web: event: result (abstain)
      Web-->>User: 안내 문구 표시
    else 답변 생성 실패
      Agent-->>API: exception
      API-->>Web: event: error (AGENT_FAILED)
      Web-->>User: error message와 재시도 button 표시
    else connection 끊김
      Web--xAPI: disconnect
      Note over API,Agent: run은 끝까지 실행
      Agent-->>API: 답변, citations
      API->>PostgreSQL: assistant message 저장
    end
  end
  deactivate API
```

**재시도** (`AGENT_FAILED` 또는 답변 없이 끝난 질문)

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant Agent as LangGraph
  participant PostgreSQL@{ "type": "database" }
  User->>Web: 질문 재시도
  Web->>API: POST /conversations/c_7/messages<br/>같은 content
  API->>PostgreSQL: 마지막 message 조회
  PostgreSQL-->>API: m_125 (답변 없는 질문, 같은 content)
  Note over API,PostgreSQL: 새로 저장하지 않고 m_125를 재사용
  API-->>Web: event: accepted (m_125)
  API->>Agent: 다시 실행
  Agent-->>API: 답변, citations
  API->>PostgreSQL: assistant message 저장
  API-->>Web: event: result (answer)
  Web-->>User: 답변과 [1] 표시
```

**clarification에 답하기**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant Agent as LangGraph
  API-->>Web: event: result (clarification)
  Web-->>User: options button 표시
  alt option 선택
    User->>Web: "R923: 스마트 가로등 통합관제" 클릭
  else 직접 입력
    User->>Web: "통합관제 쪽이요" 입력
  else 다른 질문 입력
    User->>Web: "클라우드 공고 있어?" 입력
  end
  Web->>API: POST /conversations/c_7/messages
  API->>Agent: interrupt 상태 확인
  Agent-->>API: interrupt 있음
  API->>Agent: Command(resume = content)
  Agent-->>API: 답변, citations
  API-->>Web: event: result (answer)
  Web-->>User: 답변과 [1] 표시
```

---

## 7. GET /documents/{doc_id}/raw

### Description

공고 문서를 PDF로 반환합니다. 원본이 hwp, hwpx이면 변환된 PDF를 반환합니다. 중복 공고(`duplicate_of`가 있는 공고)는 내용이 같은 대표 공고의 PDF를 반환합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

| header | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| Content-Type | 항상 PDF | String | ❌ | application/pdf |
| Content-Disposition | download하지 않고 화면에 표시 | String | ❌ | inline |

**Case 1: 성공 (200 OK)** 원본이 hwp, hwpx, pdf일 때 모두 같음

```http
Content-Type: application/pdf
Content-Disposition: inline

%PDF-1.7 ...
```

**Case 2: 공고 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "문서를 찾을 수 없습니다."
}
```

**Case 3: 공고는 있지만 PDF 파일 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "PDF 파일을 찾을 수 없습니다."
}
```

### Sequence Diagram

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  participant Disk@{ "type": "database" }
  User->>Web: citation [1] 클릭
  Web->>API: GET /documents/R923/raw
  API->>PostgreSQL: R923의 file_name 조회 (중복 공고면 대표 공고의 file_name)
  alt PDF 있음
    API->>Disk: R923의 PDF 읽기
    Disk-->>API: PDF
    API-->>Web: 200 application/pdf
    alt page가 12
      Web-->>User: PDF 12 page 표시
    else page가 null
      Web-->>User: PDF 첫 page 표시
    end
  else 공고 없음
    API-->>Web: 404 NOT_FOUND (문서를 찾을 수 없습니다.)
  else 공고는 있지만 PDF 파일 없음
    API->>Disk: R923의 PDF 찾기 실패
    API-->>Web: 404 NOT_FOUND (PDF 파일을 찾을 수 없습니다.)
  end
```

---

## 8. GET /conversations

### Description

내 conversation을 최근 활동순으로 최대 50개 조회합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| conversations | conversation 목록. message가 없는 conversation은 제외 | Array | ❌ | Case 1 참고 |
| conversations[].conversation_id | conversation 식별자 | String | ❌ | c_7 |
| conversations[].title | 첫 질문 전체. 줄바꿈도 그대로이며, 화면에 맞게 자르는 것은 프론트엔드가 처리 | String | ❌ | 스마트 가로등 사업 예산 얼마야? |
| conversations[].updated_at | 마지막 message 시각 | String | ❌ | 2026-12-19T10:13:00+09:00 |

**Case 1: 성공 (200 OK)**

```json
{
  "conversations": [
    {
      "conversation_id": "c_7",
      "title": "스마트 가로등 사업 예산 얼마야?",
      "updated_at": "2026-12-19T10:13:00+09:00"
    },
    {
      "conversation_id": "c_5",
      "title": "클라우드 전환 요구하는 공고 있어?",
      "updated_at": "2026-12-18T16:20:00+09:00"
    }
  ]
}
```

**Case 2: conversation 없음 (200 OK)**

```json
{
  "conversations": []
}
```

### Sequence Diagram

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  User->>Web: 채팅 화면 접속
  Web->>API: GET /conversations
  API->>PostgreSQL: 내 conversation 조회
  PostgreSQL-->>API: 최대 50개
  API-->>Web: 200 OK
  Web-->>User: sidebar에 표시
```

---

## 9. GET /conversations/{conversation_id}/messages

### Description

conversation의 message를 최신 page부터 cursor pagination으로 조회합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Query Parameter

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| before | String | X | 이 `message_id`보다 오래된 message를 조회. 없으면 가장 최신 page |
| limit | Integer | X | 한 번에 조회할 message 개수(page 크기). 1~100, 기본값 20 |

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| messages | [Message](#6-post-conversationsconversation_idmessages) 목록. page 안에서는 오래된 순 | Array | ❌ | Case 1 참고 |
| has_more | 더 오래된 message가 있는지 여부 | Boolean | ❌ | true |
| is_answering | 마지막 질문의 답변을 만드는 중인지 여부. `true`이면 잠시 뒤 다시 조회 | Boolean | ❌ | false |

**Case 1: 최신 page (200 OK)** `GET /api/conversations/c_7/messages?limit=2`

```json
{
  "messages": [
    {
      "message_id": "m_103",
      "role": "user",
      "type": null,
      "content": "그 사업 보안 요구사항 정리해줘",
      "citations": [],
      "options": [],
      "created_at": "2026-12-19T10:02:00+09:00"
    },
    {
      "message_id": "m_104",
      "role": "assistant",
      "type": "answer",
      "content": "보안 요구사항은 다음과 같습니다.\n\n- 개인정보는 암호화해 저장해야 합니다. [1]\n- 관리자 접속에는 2단계 인증을 적용해야 합니다. [2]",
      "citations": [
        {
          "number": 1,
          "doc_id": "R923",
          "title": "스마트 가로등 통합관제",
          "page": 31,
          "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
          "client_id": null,
          "field": null
        },
        {
          "number": 2,
          "doc_id": "R923",
          "title": "스마트 가로등 통합관제",
          "page": 32,
          "quote": "관리자 계정은 2단계 인증을 적용하여야 한다.",
          "client_id": null,
          "field": null
        }
      ],
      "options": [],
      "created_at": "2026-12-19T10:02:10+09:00"
    }
  ],
  "has_more": true,
  "is_answering": false
}
```

**Case 2: 이전 page (200 OK)** `GET /api/conversations/c_7/messages?limit=2&before=m_103`

```json
{
  "messages": [
    {
      "message_id": "m_101",
      "role": "user",
      "type": null,
      "content": "스마트 가로등 사업 예산 얼마야?",
      "citations": [],
      "options": [],
      "created_at": "2026-12-19T10:00:00+09:00"
    },
    {
      "message_id": "m_102",
      "role": "assistant",
      "type": "answer",
      "content": "예산은 3억 5천만 원입니다. [1]",
      "citations": [
        {
          "number": 1,
          "doc_id": "R923",
          "title": "스마트 가로등 통합관제",
          "page": 12,
          "quote": "사업예산: 350,000,000원 (VAT 포함)",
          "client_id": null,
          "field": null
        }
      ],
      "options": [],
      "created_at": "2026-12-19T10:00:05+09:00"
    }
  ],
  "has_more": false,
  "is_answering": false
}
```

**Case 3: clarification에 답하기 전 (200 OK)** 마지막 message가 clarification이면 options button을 표시

```json
{
  "messages": [
    {
      "message_id": "m_115",
      "role": "user",
      "type": null,
      "content": "가로등 사업 마감 언제야?",
      "citations": [],
      "options": [],
      "created_at": "2026-12-19T10:08:55+09:00"
    },
    {
      "message_id": "m_116",
      "role": "assistant",
      "type": "clarification",
      "content": "어느 공고를 말씀하시는 건가요?",
      "citations": [],
      "options": [
        "R923: 스마트 가로등 통합관제",
        "R931: 스마트 가로등 유지보수"
      ],
      "created_at": "2026-12-19T10:09:00+09:00"
    }
  ],
  "has_more": true,
  "is_answering": false
}
```

**Case 4: 답변 없이 끝난 질문 (200 OK)** `is_answering`이 `false`이고 마지막 message가 질문이면 재시도 button을 표시

```json
{
  "messages": [
    {
      "message_id": "m_125",
      "role": "user",
      "type": null,
      "content": "평가 배점표 보여줘",
      "citations": [],
      "options": [],
      "created_at": "2026-12-19T10:14:00+09:00"
    }
  ],
  "has_more": true,
  "is_answering": false
}
```

**Case 5: 답변을 만드는 중 (200 OK)** 답변 중에 새로고침한 경우

```json
{
  "messages": [
    {
      "message_id": "m_127",
      "role": "user",
      "type": null,
      "content": "유지보수 조건 알려줘",
      "citations": [],
      "options": [],
      "created_at": "2026-12-19T10:15:00+09:00"
    }
  ],
  "has_more": true,
  "is_answering": true
}
```

**Case 6: message 없음 (200 OK)**

```json
{
  "messages": [],
  "has_more": false,
  "is_answering": false
}
```

**Case 7: conversation 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "대화를 찾을 수 없습니다."
}
```

**Case 8: 잘못된 before 또는 limit (422 Unprocessable Entity)**

```json
{
  "code": "INVALID_INPUT",
  "message": "요청 값이 올바르지 않습니다."
}
```

### Sequence Diagram

**지난 message 조회**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  User->>Web: sidebar에서 conversation 선택
  Web->>API: GET /conversations/c_7/messages
  API->>PostgreSQL: 최신 message 조회
  PostgreSQL-->>API: messages
  API-->>Web: 200 m_85 ~ m_104, has_more: true
  Web-->>User: 최신 message 표시
  loop has_more가 true인 동안
    User->>Web: 맨 위로 scroll
    Web->>API: GET /conversations/c_7/messages?before=m_85
    API->>PostgreSQL: before보다 오래된 message 조회
    PostgreSQL-->>API: messages
    API-->>Web: 200 m_65 ~ m_84, has_more
    Web-->>User: 목록 위에 추가
  end
```

**답변 중 새로고침**

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  User->>Web: 답변을 기다리다 새로고침
  Note over API,PostgreSQL: run은 끝까지 실행
  loop is_answering이 true인 동안
    Web->>API: GET /conversations/c_7/messages
    API-->>Web: 200 is_answering: true
    Web-->>User: 답변 생성 중 표시
  end
  Note over API,PostgreSQL: run 종료
  Web->>API: GET /conversations/c_7/messages
  API-->>Web: 200 is_answering: false
  alt 마지막이 답변 (성공)
    Web-->>User: 답변 표시
  else 마지막이 질문 (실패)
    Web-->>User: 재시도 button 표시
  end
```

---

## 10. GET /documents/{doc_id}/metadata

### Description

공고의 metadata를 조회합니다. key 이름은 데이터 파트가 정한 이름을 그대로 씁니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| doc_id | 공고 식별자 | String | ❌ | R923 |
| duplicate_of | 내용이 같은 다른 공고의 `doc_id`. 중복이 아니면 null | String | ⭕ | R006 |
| file_name | 원본 파일 이름 | String | ❌ | 가온시청_스마트 가로등 통합관제.hwp |
| agency | 발주기관 | String | ❌ | 가온시청 |
| project_name | 사업명 | String | ❌ | 스마트 가로등 통합관제 |
| category | 사업 유형. 값은 하나이며 `컨설팅·PMC`도 한 값 | String | ❌ | 신규구축 |
| domain | 분야 | Array&lt;String&gt; | ❌ | ["교통", "재난·안전"] |
| tech_tags | 기술. 없으면 빈 리스트 `[]` | Array&lt;String&gt; | ❌ | ["관제·모니터링", "IoT·센서"] |
| keywords | 핵심어 | Array&lt;String&gt; | ❌ | ["스마트 가로등", "통합관제"] |
| budget_krw | 예산(원) | Integer | ⭕ | 350000000 |
| budget_type | 예산의 종류 | String | ⭕ | 사업예산 |
| vat_included | `budget_krw`의 부가세 포함 여부 | Boolean | ⭕ | true |
| budget_page | 예산이 적힌 PDF page 번호. 1부터 시작 | Integer | ⭕ | 12 |
| budget_quote | 예산의 근거 원문 | String | ⭕ | 사업예산: 350,000,000원 (VAT 포함) |
| duration_days | 사업기간(일) | Integer | ⭕ | 240 |
| duration_basis | 사업기간을 세는 기준 | String | ⭕ | 계약일 기준 |
| duration_text | 사업기간의 원문 표현 | String | ⭕ | 계약일로부터 8개월 |
| duration_page | 사업기간이 적힌 PDF page 번호 | Integer | ⭕ | 2 |
| bid_deadline_date | 마감 날짜. KST | String | ⭕ | 2027-01-05 |
| bid_deadline_time | 마감 시각. KST. 날짜만 아는 마감은 null | String | ⭕ | 17:00:00 |
| bid_deadline_raw | 데이터 파트가 준 마감 값 그대로 | String | ⭕ | 2027-01-05T17:00 |
| deadline_page | 마감이 적힌 PDF page 번호 | Integer | ⭕ | 3 |
| deadline_quote | 마감의 근거 원문 | String | ⭕ | 제출마감: 2027년 1월 5일 17시 |
| deadline_source | 마감을 가져온 곳. `문서`, `나라장터` | String | ⭕ | 문서 |
| notice_no | 나라장터 공고번호 | String | ⭕ | 20261201234 |
| notice_date | 공고일 | String | ⭕ | 2026-12-01 |

**Case 1: 성공 (200 OK)**

```json
{
  "doc_id": "R923",
  "duplicate_of": null,
  "file_name": "가온시청_스마트 가로등 통합관제.hwp",
  "agency": "가온시청",
  "project_name": "스마트 가로등 통합관제",
  "category": "신규구축",
  "domain": ["교통", "재난·안전"],
  "tech_tags": ["관제·모니터링", "IoT·센서"],
  "keywords": ["스마트 가로등", "통합관제", "원격 제어", "IoT", "개인정보 암호화"],
  "budget_krw": 350000000,
  "budget_type": "사업예산",
  "vat_included": true,
  "budget_page": 12,
  "budget_quote": "사업예산: 350,000,000원 (VAT 포함)",
  "duration_days": 240,
  "duration_basis": "계약일 기준",
  "duration_text": "계약일로부터 8개월",
  "duration_page": 2,
  "bid_deadline_date": "2027-01-05",
  "bid_deadline_time": "17:00:00",
  "bid_deadline_raw": "2027-01-05T17:00",
  "deadline_page": 3,
  "deadline_quote": "제출마감: 2027년 1월 5일 17시",
  "deadline_source": "문서",
  "notice_no": "20261201234",
  "notice_date": "2026-12-01"
}
```

**Case 2: 일부 값이 없는 공고 (200 OK)** 없는 값은 null, `tech_tags`는 빈 리스트 `[]`입니다.

```json
{
  "doc_id": "R947",
  "duplicate_of": null,
  "file_name": "나래대학교_학사정보시스템 고도화.hwp",
  "agency": "나래대학교",
  "project_name": "학사정보시스템 고도화",
  "category": "고도화",
  "domain": ["교육"],
  "tech_tags": [],
  "keywords": ["학사정보", "수강신청", "성적", "장학", "통합 화면"],
  "budget_krw": null,
  "budget_type": null,
  "vat_included": null,
  "budget_page": null,
  "budget_quote": null,
  "duration_days": null,
  "duration_basis": null,
  "duration_text": null,
  "duration_page": null,
  "bid_deadline_date": null,
  "bid_deadline_time": null,
  "bid_deadline_raw": null,
  "deadline_page": null,
  "deadline_quote": null,
  "deadline_source": null,
  "notice_no": null,
  "notice_date": null
}
```

**Case 3: 공고 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "공고를 찾을 수 없습니다."
}
```

### Sequence Diagram

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  User->>Web: 공고 화면 열기
  Web->>API: GET /documents/R923/metadata
  API->>PostgreSQL: metadata 조회
  PostgreSQL-->>API: metadata
  API-->>Web: 200 OK
  Web-->>User: 공고 기본 정보 표시
```

---

## 11. GET /documents/{doc_id}/summary

### Description

공고의 핵심 항목과 출처 page를 조회합니다.

> 아직 mock입니다. 어떤 `doc_id`를 보내도 Case 1을 반환하고 Case 2, 3은 나오지 않습니다. summary를 만드는 방식은 [BACKLOG.md](BACKLOG.md#11-공고-summary)에서 정합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| items | 항목 목록. 배열 순서대로 표시 | Array | ❌ | Case 1 참고 |
| items[].label | 항목 이름 | String | ❌ | 제출방식 |
| items[].values | 항목 값. `[]`이면 "문서에 없음"으로 표시 | Array&lt;String&gt; | ❌ | ["나라장터 전자 제출"] |
| items[].page | PDF page 번호. 1부터 시작 | Integer | ⭕ | 5 |

**Case 1: 성공 (200 OK)** `참가자격` 항목은 문서에 없는 경우.

```json
{
  "items": [
    {
      "label": "예산",
      "values": ["350,000,000원 (VAT 포함)"],
      "page": 12
    },
    {
      "label": "사업기간",
      "values": ["계약일로부터 8개월"],
      "page": 2
    },
    {
      "label": "제출마감",
      "values": ["2027-01-05 17:00"],
      "page": 3
    },
    {
      "label": "제출방식",
      "values": ["나라장터 전자 제출"],
      "page": 5
    },
    {
      "label": "참가자격",
      "values": [],
      "page": null
    },
    {
      "label": "요구조건",
      "values": ["가로등 2,000개 원격 제어", "24시간 관제 화면 구축", "개인정보 암호화"],
      "page": 14
    },
    {
      "label": "평가방식",
      "values": ["기술 90%, 가격 10%"],
      "page": 40
    }
  ]
}
```

**Case 2: summary가 아직 없음 (404 Not Found)**

```json
{
  "code": "SUMMARY_NOT_FOUND",
  "message": "아직 요약이 준비되지 않았습니다."
}
```

**Case 3: 공고 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "공고를 찾을 수 없습니다."
}
```

### Sequence Diagram

```mermaid
---
config:
  theme: redux-color
  look: classic
---
sequenceDiagram
  autonumber
  actor User
  participant Web
  participant API as FastAPI
  participant PostgreSQL@{ "type": "database" }
  User->>Web: 공고 화면 열기
  par metadata
    Web->>API: GET /documents/R923/metadata
    API-->>Web: 200 OK
  and summary
    Web->>API: GET /documents/R923/summary
    API->>PostgreSQL: summary 조회
    alt summary 있음
      PostgreSQL-->>API: items
      API-->>Web: 200 OK
      Web-->>User: 왼쪽 summary, 오른쪽 PDF
    else summary 없음
      PostgreSQL-->>API: 없음
      API-->>Web: 404 SUMMARY_NOT_FOUND
      Web-->>User: metadata와 PDF만 표시
    end
  end
  User->>Web: 항목의 page 클릭
  Web-->>User: PDF 해당 page로 이동
```

---

## 합의 체크리스트

### Frontend

FE repo `docs/architecture.md`의 "BE와 합의할 것"에 대한 답입니다.

- [x] API base path와 local port: `/api`, `8080` (현재 설정 그대로)
- [x] 인증 방식: cookie (`credentials: 'include'` 그대로)
- [x] error 형식: `{ code, message }` (`ApiError` 그대로)
- [x] API spec 공유: 합의 전에는 이 문서, 구현 후에는 FastAPI의 `/openapi.json`
- [x] health check: `GET /api/health`
- [x] PDF viewer: 브라우저 내장 viewer (`#page=12`로 page 이동)

Frontend에 추가로 필요한 작업입니다.

- [ ] SSE를 읽는 함수 추가: 현재 `apiClient`는 body를 끝까지 받은 뒤 반환함
- [ ] `content`의 Markdown rendering (table 포함)

### 배포

- [ ] cookie: FE와 BE를 같은 출처로 연결(`/api`). HTTPS를 쓰면 `Secure` 추가
- [ ] cookie 서명 key: 서버의 `.env`에 개발 PC와 다른 `RFP_SESSION_SECRET`을 새로 만들어 설정
- [ ] SSE buffering: FastAPI 0.135.0 이상의 `EventSourceResponse` 사용 (`X-Accel-Buffering: no`, 15초 간격 `: ping` 자동 전송)

### RAG

- [x] `doc_id` 형식: `R023`. 데이터 파트의 `023`에 적재할 때 한 번만 `R`을 붙임
- [x] chunk, metadata(`budget_page` 등), summary의 `page`는 화면에 표시하는 PDF의 page 번호(1부터)로 저장
- [x] 예산의 VAT 포함 기준: 공고마다 `vat_included`로 제공. 원문에서 알 수 없으면 null
- [x] metadata의 key 이름: 데이터 파트의 CSV 열 이름 그대로(`project_name`, `agency`, `budget_krw` 등)
