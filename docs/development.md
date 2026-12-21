# 개발환경 운영

## 공통 기준

- 개인별 Git 작업 폴더와 그 안의 `.venv`를 사용합니다. VM을 함께 쓸 때는 개인 Linux 계정 아래에 두기를 권장합니다.
- 다른 팀원의 환경, VM 시스템 Python, JupyterHub 관리 환경에 패키지를 설치하지 않습니다.
- `.venv`를 Git이나 다른 OS로 복사하지 않고 각 환경에서 다시 생성합니다.
- LLM·Embedding·Vector DB와 관련 SDK는 선정 후 별도 PR로 추가합니다.

서버 구성을 먼저 파악하려면 [GCP VM·JupyterHub 정보 수집](environment-inspection.md)의
읽기 전용 점검 스크립트를 사용합니다. 프로젝트 패키지나 인증정보 없이 실행할 수 있습니다.

## pip 의존성 관리

`requirements.txt`는 실행에 필요한 패키지, `requirements-dev.txt`는 실행 의존성과
테스트·Notebook 커널 패키지를 포함합니다. 모든 설치는 대상 가상환경의
`python -m pip`로 실행합니다. 설치 방법은 [README](../README.md)를 따릅니다.

직접 의존성은 검증한 버전으로 고정했습니다. 전이 의존성 전체를 잠근 파일은 아니므로
다른 시점과 OS에서 완전히 동일한 환경이 보장되지는 않습니다.
개인 환경의 `pip freeze`를 그대로 공통 requirements에 덮어쓰지 않습니다.
추가·업데이트 시 깨끗한 Python 3.12 가상환경에서 설치하고
[README의 점검 명령](../README.md#configuration--local-check)을 실행합니다.

PR에 변경 이유와 설치·테스트 환경을 기록합니다. GCP VM에서 Linux 설치 및 커널 동작을
추가 검증하고, 필요 시 플랫폼별 constraints로 전이 의존성 재현성을 강화합니다.
Scenario A의 GPU·CUDA·모델 의존성은 별도 관리합니다.

## Docker로 서버 실행

FastAPI(`api`), PostgreSQL 17(`db`), Chroma(`chroma`)를 함께 실행합니다. 저장소 루트에서 실행합니다.

```bash
docker compose up --build -d --wait
curl http://localhost:8080/api/health    # {"status":"ok"}
```

| 명령 | 용도 |
| --- | --- |
| `docker compose watch` | `src/`를 고치면 서버를 자동으로 다시 시작 |
| `docker compose logs -f api` | 서버 log 확인 |
| `docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'` | DB 접속 |
| `docker compose down` | 종료. PostgreSQL과 Chroma 데이터는 volume에 남음 |
| `docker compose down -v` | 종료하고 **PostgreSQL과 Chroma 색인 볼륨 모두 삭제** |

8080이나 5432를 이미 쓰고 있으면 `.env`의 `RFP_API_PORT`, `RFP_DB_PORT`를 바꿉니다.
`RFP_DB_PORT`를 바꾸면 `RFP_DATABASE_URL`의 port도 같은 값으로 바꿉니다.

Docker로 실행할 때 `.env`에서 바꿀 수 있는 값입니다. 적지 않으면 기본값을 씁니다.

| 설정 | 기본값 | 용도 |
| --- | --- | --- |
| `RFP_API_PORT` | 8080 | 이 PC에서 API에 접속할 port |
| `RFP_DB_PORT` | 5432 | 이 PC에서 DB에 접속할 port |
| `POSTGRES_USER` | `rfp` | DB user |
| `POSTGRES_PASSWORD` | `rfp` | DB password. 배포할 때는 반드시 변경 |
| `POSTGRES_DB` | `rfp_insight` | DB 이름 |
| `RFP_LOG_LEVEL` | `INFO` | 서버 log 수준. uvicorn의 접속 log에는 적용되지 않음 |
| `RFP_DATA_DIR` | `data` | 이 PC의 데이터 폴더. 컨테이너의 `/app/data`에 읽기 전용으로 연결 |
| `RFP_CONFIG_FILE` | `configs/baseline.toml` | 읽을 설정 파일(`top_k` 등). 저장소 기준 상대경로만 사용 |
| `RFP_MAX_QUESTION_LENGTH` | 4000 | 질문 한 건의 최대 글자 수. 1 이상의 정수. 모델의 입력 한도에 맞춰 조절 |
| `RFP_SESSION_SECRET` | 없음 (필수) | login cookie의 서명 key. 32자 이상. PC와 서버마다 따로 만듦 |

값을 바꾼 뒤에는 `docker compose up -d --wait`를 다시 실행해야 적용됩니다.

- `POSTGRES_*`는 영문, 숫자, `-`, `_`만 씁니다. 연결 주소에 그대로 들어가므로 `@`, `:`, `/`가 있으면 연결되지 않습니다.
- `POSTGRES_*`는 DB volume을 처음 만들 때만 적용됩니다. 기존 DB 설정 변경 전에는 데이터를 백업하세요. `down -v`는 Chroma 색인까지 삭제합니다.
- `.env`의 `RFP_DATABASE_URL`은 Docker 없이 서버를 실행할 때만 쓰입니다. Docker의 `api`는 위 값으로 만든 주소를 씁니다.
- `RFP_DATA_DIR`의 폴더가 없으면 `api`가 시작하지 않습니다.
- `RFP_SESSION_SECRET`은 기본값이 없습니다. `.env`에 없으면 `docker compose down`, `logs`를 포함한 모든 `docker compose` 명령이 설정 안내를 표시하고 실행되지 않습니다. 아래 명령으로 만든 값을 `.env`에 넣습니다.

  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(32))"
  ```

DB 테스트는 `RFP_DATABASE_URL` 환경변수가 있을 때만 실행하고, 없으면 건너뜁니다.

```bash
RFP_DATABASE_URL=postgresql+psycopg://rfp:rfp@localhost:5432/rfp_insight python -m pytest
```

- 테스트는 지정한 DB가 아니라 이름 뒤에 `_test`를 붙인 DB(`rfp_insight_test`)에서 실행합니다. 테스트를 시작할 때마다 이 DB를 지우고 새로 만들며, 개발 DB의 데이터는 건드리지 않습니다.
- `RFP_SESSION_SECRET`은 테스트가 정해진 값을 쓰므로 따로 설정하지 않아도 됩니다.

## Chroma 서버와 색인

저장소 루트에서 `docker compose up -d --wait chroma`로 Chroma만 실행할 수 있습니다. Compose가 전체 설정을 읽으므로 `RFP_SESSION_SECRET`도 준비하세요. 접속 기본값은 아래와 같습니다.

```dotenv
RFP_CHROMA_HOST=localhost
RFP_CHROMA_PORT=8000
```

로컬 검색·평가 CLI는 설정을 생략해도 이 주소를 사용합니다. 호스트 포트만 바꾸려면 `RFP_CHROMA_PORT`를 변경하세요. Compose 내부의 API는 항상 `chroma:8000`을 사용합니다. Docker 없이 FastAPI를 실행하면 `RFP_CHROMA_HOST`를 명시한 경우에만 서버 시작 시 연결합니다.

최초 한 번 [색인 CLI](retrieval/embedding-indexing.md)를 실행하세요. API가 시작할 때는 문서를 임베딩하지 않습니다. `docker compose down` 후에도 `chroma-data` 볼륨이 유지됩니다. 색인에는 원문과 메타데이터도 포함되므로 공유하거나 커밋하지 마세요.

Docker 환경에서는 `RFP_TEST_CHROMA_DOCKER=1 python -m pytest -q --noconftest tests/test_chroma_docker.py`로 컨테이너 재생성 후 재사용을 검사합니다. 별도 프로젝트 이름과 임시 포트를 사용하며 테스트 종료 시 그 프로젝트의 볼륨만 삭제합니다.

## 계정 등록

회원가입 API는 없습니다. 실행 중인 `api` 컨테이너에서 계정을 등록합니다. 비밀번호는 화면에 표시되지 않게 두 번 입력받고, 8자 이상이어야 합니다.

```bash
docker compose exec api python -m src add-consultant --email consultant1@example.com --name 김입찰
```

- email은 앞뒤 공백을 지우고 소문자로 저장합니다. 대소문자만 다른 email은 이미 등록된 것으로 봅니다.
- script에서 실행할 때는 비밀번호를 표준 입력 한 줄로 넘깁니다: `echo "$PASSWORD" | docker compose exec -T api python -m src add-consultant ...`
- Docker 없이 실행하면 `.env`의 `RFP_DATABASE_URL`에 등록합니다.

## 공고 적재

데이터 파트가 만든 metadata CSV를 `documents` 테이블에 넣습니다. 실제 CSV는 commit하지 않고 `RFP_DATA_DIR`(기본값 `data/`)의 `processed/`에 둡니다. 컨테이너에서는 이 폴더가 `/app/data`입니다.

```bash
docker compose exec api python -m src load-documents --file /app/data/processed/metadata_100.csv
```

- upsert 방식으로 동작합니다. 즉, 같은 데이터로 다시 실행하면 변하는 건 없습니다. 만약 특정 doc_id의 메타데이터 값이 달라졌다면, 그 doc_id의 메타데이터 값만 수정됩니다. CSV에서 빠진 공고는 지우지 않습니다.
- 규격에 맞지 않는 값이 하나라도 있으면 `doc_id: 열 이름, 이유`를 모두 출력하고 아무것도 저장하지 않습니다. 만일의 불상사를 대비하기 위해서입니다. CSV를 고친 뒤 다시 실행합니다.
- csv의 열 이름이 곧 db 컬럼 이름입니다. 저장하는 열은 `src/services/document_service.py`의 `CSV_COLUMNS`이고, 그 밖의 열(`verified`, `budget_check`, `g2b_budget_krw`, `other_notices`)은 읽지 않습니다.
- 실제 데이터 없이 확인할 때는 가상 공고 3건을 넣습니다: 
  - `docker compose exec api python -m src load-documents --file src/db/sample_documents.csv`
- Docker 없이 실행하면 `.env`의 `RFP_DATABASE_URL`에 적재합니다.

## Postman으로 확인

`tests/postman/rfp-insight.postman_collection.json`을 Postman에 import하면 login부터 message 전송, 지난 message 조회, 공고 metadata 조회까지 순서대로 보낼 수 있습니다. 준비와 실행 방법은 collection의 설명에 있습니다.

- collection 변수 `email`, `password`에는 [계정 등록](#계정-등록)으로 만든 값을 넣습니다. 값을 넣은 채로 export해 commit하지 않습니다.
- API를 바꾸면 이 파일도 같은 PR에서 고칩니다.

## DB 구조 버전

테이블 구조는 [Alembic](https://alembic.sqlalchemy.org/) revision으로 관리합니다. `api`가 시작할 때 `upgrade head`를 실행하므로, `git pull` 뒤 `docker compose up`만 해도 DB가 최신 구조가 됩니다.

| 테이블 | 관리 | 버전 기록 |
| --- | --- | --- |
| `consultants`, `conversations` 등 앱 테이블 | `src/db/migrations/versions/`의 revision | `alembic_version` |
| `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` (LangGraph) | `AsyncPostgresSaver.setup()`. `api`가 시작할 때 실행 | `checkpoint_migrations` |

LangGraph 테이블의 구조와 저장 형식은 라이브러리가 정하므로 직접 고치지 않습니다. `requirements.txt`의 `langgraph`, `langgraph-checkpoint`, `langgraph-checkpoint-postgres` 버전을 올릴 때는 세 개를 함께 올리고, 기존 DB에서 되묻기에 이어서 답하기(BACKLOG TC-MSG-05)가 되는지 확인합니다. `conversations`와 FK는 없고 `thread_id`가 `c_7` 형식의 conversation ID입니다.

**테이블을 바꿀 때**

1. `src/db/models.py`를 고칩니다.
2. 로컬 DB를 최신으로 맞춘 상태에서 revision을 만듭니다. 번호는 4자리 순번입니다.

   ```bash
   alembic revision --autogenerate --rev-id 0004 -m "add_something"   # 0004_add_something.py
   ```

3. 만들어진 파일을 반드시 읽고 고칩니다. 컬럼 이름 변경은 "삭제 + 추가"로 만들어지므로 `op.alter_column`으로 바꿉니다. `downgrade`도 확인합니다.
4. revision 파일은 `models.py`를 import하지 않고 `op.create_table` 등을 직접 씁니다. model이 나중에 바뀌어도 옛 revision의 결과가 달라지지 않게 하기 위함입니다.
5. `models.py`와 revision은 같은 PR에 넣습니다. `tests/test_migrations.py`가 둘의 차이와 head 개수를 검사합니다.

**지킬 것**

- develop에 병합된 revision은 고치지 않습니다. 바꿀 것이 있으면 새 revision을 만듭니다.
- PR을 연 동안 다른 revision이 develop에 병합되면, rebase한 뒤 번호와 `down_revision`을 다시 맞춥니다. 맞추지 않으면 head가 2개가 되어 테스트가 실패합니다.
- 다른 branch로 바꿨는데 DB가 코드보다 최신이면 `api`가 시작하지 않고 log에 모르는 revision 번호를 표시합니다. 원래 branch에서 `alembic downgrade <돌아갈 revision>`을 실행한 후 다시 시작합니다. DB 초기화 목적으로 `down -v`를 실행하면 Chroma 색인도 삭제됩니다.

| 명령 | 용도 |
| --- | --- |
| `alembic upgrade head` | 수동 적용. 서버를 켤 때 자동으로 실행되므로 보통은 필요 없음 |
| `alembic downgrade -1` | 한 단계 되돌리기 |
| `alembic current`, `alembic history` | 현재 버전과 이력 확인 |

`alembic` 명령은 저장소 루트의 `.venv`에서 실행하고, DB 주소는 서버와 같이 `.env`의 `RFP_DATABASE_URL`에서 읽습니다. Docker의 DB에 연결하려면 `RFP_DB_PORT`와 port가 같아야 합니다.

## PR 자동 점검

`.github/workflows/python-ci.yml`은 `develop` 또는 `main`을 대상으로 하는 PR의
생성·추가 커밋·재오픈 시 실행됩니다. 문서만 변경한 PR도 같은 점검을 실행합니다.
GitHub의 기본 PR 체크아웃을 사용하므로 PR 변경 내용과 대상 브랜치의 병합 결과를 검사합니다.

`Python CI` 워크플로의 `Python 3.12 checks` 작업은 Ubuntu 24.04에서
`.python-version`에 지정한 Python 3.12의 최신 사용 가능한 패치를 선택합니다.
새 `.venv`에 개발 의존성을 설치한 뒤 다음을 순서대로 실행합니다.

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pytest
.venv/bin/python -m src check --env-file .env.example
```

DB 테스트를 위해 PostgreSQL service 컨테이너를 함께 실행합니다.

동일 PR에 새 커밋이 올라오면 이전 실행을 취소하며, 작업 제한 시간은 15분입니다.
pip 다운로드 캐시는 두 requirements 파일을 기준으로 갱신하고, 가상환경 자체는 재사용하지 않습니다.
외부 Actions는 릴리스 커밋 SHA로 고정했으며 업데이트 시 릴리스와 SHA를 함께 확인합니다.

저장소 권한은 `contents: read`만 요청하며 체크아웃 인증정보를 유지하지 않습니다.
설치에는 GitHub·패키지 저장소 접근이 필요하지만 테스트와 CLI 점검은 LLM API Key,
GCP 인증정보 또는 비공개 RFP 데이터 없이 실행합니다. Fork PR의 실행 승인 여부는
기존 GitHub·Organization 정책을 따릅니다.

이 워크플로 추가는 보호 규칙의 필수 검사 지정이나 필수 승인 인원 변경을 포함하지 않습니다.
실제 GitHub Actions 실행 결과는 Push 및 PR 생성 후 확인해야 합니다.

## 설정 및 데이터

`.env.example`은 실제 인증정보가 없는 공통 설정 예제입니다.
설정 우선순위는 프로세스 환경변수 → `.env` → 기본값입니다.
`RFP_DATA_DIR`의 기본값은 저장소 루트 기준 `data`, `RFP_LOG_LEVEL`은 `INFO`입니다.
`top_k` 같은 기능 설정은 `.env`가 아니라 `configs/`의 파일에 둡니다. 역할과 주의할 점은 [ARCHITECTURE.md 4절](ARCHITECTURE.md#4-서버-및-모델rag-설정-적용)을 참고합니다.
로그 수준은 서버를 켤 때 적용합니다. `python -m src check`는 값이 올바른지만 검사합니다.
`RFP_DATABASE_URL`, `RFP_SESSION_SECRET`은 서버를 켤 때만 필요하며 코드에 기본값이 없습니다. `python -m src check`는 DB 없이 실행합니다.

다른 설정 파일은 `python -m src check --env-file <파일경로>`로 선택합니다.
설정 파일을 읽어도 프로세스의 환경변수를 변경하지 않으며, 환경변수 치환은 수행하지 않습니다.
따라서 경로에는 `${HOME}` 같은 표현 대신 실제 경로 또는 저장소 기준 상대경로를 씁니다.
`.env`의 상대경로는 저장소 루트 기준이며, `--env-file` 인수의 상대경로는 실행 위치 기준입니다.

정상 점검의 종료 코드는 `0`, 잘못된 설정이나 Python 버전의 종료 코드는 `1`입니다.
명시한 환경파일이 없거나 데이터 디렉터리가 없으면 점검은 실패합니다.
`RFP_DATA_DIR` 디렉터리는 미리 준비하며 점검 명령이 자동 생성하지 않습니다.
점검 명령은 외부 API를 호출하거나 데이터·인덱스를 생성하지 않고, 설정값이나 인증정보를 출력하지 않습니다.
RAG 처리와 모델 연결의 정상 동작을 검증하는 명령은 아닙니다.

현재 점검에는 API Key가 필요 없습니다. 공급자를 선정하면 필요한 환경변수 이름과
검증 로직을 추가하고, 실제 Key는 개인 환경이나 서버의 인증정보 관리 수단에서 주입합니다.

## JupyterHub 개인 커널

다음 명령은 JupyterHub가 실행되는 서버의 **본인 계정**에서 실행합니다.
먼저 서버의 개인 작업 폴더에 Python 3.12 `.venv`를 만들고 개발 의존성을 설치합니다.
가상환경을 활성화한 상태에서 다음과 같이 등록합니다.

```bash
python -m ipykernel install --user --name rfp-insight-py312 --display-name "Python 3.12 (RFP Insight)"
python -m jupyter kernelspec list
```

동일 계정에서 작업 폴더를 여러 개 운영한다면 커널 이름을 다르게 지정합니다.
같은 이름으로 등록하면 기존 커널 설정을 덮어쓸 수 있습니다.
Notebook에서 해당 커널을 선택하고 다음을 확인합니다.

```python
import sys
print(sys.version)
print(sys.executable)
```

`sys.executable`이 본인 작업 폴더의 `.venv/bin/python`을 가리켜야 합니다.
Notebook 작업 디렉터리를 저장소 루트로 설정한 후 CLI를 실행할 수 있습니다.

```python
import subprocess
subprocess.run([sys.executable, "-m", "src", "check"], check=True)
```

서버 Python과 커널 Python은 별개로 운영할 수 있습니다. 커널 실행에 필요한 패키지만
프로젝트 환경에 설치하고 JupyterHub 자체를 프로젝트 의존성에 추가하지 않습니다.
커널이 보이지 않으면 관리자가 Spawner의 실행 계정, 커널 검색 경로와 홈 디렉터리
공유·마운트를 확인해야 합니다. 컨테이너 Spawner에서는 해당 컨테이너 내부에 Python과
가상환경이 있어야 하며, 호스트에만 등록한 커널은 동작하지 않을 수 있습니다.
환경을 이동하거나 재생성하면 커널도 다시 등록합니다.

로컬에서는 저장소 밖 검증용 prefix에 커널을 등록하여
전역·개인 Jupyter 설정을 변경하지 않고 검증합니다.

참고: [IPython 커널 등록](https://ipython.readthedocs.io/en/stable/install/kernel_install.html),
[JupyterHub 사용자 환경](https://jupyterhub.readthedocs.io/en/stable/reference/config-user-env.html).
