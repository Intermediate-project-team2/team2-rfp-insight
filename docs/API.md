# RFP Insight API Contract

Draft v1 · 2026-12-16 · 예시의 공고와 계정은 모두 가상입니다.

## 공통 규칙

### Endpoint 목록

| # | Endpoint | 용도 | 구현 |
| --- | --- | --- | --- |
| 1 | [GET /health](#1-get-health) | server 상태 확인 | M2 |
| 2 | [POST /auth/login](#2-post-authlogin) | login | M2 |
| 3 | [POST /auth/logout](#3-post-authlogout) | logout | M2 |
| 4 | [GET /auth/me](#4-get-authme) | login한 consultant 조회 | M2 |
| 5 | [POST /conversations](#5-post-conversations) | conversation 생성 | M2 |
| 6 | [POST /conversations/{conversationId}/messages](#6-post-conversationsconversationidmessages) | 질문 전송 (SSE) | M2 |
| 7 | [GET /documents/{docId}/raw](#7-get-documentsdocidraw) | PDF 조회 | M2 |
| 8 | [GET /conversations](#8-get-conversations) | conversation 목록 | M2 |
| 9 | [GET /conversations/{conversationId}/messages](#9-get-conversationsconversationidmessages) | 지난 message 조회 | M2 |
| 10 | [GET /documents/{docId}/metadata](#10-get-documentsdocidmetadata) | 공고 metadata | M2 |
| 11 | [GET /documents/{docId}/summary](#11-get-documentsdocidsummary) | 공고 summary | M2 |

### 형식

| 항목 | 규칙 | 예시 |
| --- | --- | --- |
| Base path | `/api` | `GET /api/health` |
| Local port | 8080 | `http://localhost:8080/api/health` |
| 인증 | `session` cookie. `/health`, `/auth/login` 외 모두 필수 | `Cookie: session=...` |
| JSON key | kebab-case | `message-id` |
| 시각 | ISO 8601, KST | `2026-12-19T10:00:05+09:00` |
| 금액 | 원 단위 Integer | `350000000` |

### Error

성공 응답은 data만, 실패 응답은 항상 아래 형식입니다. `message`는 화면에 그대로 표시할 수 있습니다.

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
| 409 | `CONVERSATION_BUSY` | 같은 conversation의 앞 질문을 처리 중 |
| 422 | `INVALID_INPUT` | 입력값 검증 실패 |
| 500 | `INTERNAL_ERROR` | server 내부 오류 |
| SSE | `AGENT_FAILED` | stream 시작 후 답변 생성 실패 |

모든 endpoint에서 발생할 수 있는 error는 아래 2가지이며, 이후 endpoint별 Case에서는 6번([POST /conversations/{conversationId}/messages](#6-post-conversationsconversationidmessages))을 제외하고 생략합니다.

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
| consultant-id | consultant 식별자 | Integer | ❌ | 1 |
| name | 이름 | String | ❌ | 김입찰 |
| email | email | String | ❌ | consultant1@example.com |

**Case 1: 성공 (200 OK)**

```http
Set-Cookie: session=eyJpZCI6MX0...; HttpOnly; SameSite=Lax; Path=/; Max-Age=604800
```

```json
{
  "consultant-id": 1,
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
  participant SQLite@{ "type": "database" }
  User->>Web: email, password 입력
  Web->>API: POST /auth/login
  activate API
  API->>SQLite: consultant 조회
  SQLite-->>API: consultant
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
  API-->>Web: 204 No Content + cookie 삭제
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
| consultant-id | consultant 식별자 | Integer | ❌ | 1 |
| name | 이름 | String | ❌ | 김입찰 |
| email | email | String | ❌ | consultant1@example.com |

**Case 1: 성공 (200 OK)**

```json
{
  "consultant-id": 1,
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
| conversation-id | conversation 식별자. LangGraph `thread_id`와 같은 값 | String | ❌ | c_7 |

**Case 1: 성공 (201 Created)**

```json
{
  "conversation-id": "c_7"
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
  participant SQLite@{ "type": "database" }
  User->>Web: 새 채팅에서 첫 질문 입력
  Web->>API: POST /conversations
  API->>SQLite: conversation 저장
  API-->>Web: 201 conversation-id: c_7
  Web->>API: POST /conversations/c_7/messages
```

---

## 6. POST /conversations/{conversationId}/messages

### Description

질문을 보내고 진행 상태와 답변을 SSE로 받습니다. clarification에 대한 답도 같은 endpoint로 보냅니다.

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
  "content": "R023: 스마트 가로등 통합관제"
}
```

### Response

`Content-Type: text/event-stream`

응답 스키마는 `event` 필드의 걊에 따라서 달라지며, `event` 필드의 값은 아래 세 종류입니다.

| event | data | 횟수 |
| --- | --- | --- |
| status | 진행 문구 | 0회 이상 |
| result | 최종 message | `result`와 `error` 중 하나가 1회, 이후 stream 종료 |
| error | error | 위와 같음 |

**event: status**

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| message | 화면에 그대로 표시할 문구 | String | ❌ | 공고를 찾는 중입니다 |

**event: result** (Message)

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| message-id | message 식별자 | String | ❌ | m_102 |
| role | `user`, `assistant` | String | ❌ | assistant |
| type | `answer`, `clarification`, `abstain`. `role`이 `user`이면 null | String | ⭕ | answer |
| content | 본문. Markdown | String | ❌ | 예산은 3억 5천만 원입니다. [1] |
| citations | 출처 목록. 없으면 빈 리스트 `[]` | Array | ❌ | Case 1 참고 |
| citations[].number | `content`의 `[1]`과 대응하는 번호 | Integer | ❌ | 1 |
| citations[].doc-id | 공고 식별자 | String | ❌ | R023 |
| citations[].title | 사업명 | String | ❌ | 스마트 가로등 통합관제 |
| citations[].page | PDF page 번호. 1부터 시작. null이면 첫 page를 표시 | Integer | ⭕ | 12 |
| citations[].quote | 근거 원문. 500자 이내 | String | ⭕ | 사업예산: 350,000,000원 |
| options | clarification의 선택지. 없으면 빈 리스트 `[]` | Array&lt;String&gt; | ❌ | Case 8 참고 |
| created-at | 생성 시각 | String | ❌ | 2026-12-19T10:00:05+09:00 |

**event: error**

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| code | `AGENT_FAILED` | String | ❌ | AGENT_FAILED |
| message | 화면에 그대로 표시할 문구 | String | ❌ | 답변을 만들지 못했습니다. 다시 시도해 주세요. |

#### Stream 전체 예시 (200 OK)

실제 전송 형태이며 다음과 같이 `event: status`가 계속 반복되다가 `event: result`가 등장합니다.

```text
event: status
data: {"message": "질문을 분석하는 중입니다"}

event: status
data: {"message": "공고를 찾는 중입니다"}

event: status
data: {"message": "공고 요약을 확인하는 중입니다"}

event: status
data: {"message": "공고 본문을 검색하는 중입니다"}

event: status
data: {"message": "계산하는 중입니다"}

event: status
data: {"message": "답변을 작성하는 중입니다"}

event: status
data: {"message": "출처를 확인하는 중입니다"}

event: result
data: {
    "message-id": "m_102", 
    "role": "assistant", 
    "type": "answer", 
    "content": "예산은 3억 5천만 원입니다. [1]", 
    "citations": [
        {"number": 1, 
         "doc-id": "R023", 
         "title": "스마트 가로등 통합관제", 
         "page": 12, 
         "quote": null
        }
    ], 
    "options": [], 
    "created-at": "2026-12-19T10:00:05+09:00"
}

```

#### event: result, type: answer

**Case 1: 본문 검색 답변** "그 사업 보안 요구사항 정리해줘"

> 여기부터는 `event`필드는 생략, `data`필드만 표현했습니다. 

```json
{
  "message-id": "m_104",
  "role": "assistant",
  "type": "answer",
  "content": "보안 요구사항은 다음과 같습니다.\n\n- 개인정보는 암호화해 저장해야 합니다. [1]\n- 관리자 접속에는 2단계 인증을 적용해야 합니다. [2]",
  "citations": [
    {
      "number": 1,
      "doc-id": "R023",
      "title": "스마트 가로등 통합관제",
      "page": 31,
      "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다."
    },
    {
      "number": 2,
      "doc-id": "R023",
      "title": "스마트 가로등 통합관제",
      "page": 32,
      "quote": "관리자 계정은 2단계 인증을 적용하여야 한다."
    }
  ],
  "options": [],
  "created-at": "2026-12-19T10:02:10+09:00"
}
```

**Case 2: summary 기반 답변** "스마트 가로등 사업 예산 얼마야?"

```json
{
  "message-id": "m_102",
  "role": "assistant",
  "type": "answer",
  "content": "예산은 3억 5천만 원입니다. [1]",
  "citations": [
    {
      "number": 1,
      "doc-id": "R023",
      "title": "스마트 가로등 통합관제",
      "page": 12,
      "quote": null
    }
  ],
  "options": [],
  "created-at": "2026-12-19T10:00:05+09:00"
}
```

**Case 3: 여러 공고 비교** "두 사업 예산 비교해줘"

```json
{
  "message-id": "m_106",
  "role": "assistant",
  "type": "answer",
  "content": "유지보수 사업의 예산이 1억 3천만 원 더 많습니다.\n\n| 공고 | 예산 |\n| --- | --- |\n| 스마트 가로등 통합관제 | 3억 5천만 원 [1] |\n| 스마트 가로등 유지보수 | 4억 8천만 원 [2] |",
  "citations": [
    {
      "number": 1,
      "doc-id": "R023",
      "title": "스마트 가로등 통합관제",
      "page": 12,
      "quote": null
    },
    {
      "number": 2,
      "doc-id": "R031",
      "title": "스마트 가로등 유지보수",
      "page": 8,
      "quote": null
    }
  ],
  "options": [],
  "created-at": "2026-12-19T10:03:40+09:00"
}
```

**Case 4: 조건에 맞는 공고 목록** "1월 10일까지 마감하는 가로등 공고 보여줘"

```json
{
  "message-id": "m_108",
  "role": "assistant",
  "type": "answer",
  "content": "조건에 맞는 공고는 2건입니다.\n\n1. 스마트 가로등 통합관제 (1월 5일 마감) [1]\n2. 스마트 가로등 유지보수 (1월 7일 마감) [2]",
  "citations": [
    {
      "number": 1,
      "doc-id": "R023",
      "title": "스마트 가로등 통합관제",
      "page": null,
      "quote": null
    },
    {
      "number": 2,
      "doc-id": "R031",
      "title": "스마트 가로등 유지보수",
      "page": null,
      "quote": null
    }
  ],
  "options": [],
  "created-at": "2026-12-19T10:05:00+09:00"
}
```

**Case 5: 조건에 맞는 공고 없음** "예산 100억 넘는 가로등 공고 있어?"

```json
{
  "message-id": "m_110",
  "role": "assistant",
  "type": "answer",
  "content": "조건에 맞는 공고가 없습니다. 예산 범위를 넓혀서 다시 찾아볼까요?",
  "citations": [],
  "options": [],
  "created-at": "2026-12-19T10:06:00+09:00"
}
```

**Case 6: 계산이 들어간 답변** "마감까지 며칠 남았어?"

```json
{
  "message-id": "m_112",
  "role": "assistant",
  "type": "answer",
  "content": "제출 마감은 2027년 1월 5일 17시이고, 오늘부터 17일 남았습니다. [1]",
  "citations": [
    {
      "number": 1,
      "doc-id": "R023",
      "title": "스마트 가로등 통합관제",
      "page": 3,
      "quote": null
    }
  ],
  "options": [],
  "created-at": "2026-12-19T10:07:00+09:00"
}
```

**Case 7: 출처가 필요 없는 답변** "안녕"

```json
{
  "message-id": "m_114",
  "role": "assistant",
  "type": "answer",
  "content": "안녕하세요. 찾으시는 입찰 공고나 궁금한 내용을 말씀해 주세요.",
  "citations": [],
  "options": [],
  "created-at": "2026-12-19T10:08:00+09:00"
}
```

#### event: result, type: clarification

**Case 8: 선택지가 있는 clarification** "가로등 사업 마감 언제야?"

```json
{
  "message-id": "m_116",
  "role": "assistant",
  "type": "clarification",
  "content": "어느 공고를 말씀하시는 건가요?",
  "citations": [],
  "options": [
    "R023: 스마트 가로등 통합관제",
    "R031: 스마트 가로등 유지보수"
  ],
  "created-at": "2026-12-19T10:09:00+09:00"
}
```

**Case 9: 선택지가 없는 clarification** "그 공고 요약해줘"

```json
{
  "message-id": "m_118",
  "role": "assistant",
  "type": "clarification",
  "content": "어느 공고를 요약할까요? 기관명이나 사업명을 알려 주세요.",
  "citations": [],
  "options": [],
  "created-at": "2026-12-19T10:10:00+09:00"
}
```

#### event: result, type: abstain

**Case 10: 관련 내용 없음** "그 사업 작년 낙찰자 누구야?"

```json
{
  "message-id": "m_120",
  "role": "assistant",
  "type": "abstain",
  "content": "공고 문서에서 관련 내용을 찾지 못했습니다.",
  "citations": [],
  "options": [],
  "created-at": "2026-12-19T10:11:00+09:00"
}
```

**Case 11: tool 호출 한도(6회) 도달**

```json
{
  "message-id": "m_122",
  "role": "assistant",
  "type": "abstain",
  "content": "여러 번 찾아봤지만 답변에 충분한 정보를 모으지 못했습니다. 질문을 나눠서 다시 물어봐 주세요.",
  "citations": [],
  "options": [],
  "created-at": "2026-12-19T10:12:00+09:00"
}
```

**Case 12: citation 검사 2회 실패**

```json
{
  "message-id": "m_124",
  "role": "assistant",
  "type": "abstain",
  "content": "출처를 확인할 수 없어 답변하지 않았습니다. 질문을 바꿔서 다시 물어봐 주세요.",
  "citations": [],
  "options": [],
  "created-at": "2026-12-19T10:13:00+09:00"
}
```

#### event: error (stream 시작 후)

**Case 13: 답변 생성 실패**

```json
{
  "code": "AGENT_FAILED",
  "message": "답변을 만들지 못했습니다. 다시 시도해 주세요."
}
```

#### HTTP error (stream 시작 전, `application/json`)

**Case 14: login하지 않음 (401 Unauthorized)**

```json
{
  "code": "NOT_AUTHENTICATED",
  "message": "로그인이 필요합니다."
}
```

**Case 15: conversation 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "대화를 찾을 수 없습니다."
}
```

**Case 16: 앞 질문 처리 중 (409 Conflict)**

```json
{
  "code": "CONVERSATION_BUSY",
  "message": "앞 질문에 답변하는 중입니다. 답변이 끝난 뒤 다시 보내 주세요."
}
```

**Case 17: 빈 질문 (422 Unprocessable Entity)**

```json
{
  "code": "INVALID_INPUT",
  "message": "질문을 입력해 주세요."
}
```

**Case 18: server 내부 오류 (500 Internal Server Error)**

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
  participant SQLite@{ "type": "database" }
  User->>Web: 질문 입력
  Web->>API: POST /conversations/c_7/messages
  activate API
  alt stream 시작 전 실패
    API-->>Web: 401, 404, 409, 422, 500 JSON
    Web-->>User: error message 표시
  else stream 시작
    API->>SQLite: user message 저장
    API->>Agent: run (thread_id = c_7)
    loop node 또는 tool이 바뀔 때마다
      Agent-->>API: 진행 상태
      API-->>Web: event: status
      Web-->>User: 진행 문구 표시
    end
    alt answer
      Agent-->>API: verify를 통과한 답변, citations
      API->>SQLite: assistant message 저장
      API-->>Web: event: result (answer)
      Web-->>User: 답변과 [1] 표시
    else clarification
      Agent-->>API: interrupt (question, options)
      API->>SQLite: assistant message 저장
      API-->>Web: event: result (clarification)
      Web-->>User: 질문과 options button 표시
    else abstain
      Agent-->>API: abstain
      API->>SQLite: assistant message 저장
      API-->>Web: event: result (abstain)
      Web-->>User: 안내 문구 표시
    else 답변 생성 실패
      Agent-->>API: exception
      API-->>Web: event: error (AGENT_FAILED)
      Web-->>User: error message와 재시도 button 표시
    else connection 끊김
      Web--xAPI: disconnect
      Note over API,SQLite: run 중단, assistant message 저장 안 함
    end
  end
  deactivate API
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
    User->>Web: "R023: 스마트 가로등 통합관제" 클릭
  else 직접 입력
    User->>Web: "통합관제 쪽이요" 입력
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

## 7. GET /documents/{docId}/raw

### Description

공고 문서를 PDF로 반환합니다. 원본이 hwp, hwpx이면 변환된 PDF를 반환합니다.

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
  participant Disk@{ "type": "database" }
  User->>Web: citation [1] 클릭
  Web->>API: GET /documents/R023/raw
  API->>Disk: R023의 PDF 읽기
  Disk-->>API: PDF
  API-->>Web: 200 application/pdf
  alt page가 12
    Web-->>User: PDF 12 page 표시
  else page가 null
    Web-->>User: PDF 첫 page 표시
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
| conversations[].conversation-id | conversation 식별자 | String | ❌ | c_7 |
| conversations[].title | 첫 질문의 앞 30자 | String | ❌ | 스마트 가로등 사업 예산 얼마야? |
| conversations[].updated-at | 마지막 message 시각 | String | ❌ | 2026-12-19T10:13:00+09:00 |

**Case 1: 성공 (200 OK)**

```json
{
  "conversations": [
    {
      "conversation-id": "c_7",
      "title": "스마트 가로등 사업 예산 얼마야?",
      "updated-at": "2026-12-19T10:13:00+09:00"
    },
    {
      "conversation-id": "c_5",
      "title": "클라우드 전환 요구하는 공고 있어?",
      "updated-at": "2026-12-18T16:20:00+09:00"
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
  participant SQLite@{ "type": "database" }
  User->>Web: 채팅 화면 접속
  Web->>API: GET /conversations
  API->>SQLite: 내 conversation 조회
  SQLite-->>API: 최대 50개
  API-->>Web: 200 OK
  Web-->>User: sidebar에 표시
```

---

## 9. GET /conversations/{conversationId}/messages

### Description

conversation의 message를 최신 page부터 cursor pagination으로 조회합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Query Parameter

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| before | String | X | 이 `message-id`보다 오래된 message를 조회. 없으면 가장 최신 page |
| limit | Integer | X | 한 번에 조회할 message 개수(page 크기). 1~100, 기본값 20 |

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| messages | [Message](#6-post-conversationsconversationidmessages) 목록. page 안에서는 오래된 순 | Array | ❌ | Case 1 참고 |
| has-more | 더 오래된 message가 있는지 여부 | Boolean | ❌ | true |

**Case 1: 최신 page (200 OK)** `GET /api/conversations/c_7/messages?limit=2`

```json
{
  "messages": [
    {
      "message-id": "m_103",
      "role": "user",
      "type": null,
      "content": "그 사업 보안 요구사항 정리해줘",
      "citations": [],
      "options": [],
      "created-at": "2026-12-19T10:02:00+09:00"
    },
    {
      "message-id": "m_104",
      "role": "assistant",
      "type": "answer",
      "content": "보안 요구사항은 다음과 같습니다.\n\n- 개인정보는 암호화해 저장해야 합니다. [1]\n- 관리자 접속에는 2단계 인증을 적용해야 합니다. [2]",
      "citations": [
        {
          "number": 1,
          "doc-id": "R023",
          "title": "스마트 가로등 통합관제",
          "page": 31,
          "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다."
        },
        {
          "number": 2,
          "doc-id": "R023",
          "title": "스마트 가로등 통합관제",
          "page": 32,
          "quote": "관리자 계정은 2단계 인증을 적용하여야 한다."
        }
      ],
      "options": [],
      "created-at": "2026-12-19T10:02:10+09:00"
    }
  ],
  "has-more": true
}
```

**Case 2: 이전 page (200 OK)** `GET /api/conversations/c_7/messages?limit=2&before=m_103`

```json
{
  "messages": [
    {
      "message-id": "m_101",
      "role": "user",
      "type": null,
      "content": "스마트 가로등 사업 예산 얼마야?",
      "citations": [],
      "options": [],
      "created-at": "2026-12-19T10:00:00+09:00"
    },
    {
      "message-id": "m_102",
      "role": "assistant",
      "type": "answer",
      "content": "예산은 3억 5천만 원입니다. [1]",
      "citations": [
        {
          "number": 1,
          "doc-id": "R023",
          "title": "스마트 가로등 통합관제",
          "page": 12,
          "quote": null
        }
      ],
      "options": [],
      "created-at": "2026-12-19T10:00:05+09:00"
    }
  ],
  "has-more": false
}
```

**Case 3: clarification에 답하기 전 (200 OK)** 마지막 message가 clarification이면 options button을 표시

```json
{
  "messages": [
    {
      "message-id": "m_115",
      "role": "user",
      "type": null,
      "content": "가로등 사업 마감 언제야?",
      "citations": [],
      "options": [],
      "created-at": "2026-12-19T10:08:55+09:00"
    },
    {
      "message-id": "m_116",
      "role": "assistant",
      "type": "clarification",
      "content": "어느 공고를 말씀하시는 건가요?",
      "citations": [],
      "options": [
        "R023: 스마트 가로등 통합관제",
        "R031: 스마트 가로등 유지보수"
      ],
      "created-at": "2026-12-19T10:09:00+09:00"
    }
  ],
  "has-more": true
}
```

**Case 4: 답변 없이 끝난 질문 (200 OK)** `AGENT_FAILED` 또는 connection 끊김

```json
{
  "messages": [
    {
      "message-id": "m_125",
      "role": "user",
      "type": null,
      "content": "평가 배점표 보여줘",
      "citations": [],
      "options": [],
      "created-at": "2026-12-19T10:14:00+09:00"
    }
  ],
  "has-more": true
}
```

**Case 5: message 없음 (200 OK)**

```json
{
  "messages": [],
  "has-more": false
}
```

**Case 6: conversation 없음 (404 Not Found)**

```json
{
  "code": "NOT_FOUND",
  "message": "대화를 찾을 수 없습니다."
}
```

**Case 7: 잘못된 before 또는 limit (422 Unprocessable Entity)**

```json
{
  "code": "INVALID_INPUT",
  "message": "요청 값이 올바르지 않습니다."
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
  participant SQLite@{ "type": "database" }
  User->>Web: sidebar에서 conversation 선택
  Web->>API: GET /conversations/c_7/messages
  API->>SQLite: 최신 message 조회
  SQLite-->>API: messages
  API-->>Web: 200 m_85 ~ m_104, has-more: true
  Web-->>User: 최신 message 표시
  loop has-more가 true인 동안
    User->>Web: 맨 위로 scroll
    Web->>API: GET /conversations/c_7/messages?before=m_85
    API->>SQLite: before보다 오래된 message 조회
    SQLite-->>API: messages
    API-->>Web: 200 m_65 ~ m_84, has-more
    Web-->>User: 목록 위에 추가
  end
```

---

## 10. GET /documents/{docId}/metadata

### Description

공고의 기본 정보를 조회합니다.

### Request Header

| 필드 명 | 타입 | 필수 여부 | 설명 |
| --- | --- | --- | --- |
| Cookie | String | O | `session=...` |

### Request Body

없음

### Response

| key | 설명 및 제약조건 | value 타입 | Nullable | 예시 |
| --- | --- | --- | --- | --- |
| doc-id | 공고 식별자 | String | ❌ | R023 |
| notice-number | 나라장터 공고번호 | String | ⭕ | 20261201234 |
| title | 사업명 | String | ❌ | 스마트 가로등 통합관제 |
| organization | 발주기관 | String | ❌ | 가온시청 |
| budget | 사업 금액(원). 0, 1 같은 무효값은 null | Integer | ⭕ | 350000000 |
| published-at | 공개 시각 | String | ❌ | 2026-12-01T09:30:00+09:00 |
| deadline-at | 입찰 마감 시각 | String | ⭕ | 2027-01-05T17:00:00+09:00 |

**Case 1: 성공 (200 OK)**

```json
{
  "doc-id": "R023",
  "notice-number": "20261201234",
  "title": "스마트 가로등 통합관제",
  "organization": "가온시청",
  "budget": 350000000,
  "published-at": "2026-12-01T09:30:00+09:00",
  "deadline-at": "2027-01-05T17:00:00+09:00"
}
```

**Case 2: 일부 값이 없는 공고 (200 OK)**

```json
{
  "doc-id": "R047",
  "notice-number": null,
  "title": "학사정보시스템 고도화",
  "organization": "나래대학교",
  "budget": null,
  "published-at": "2026-12-03T00:00:00+09:00",
  "deadline-at": null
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
  participant SQLite@{ "type": "database" }
  User->>Web: 공고 화면 열기
  Web->>API: GET /documents/R023/metadata
  API->>SQLite: metadata 조회
  SQLite-->>API: metadata
  API-->>Web: 200 OK
  Web-->>User: 공고 기본 정보 표시
```

---

## 11. GET /documents/{docId}/summary

### Description

공고의 핵심 항목과 출처 page를 조회합니다.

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
  participant SQLite@{ "type": "database" }
  User->>Web: 공고 화면 열기
  par metadata
    Web->>API: GET /documents/R023/metadata
    API-->>Web: 200 OK
  and summary
    Web->>API: GET /documents/R023/summary
    API->>SQLite: summary 조회
    alt summary 있음
      SQLite-->>API: items
      API-->>Web: 200 OK
      Web-->>User: 왼쪽 summary, 오른쪽 PDF
    else summary 없음
      SQLite-->>API: 없음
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

- [ ] API base path와 local port: `/api`, `8080` (현재 설정 그대로)
- [ ] 인증 방식: cookie (`credentials: 'include'` 그대로)
- [ ] error 형식: `{ code, message }` (`ApiError` 그대로)
- [ ] API spec 공유: 합의 전에는 이 문서, 구현 후에는 FastAPI의 `/openapi.json`
- [ ] health check: `GET /api/health`

Frontend에 추가로 필요한 작업입니다.

- [ ] kebab-case key는 `message['message-id']`처럼 bracket notation으로 읽기
- [ ] SSE를 읽는 함수 추가: 현재 `apiClient`는 body를 끝까지 받은 뒤 반환함
- [ ] `content`의 Markdown rendering (table 포함)
- [ ] PDF viewer 방식 결정: 지정한 page로 이동할 수 있어야 함

### RAG

- [ ] `doc-id` 형식 확정 (예: `R023`)
- [ ] `doc-id`로 PDF 파일을 찾는 규칙 확정
- [ ] chunk와 summary의 `page`는 화면에 표시하는 PDF의 page 번호(1부터)로 저장
- [ ] `budget`의 VAT 포함 기준 확정
