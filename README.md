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

## 03. Development Strategy

프로젝트는 두 가지 시나리오를 기반으로 개발한다.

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

### Configuration & Local Check

`.env.example`을 같은 폴더의 `.env`로 복사합니다. 서버를 실행하려면 `.env`의 `RFP_SESSION_SECRET`에 직접 만든 값을 넣습니다(만드는 명령은 `.env.example`에 있음).
기본값으로 점검할 때는 `.env` 없이도 실행할 수 있습니다.

```bash
python -m src check
python -m pip check
python -m pytest
```

설정값, 점검 결과, PR 자동 점검, JupyterHub 개인 커널은 [개발환경 운영](docs/development.md)을 참고합니다.

### Current Status

현재는 공통 개발환경, API 없는 로컬 점검 CLI, CI 및 읽기 전용 환경 정보 수집 도구가 구성되어 있다.
앞서 소개한 RAG 기능과 모델 연결은 개발 목표이며, 아직 구현·검증 완료된 기능을 의미하지 않는다.

## 05. Documents

- [협업 가이드](CONTRIBUTING.md): 브랜치, 커밋, PR, 보안 규칙
- [아키텍처](docs/ARCHITECTURE.md): 기술 스택, 폴더 구조, 의존 방향, 설계 결정
- [API 계약](docs/API.md): 프론트엔드와 합의한 요청·응답 형식
- [개발환경 운영](docs/development.md): 의존성, PR 자동 점검, 설정, JupyterHub 개인 커널
- [서버 정보 수집](docs/environment-inspection.md): GCP VM·JupyterHub 점검 스크립트 사용법
- [로컬 모델 서버](docs/local-models.md): 팀 VM에 vLLM으로 LLM(Qwen3.5-9B)과 임베딩 모델(PIXIE-Rune-v1.5) 띄우기, 점검, 팀 코드에서 부르기
- [구조 기반 청킹 실험 로드맵과 실행 방법](CHUNKING_EXPERIMENT_ROADMAP.md)
- [실험 가이드](docs/EXPERIMENT.md): gcloud, ssh 터널링, VM chroma 접근 가이드
