# RFP Insight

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


프로젝트는 두 가지 시나리오를 기반으로 개발한다.


## 03. Development Strategy

| 구분 | Scenario B | Scenario A |
| --- | --- | --- |
| 개발 순서 | 1차 개발 | 2차 확장 |
| Embedding | 외부 API 기반 | Hugging Face 모델 기반 |
| LLM | 외부 API 기반 | Hugging Face 모델 기반 |
| 모델 실행 환경 | 외부 API 서비스 | GCP VM |
| 개발 목적 | 핵심 RAG 기능 구현 및 검증 | 자체 모델 기반 RAG 시스템 확장 |

- 시나리오 B를 우선 구현한 후 시나리오 A로 확장한다.
- 문서 파싱, 텍스트 분할, 검색 및 Agent 등의 **공통 기능**은 재사용하고, LLM과 Embedding 모듈은 **모델 및 서비스** 교체가 가능한 구조로 설계한다.

## 04. Getting Started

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

## 05. Data & Security

본 Repository는 Public Repository이므로 다음 정보는 업로드하지 않는다.

- API Key 및 실제 환경변수 값(`.env`)
- 비밀번호 및 인증정보
- 개인정보 및 비공개 RFP 문서
- 원본 및 전처리 데이터
- 모델 가중치 및 벡터 인덱스

제외 대상 파일은 `.gitignore`를 통해 관리하며, 커밋 전 변경 파일 및 민감정보 포함 여부를 확인한다.

## 06. Contributing Guide

Branch Naming Convention, Commit Convention, Pull Request 작성 및 병합 절차 등 세부 협업 기준은 아래 문서를 참고한다.

- [CONTRIBUTING.md](CONTRIBUTING.md)
- [개발환경 및 JupyterHub 개인 커널 안내](docs/development.md)
- [GCP VM·JupyterHub 읽기 전용 정보 수집](docs/environment-inspection.md)
- [API 계약 문서](docs/API.md)