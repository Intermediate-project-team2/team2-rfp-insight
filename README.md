# RFP Insight

RFP 문서의 정보 추출, 요약 및 질의응답을 위한 RAG 기반 AI 시스템

## 01. Project Overview

### 프로젝트 개요

**RAG 시스템을 구축하여 복잡한 형태의 기업 및 정부 제안요청서(RFP) 내용을 효과적으로 추출하고 요약하여 필요한 정보를 제공**하는 서비스를 개발한다.

### 프로젝트 팀

| 구분          | 내용                     |
| ----------- | ---------------------- |
| 팀명          | [팀명]                   |
| 팀원 & 일일협업일지 | [팀원 6명 이름 및 일일협업일지 링크] |

## 02. Key Features

본 프로젝트의 주요 구현 목표는 다음과 같다.

| 기능                     | 설명                          |
| ---------------------- | --------------------------- |
| Document Parsing       | RFP 문서의 텍스트 및 주요 정보 추출      |
| Text Chunking           | 문서의 구조와 의미를 고려한 텍스트 분할      |
| Embedding              | 문서 및 질의의 벡터 변환              |
| Information Retrieval  | 사용자 질의와 관련된 문서 정보 검색        |
| Information Extraction | RFP 문서 내 주요 요구사항 및 핵심 정보 추출 |
| Document Summarization | 문서의 주요 내용 요약                |
| Question Answering     | 검색된 문서 정보를 기반으로 질의응답 수행     |
| AI Agent               | 사용자 요청에 따른 도구 선택 및 작업 수행    |

## 03. System Architecture

### RAG Pipeline

아래는 프로젝트의 개념적 시스템 구성이다.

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

### Development Strategy

프로젝트는 두 가지 시나리오를 기반으로 개발한다.

| 구분        | Scenario B        | Scenario A          |
| --------- | ----------------- | ------------------- |
| 개발 순서     | 1차 개발             | 2차 확장               |
| LLM       | 외부 API 기반         | Hugging Face 모델 기반  |
| Embedding | 외부 API 기반         | Hugging Face 모델 기반  |
| 모델 실행 환경  | 외부 API 서비스        | GCP VM              |
| 개발 목적     | 핵심 RAG 기능 구현 및 검증 | 자체 모델 기반 RAG 시스템 확장 |

시나리오 B를 우선 구현한 후 시나리오 A로 확장한다.

문서 파싱, 텍스트 분할, 검색 및 Agent 등의 공통 기능은 재사용하고, LLM과 Embedding 모듈은 모델 및 서비스 교체가 가능한 구조로 설계한다.

## 04. Tech Stack

| Category                   | Technology                  |
| -------------------------- | --------------------------- |
| Programming Language       | Python 3.12                 |
| Package Management         | pip                         |
| Virtual Environment        | 개인별 venv (`.venv`)        |
| Development Infrastructure | Google Cloud Platform (GCP) |
| Development Environment    | VSCode / JupyterHub         |
| Model Platform             | Hugging Face (Scenario A)   |
| LLM                        | 선정 예정                       |
| Embedding Model            | 선정 예정                       |
| Vector Database            | 선정 예정                       |
| Version Control            | Git / GitHub                |

## 05. Repository Structure

```
team2-rfp-insight/
├── .github/                  # GitHub 협업 설정
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
│       └── python-ci.yml      # PR 자동 점검
│
├── src/                      # 핵심 소스 코드
│   ├── __main__.py           # 로컬 환경 점검 CLI
│   ├── config.py             # 설정 로딩
│   ├── parsers/              # 문서 파싱
│   ├── chunking/             # 텍스트 분할
│   ├── embeddings/           # 임베딩 모델 연동
│   ├── vectorstore/          # 벡터 데이터 저장 및 관리
│   ├── retrieval/            # 관련 문서 검색
│   ├── llm/                  # LLM 연동 및 응답 생성
│   ├── agents/               # Agent 구현
│   │   └── tools/            # Agent 도구
│   ├── pipelines/            # 기능 통합 및 실행 흐름
│   └── utils/                # 공통 유틸리티
│
├── configs/                  # 모델 및 실행 설정
│
├── data/                     # 데이터 관리
│   ├── raw/                  # 원본 문서
│   ├── processed/            # 파싱 및 전처리 결과
│   └── vectorstore/          # 벡터 인덱스
│
├── notebooks/                # 실험 및 연구
├── tests/                    # 기능 테스트
├── evaluation/               # RAG 성능 평가
├── scripts/                  # 실행 및 자동화 스크립트
├── docs/                     # 기술 문서 및 개발 가이드
│   ├── API.md                # API 계약 문서
│   ├── development.md        # 개발환경 및 개인 커널 안내
│   └── environment-inspection.md # 읽기 전용 환경 정보 수집 안내
│
├── .gitignore                # Git 추적 제외 규칙
├── .python-version           # Python 버전 기준
├── .env.example              # 인증정보 없는 설정 예제
├── requirements.txt          # 실행 의존성
├── requirements-dev.txt      # 개발 및 커널 의존성
├── pytest.ini                # 테스트 설정
├── CONTRIBUTING.md           # 프로젝트 협업 가이드
└── README.md                 # 프로젝트 소개
```

### Directory Management

- `src/`: 재사용 가능한 핵심 기능 및 모듈을 관리한다.
- `notebooks/`: 개별 기능 검증, 데이터 분석 및 모델 실험에 활용한다.
- `tests/`: 구현된 기능의 정상 작동 여부를 검증한다.
- `evaluation/`: 검색 및 응답 생성 성능을 평가한다.
- `configs/`: 모델, 시나리오 및 실행 환경별 설정을 관리한다.
- `data/`: 실제 데이터는 개발환경에서 별도로 관리하며, GitHub에는 폴더 구조만 공유한다.
- `docs/`: 시스템 설계, 기술 검토 및 개발환경 관련 문서를 관리한다.

## 06. Getting Started

### Clone Repository

```bash
git clone https://github.com/Intermediate-project-team2/team2-rfp-insight.git
cd team2-rfp-insight
```

### Development Branch

프로젝트 개발은 `develop` Branch를 기준으로 진행한다.

```bash
git switch develop
git pull --ff-only origin develop
```

### Python & Virtual Environment

Python 3.12의 최신 보안 패치 버전을 준비하고 저장소 루트에서 실행합니다.
`.python-version`은 공통 버전 표시이며 Python을 자동 설치하지 않습니다.
팀원마다 독립적인 Git 작업 폴더와 `.venv`를 사용합니다.

Linux / macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

아래 예시의 `python`은 `.venv`의 Python을 뜻합니다. PowerShell에서는
활성화 대신 `.\.venv\Scripts\python.exe`로 실행할 수 있습니다.
실행 기능만 필요하면 `requirements-dev.txt` 대신 `requirements.txt`를 설치합니다.

### Configuration & Local Check

`.env.example`을 같은 폴더의 `.env`로 복사합니다.
기본값으로 점검할 때는 `.env` 없이도 실행할 수 있습니다.

```bash
python -m src check
python -m pip check
python -m pytest
```

정상 점검의 종료 코드는 `0`, 잘못된 설정이나 Python 버전의 종료 코드는 `1`입니다.
이 명령은 외부 API를 호출하거나 데이터·인덱스를 생성하지 않습니다.
RAG 처리와 모델 연결의 정상 동작을 검증하는 명령은 아닙니다.

설정 우선순위는 프로세스 환경변수 → `.env` → 기본값입니다.
`RFP_DATA_DIR`의 기본값은 저장소 루트 기준 `data`, `RFP_LOG_LEVEL`은 `INFO`입니다.
로그 수준은 설정 유효성만 검사하며 아직 애플리케이션 로깅은 구성하지 않았습니다.
다른 설정 파일은 `python -m src check --env-file <파일경로>`로 선택합니다.
설정값이나 인증정보를 CLI 출력에 표시하지 않습니다.

### Current Status & CI

현재는 공통 개발환경, API 없는 로컬 점검 CLI, CI 및 읽기 전용 환경 정보 수집 도구가 구성되어 있다.
앞서 소개한 RAG 기능과 모델 연결은 개발 목표이며, 아직 구현·검증 완료된 기능을 의미하지 않는다.

`develop`·`main` 대상 PR에서는 Python 3.12 환경에서 의존성 설치 후
`pip check`, 테스트 및 예제 설정을 사용한 CLI 점검을 자동 실행한다.
자세한 내용은 [PR 자동 점검](docs/development.md#pr-자동-점검)을 참고한다.

JupyterHub 개인 커널 등록은 [개발환경 안내](docs/development.md)를 참고한다.
실제 GCP VM·JupyterHub 서버의 설치 및 실행 검증은 서버 정보를 제공받은 후 별도로 진행한다.

## 07. Collaboration

### Branch Strategy

| Branch    | Purpose                        |
| --------- | ------------------------------ |
| main      | 검증된 코드 및 최종 결과물 관리             |
| develop   | 기능 개발 및 통합 테스트(Default Branch) |
| 작업 Branch | 기능 개발, 오류 수정 및 문서 관리           |

```mermaid
flowchart LR
    A[Task Branch] -->|Merge commit| B[develop]
    B -->|Squash merge| C[main]
```

- 모든 작업 Branch는 최신 `develop`을 기준으로 생성한다.
- 작업 완료 후 `develop`을 대상으로 Pull Request를 생성한다.
- PR 작성자 외 팀원 최소 1명의 승인 이후 병합한다.
- 작업 Branch → `develop`은 Create a merge commit으로 개별 커밋과 병합 이력을 보존한다.
- `develop` → `main`은 통합 검증 후 Squash and merge로 결과를 통합한다.
- 승인 후 검토 대상 변경 내용이 달라지면 재승인이 필요하며, 미해결 리뷰 대화는 병합 전에 해결한다.
- `main` 및 `develop`에 직접 Push하지 않는다. Force push 및 두 브랜치의 삭제를 금지한다.

### Data & Security

본 Repository는 Public Repository이므로 다음 정보는 업로드하지 않는다.

- API Key 및 실제 환경변수 값(`.env`)
- 비밀번호 및 인증정보
- 개인정보 및 비공개 RFP 문서
- 원본 및 전처리 데이터
- 모델 가중치 및 벡터 인덱스

제외 대상 파일은 `.gitignore`를 통해 관리하며, 커밋 전 변경 파일 및 민감정보 포함 여부를 확인한다.

### Contributing Guide

Branch Naming Convention, Commit Convention, Pull Request 작성 및 병합 절차 등 세부 협업 기준은 아래 문서를 참고한다.

[CONTRIBUTING.md](./CONTRIBUTING.md)

- [개발환경 및 JupyterHub 개인 커널 안내](docs/development.md)
- [GCP VM·JupyterHub 읽기 전용 정보 수집](docs/environment-inspection.md)
- [API 계약 문서](docs/API.md)
