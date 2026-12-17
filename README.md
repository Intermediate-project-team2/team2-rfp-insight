# team2-rfp-insight

RFP 문서의 정보 추출, 요약 및 질의응답을 위한 RAG 기반 AI 시스템

## 개발 상태

외부 LLM 및 Embedding API 기반 RAG(Scenario B)를 먼저 개발하고,
GCP VM 및 Hugging Face 모델 기반 실행(Scenario A)으로 확장합니다.
LLM, Embedding 모델, Vector DB는 아직 선정하지 않았습니다.
현재 실행 범위는 API Key가 필요 없는 로컬 개발환경 점검입니다.

작업 브랜치 → `develop`은 **Merge commit**으로 개별 커밋과 병합 이력을 보존합니다.
`develop` → `main`은 검증 후 **Squash merge**로 결과를 통합합니다.

## 설치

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

## 설정 및 실행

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

## 개발 및 JupyterHub

- [개발환경·의존성·개인 커널 운영](docs/development.md)
- [GCP VM·JupyterHub 읽기 전용 정보 수집](docs/environment-inspection.md)
- [협업 가이드](CONTRIBUTING.md)

`develop`·`main` 대상 PR에는 Python 3.12 테스트·의존성·CLI를 점검하는
GitHub Actions 구성을 제공합니다. 실행 범위는 [PR 자동 점검](docs/development.md#pr-자동-점검)을 참고하세요.

작업 브랜치는 최신 `develop`에서 생성하며, `main`과 `develop`에 직접 Push하지 않습니다.
`develop`·`main` 대상 PR은 작성자 외 팀원 최소 1명의 승인 후 병합합니다.
승인 후 새 커밋을 추가하면 기존 승인이 무효화되므로 다시 리뷰를 받아야 합니다.
API Key, 인증정보, 비공개 RFP 문서 및 Notebook의 민감한 실행 출력은 커밋하지 않습니다.
GCP VM 및 JupyterHub 서버에서의 실제 동작 검증은 서버 정보 제공 후 진행합니다.
