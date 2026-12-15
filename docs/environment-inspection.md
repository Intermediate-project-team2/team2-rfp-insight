# GCP VM·JupyterHub 정보 수집

## 실행 방법

`scripts/inspect_environment.py`는 Python 3.8 이상과 표준 라이브러리만 사용합니다.
프로젝트 의존성 설치나 `.venv` 생성 없이 실행할 수 있습니다. 공통 개발 버전은
계속 Python 3.12이며, 기존 서버 환경을 조사하기 위해 다른 Python에서도 실행할 수 있습니다.
로컬 실행은 Python 3.12·3.13에서 검증했습니다. 그 밖의 버전은 서버에서 추가 확인합니다.

저장소 루트에서 본인 계정으로 실행합니다. `sudo`나 인증정보 인수는 필요하지 않습니다.

```bash
python3 -I -B scripts/inspect_environment.py
```

프로젝트 가상환경을 따로 조사하려면 같은 파일을 해당 Python으로 실행합니다.

```bash
.venv/bin/python -I -B scripts/inspect_environment.py
```

`-I`는 사용자 site-packages·`PYTHONPATH`의 영향을 줄이고, `-B`는 Python의
바이트코드 캐시 생성을 막습니다. 스크립트도 직접 실행 시 바이트코드 생성을 비활성화합니다.
`-I` 때문에 사용자 site-packages에만 설치된 패키지는 보고서에 나타나지 않을 수 있습니다.
스크립트를 단독 파일로 옮겨도 동작합니다. 프로젝트의 `src`를 import하지 않습니다.

## 어디에서 실행할지

| 실행 위치 | 확인할 범위 | 주의할 해석 |
|---|---|---|
| VM 호스트의 개인 SSH 터미널 | 호스트 OS·하드웨어·해당 Python | 호스트 결과가 사용자 컨테이너 환경을 뜻하지 않음 |
| JupyterHub 사용자의 JupyterLab 터미널 | 사용자 서버·컨테이너의 환경 | 터미널의 Python과 선택한 Notebook 커널은 다를 수 있음 |
| 프로젝트 `.venv` | Python 3.12·커널 패키지 설치 상태 | Hub 관리 환경의 패키지가 없을 수 있음 |
| Hub 관리 Python 환경 | Hub·Spawner 패키지 버전 | 관리자만 기존 환경에서 실행. 권한 상승이나 환경 변경 불필요 |

JupyterLab 터미널의 `python3`가 선택한 Notebook 커널과 다를 때는 Notebook에서
다음처럼 현재 커널의 Python으로 실행합니다. 파일 경로는 본인의 실제 위치로 바꿉니다.

```python
import subprocess
import sys

subprocess.run(
    [sys.executable, "-I", "-B", "/path/to/inspect_environment.py"],
    check=True,
)
```

호스트 접근이나 Hub 관리 환경 접근이 불가능하면 가능한 위치의 결과만 수집하고
접근할 수 없는 범위를 알려주세요. 다른 사용자의 파일이나 관리 환경을 조사하지 않습니다.

## 수집 항목과 해석

- OS 종류, Linux 배포판 ID·숫자 버전, CPU 아키텍처·논리 CPU 개수
- Linux에서 보이는 총 메모리(KiB), GCE DMI 표식 일치 여부
- 현재 Python 버전·구현·가상환경 여부, `venv`·`ensurepip` 모듈 존재 여부
- `python3.12` 명령의 PATH 내 존재 여부
- 현재 Python에서 보이는 pip·Jupyter·대표 Spawner 배포 패키지의 설치 여부·숫자 기반 버전
- Hub 세션 환경변수의 존재 여부, 대표 컨테이너 표식 파일의 존재 여부
- `gcloud`·`nvidia-smi`·`docker`·`kubectl` 명령의 PATH 내 존재 여부

`null`은 미확인·미지원·조회 실패 또는 출력 허용 형식이 아님을 뜻합니다.
패키지의 `installed: false`는 해당 Python에서 배포 메타데이터를 찾지 못했다는 뜻이며,
다른 환경에도 없다는 뜻은 아닙니다. 사용자 정의 버전 접미사는 식별정보가 들어갈 수 있어
전체 버전 출력을 생략합니다. 패키지 자체는 import하지 않습니다.

CPU·메모리는 현재 실행 환경에서 보이는 값이며 컨테이너 할당량이나 GCP 머신 유형을
확정하지 않습니다. DMI·세션·컨테이너 표식도 참고 정보입니다. 명령의 존재만 확인하며
실행 가능성, 인증 상태, Python 3.12의 실제 실행, GPU 모델·드라이버·CUDA 호환성을 보장하지 않습니다.
`venv` 생성·패키지 설치·커널 시작은 이 스크립트에서 시험하지 않습니다.

활성 Spawner·Hub 설치 방식·홈 영속성은 `requires_admin_confirmation`으로 표시합니다.
Spawner 패키지가 설치되어 있어도 활성 구성이라고 판단하지 않습니다.

## 출력 및 공유 범위

출력은 JSON이며 환경변수 값, 사용자명, 호스트명, IP, 경로, 프로젝트 ID,
서비스 계정, API Key, 토큰, 전체 패키지 목록과 원시 오류 메시지를 포함하지 않습니다.
`.env`·인증 파일·Hub 설정·프로세스 인수·로그·커널 설정은 읽지 않습니다.
시스템 정보 파일과 허용한 패키지의 배포 메타데이터만 읽으며, 외부 명령·네트워크 요청을
실행하지 않습니다. GCP 메타데이터 서버에도 접속하지 않습니다.
패키지 설치, 파일 생성·변경·삭제, 커널 등록, 서비스 재시작을 수행하지 않습니다.

필요하면 JSON만 복사해 공유하고, 실행 위치는 `VM 호스트`·`사용자 서버`·`프로젝트 venv`처럼
별도 표시합니다. 결과를 파일로 보관하려면 기존 `data/processed` 폴더에서
사용하지 않은 파일명을 골라 다음처럼 저장할 수 있습니다.

```bash
(set -C; python3 -I -B scripts/inspect_environment.py > data/processed/environment-host.json)
```

이 경우 파일 저장은 셸 리다이렉션이 수행합니다. Bash의 `set -C`는 기존 파일 덮어쓰기를
방지합니다. `data/processed` 결과 파일은 기존 Git 제외 규칙의 대상입니다.
시스템 버전·설치 여부도 운영 정보이므로 필요한 범위에서만 공유합니다.
인증 파일, Hub 설정 원문, `env`·`printenv`·전체 로그 출력은 함께 보내지 않습니다.

종료 코드 `0`은 수집 성공이며 환경 호환성 인증을 뜻하지 않습니다.
일부 정보가 `null`이어도 수집은 성공할 수 있습니다. 코드 `1`은 수집 실패,
`2`는 지원하지 않는 인수입니다. 실패 시 원시 예외나 인수 값을 출력하지 않습니다.

## 결과와 함께 필요한 관리자 확인 사항

| 항목 | 공유할 내용 |
|---|---|
| 설치 방식 | 직접 설치·systemd·Docker·Kubernetes 중 해당 방식 또는 미확인 |
| 활성 Spawner | 클래스 이름만 공유. 설정 원문·토큰·접속 URL 제외 |
| 개인 계정 | Linux 계정 분리 여부, Hub 사용자와 실행 계정의 관계. 실제 계정명 제외 |
| 저장소·홈 | 사용자별 작업 폴더 운영 여부, 재시작 후 홈·`.venv` 보존 여부, 호스트·컨테이너 간 공유 여부 |
| 사용 권한 | 개인 폴더에 `.venv` 생성·pip 설치·개인 커널 등록 가능 여부 |
| 통신 | GitHub·PyPI·승인된 API로의 통신 가능 여부. 프록시 인증정보 제외 |
| GPU | Scenario A에 필요하면 모델·드라이버·CUDA 버전만 별도 제공 |

실제 서버 정보와 접근 권한은 아직 제공되지 않았습니다. 이 도구의 로컬 실행과 모의 Linux
검증을 실제 GCP·JupyterHub 검증 결과로 간주하지 않습니다. 기존 [개발환경 운영](development.md)의
Python 3.12 설치·커널 연동 검증은 수집 결과를 확인한 뒤 별도로 진행합니다.

참고: [Python 배포 메타데이터](https://docs.python.org/3.12/library/importlib.metadata.html),
[JupyterHub 사용자 환경](https://jupyterhub.readthedocs.io/en/stable/reference/config-user-env.html),
[GCP VM 메타데이터](https://docs.cloud.google.com/compute/docs/metadata/overview).
