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

`api`는 시작할 때 Chroma 색인을 열어 검색에 씁니다. 처음 실행하기 전에 [Chroma 서버와 색인](#chroma-서버와-색인)의 순서로 색인을 만드세요. 색인이 없으면 `api`가 시작하지 않습니다.

```bash
docker compose up --build -d --wait
curl http://localhost:8080/api/health    # {"status":"ok"}
```

### Chroma 색인 없이 실행

PDF나 metadata 조회처럼 실제 검색이 필요 없는 기능만 간단하게 확인할 때는 색인을 만들지 않고 실행할 수 있습니다.

```bash
docker compose -f compose.yaml -f compose.no-chroma.yaml up --build -d --wait
```

- 실제 색인이 없기 때문에 본문 검색은 실제 공고가 아니라 가상 공고 4건(`src/retrieval/sample_chunks.jsonl`)에서 합니다. 실제 공고에 대한 답변이나 평가에는 쓰지 마세요.
- `chroma` 컨테이너도 함께 뜨지만 `api`에 연결되지는 않습니다. 
- `.env`의 `OPENAI_API_KEY`는 비워 둘 수 없습니다. 질문을 보내지 않는다면 아무 값이나 넣어서 테스트해보세요.
- `-f` 없이 `docker compose up`을 실행하면 `api`가 색인을 필요로 하므로, 시작되지 않습니다. 

### 명령과 설정


| 명령                                                                          | 용도                                      |
| --------------------------------------------------------------------------- | --------------------------------------- |
| `docker compose watch`                                                      | `src/`를 고치면 서버를 자동으로 다시 시작              |
| `docker compose logs -f api`                                                | 서버 log 확인                               |
| `docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'` | DB 접속                                   |
| `docker compose down`                                                       | 종료. PostgreSQL과 Chroma 데이터는 volume에 남음  |
| `docker compose down -v`                                                    | 종료하고 **PostgreSQL과 Chroma 색인 볼륨 모두 삭제** |


8080이나 5432를 이미 쓰고 있으면 `.env`의 `RFP_API_PORT`, `RFP_DB_PORT`를 바꿉니다.
`RFP_DB_PORT`를 바꾸면 `RFP_DATABASE_URL`의 port도 같은 값으로 바꿉니다.

Docker로 실행할 때 `.env`에서 바꿀 수 있는 값입니다. 적지 않으면 기본값을 씁니다.


| 설정                             | 기본값                     | 용도                                                                   |
| ------------------------------ | ----------------------- | -------------------------------------------------------------------- |
| `RFP_API_PORT`                 | 8080                    | 이 PC에서 API에 접속할 port                                                 |
| `RFP_DB_PORT`                  | 5432                    | 이 PC에서 DB에 접속할 port                                                  |
| `POSTGRES_USER`                | `rfp`                   | DB user                                                              |
| `POSTGRES_PASSWORD`            | `rfp`                   | DB password. 배포할 때는 반드시 변경                                           |
| `POSTGRES_DB`                  | `rfp_insight`           | DB 이름                                                                |
| `RFP_LOG_LEVEL`                | `INFO`                  | 서버 log 수준. uvicorn의 접속 log에는 적용되지 않음                                 |
| `RFP_DATA_DIR`                 | `data`                  | 이 PC의 데이터 폴더. 컨테이너의 `/app/data`에 읽기 전용으로 연결                          |
| `RFP_CONFIG_FILE`              | `configs/01-baseline.toml` | 읽을 설정 파일(`top_k`, LLM 등). 저장소 기준 상대경로만 사용                         |
| `OPENAI_API_KEY`               | 없음                      | OpenAI LLM 또는 OpenAI 임베딩 사용 시 필수                                     |
| `RFP_CHROMA_HOST`              | CLI는 localhost          | Compose 내부 API는 chroma 사용. Docker 없이 API를 실행할 때 값이 없으면 가상 공고 4건으로 검색 |
| `RFP_CHROMA_PORT`              | 8000                    | 호스트에서 접속할 Chroma 포트                                                  |
| `RFP_LOCAL_LLM_BASE_URL`       | 없음                      | 로컬 모델 서버의 주소. `provider`가 `local`이면 필수                               |
| `RFP_LOCAL_EMBEDDING_BASE_URL` | 없음                      | 로컬 임베딩 서버(OpenAI 호환)의 주소. `[embedding]`의 `provider`가 `local`이면 필수    |
| `RFP_MAX_QUESTION_LENGTH`      | 4000                    | 질문 한 건의 최대 글자 수. 1 이상의 정수. 모델의 입력 한도에 맞춰 조절                          |
| `RFP_SESSION_SECRET`           | 없음 (필수)                 | login cookie의 서명 key. 32자 이상. PC와 서버마다 따로 만듦                         |


값을 바꾼 뒤에는 `docker compose up -d --wait`를 다시 실행해야 적용됩니다.

- `POSTGRES_*`는 영문, 숫자, `-`, `_`만 씁니다. 연결 주소에 그대로 들어가므로 `@`, `:`, `/`가 있으면 연결되지 않습니다.
- `POSTGRES_*`는 DB volume을 처음 만들 때만 적용됩니다. 기존 DB 설정 변경 전에는 데이터를 백업하세요. `down -v`는 Chroma 색인까지 삭제합니다.
- `.env`의 `RFP_DATABASE_URL`은 Docker 없이 서버를 실행할 때만 쓰입니다. Docker의 `api`는 위 값으로 만든 주소를 씁니다.
- `RFP_DATA_DIR`의 폴더가 없으면 `api`가 시작하지 않습니다.
- `api`는 시작할 때 설정 파일의 `[chunking] path`에 적은 청크 파일을 읽어 색인 이름을 정합니다. 경로는 `RFP_DATA_DIR` 기준이고, 기본 설정에서는 `processed/chunks/structure-v2/structure_chunks.jsonl`입니다. 파일이 없으면 log에 `구조 청크 파일이 없습니다`와 찾은 경로를, 그 파일과 설정으로 만든 색인이 없으면 `색인 없음: ...`을 남기고 시작하지 않습니다.
- OpenAI LLM을 사용할 때 `OPENAI_API_KEY`가 없으면 `api`가 시작하지 않고 log에 `OPENAI_API_KEY가 없습니다. .env에 넣으세요.`를 표시합니다. key는 `.env`에만 두고 commit하지 않습니다.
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
- 테스트는 실제 LLM을 부르지 않습니다. 정해진 응답을 내는 가짜 LLM(`tests/fake_llm.py`)을 쓰고, `tests/conftest.py`가 `OPENAI_API_KEY`를 가짜 값으로 고정합니다. `.env`에 실제 key가 있어도 쓰이지 않으므로 몇 번을 실행해도 비용이 없습니다.

## Chroma 서버와 색인

1. 청크 파일을 설정 파일의 `[chunking] path` 위치에 둡니다. 기본 설정(`configs/01-baseline.toml`)에서는 `data/processed/chunks/structure-v2/structure_chunks.jsonl`입니다. 이 파일이 없으면 색인을 만들 수 없습니다.
  - 색인 이름은 파일 내용의 해시로 정하므로 색인을 다시 만들지 않습니다.
    ```bash
    mkdir -p data/processed/chunks/structure-v2
    mv data/processed/structure_chunks.jsonl data/processed/chunks/structure-v2/
    mv data/processed/version.json data/processed/chunks/structure-v2/   # 청크의 출처 기록. 예전에 만든 청크에는 없음
    ```
2. 색인 만들기
  ```bash
  docker compose up -d --wait chroma
  ```
  - 방법 A: 호스트에서 바로 실행 (requirements.txt의 의존성이 설치된 가상환경 필요)
    - [색인 CLI](retrieval/embedding-indexing.md) 참고. 
  - 방법 B: api 이미지 안에서 실행 (의존성 따로 설치할 필요 없음)
    
    ```bash
    docker compose build api
    docker compose run --rm api python -m src.pipelines.rag.build_index --openai
    ```
3. 색인 확인
  ```bash
  docker compose up --build -d --wait
  docker compose logs api | grep "검색 색인" # 검색 색인: rfp-structure-v2-openai-... (chunk N개)
  # 직접 확인하는 방법
  docker compose exec chroma ls -la /data
  # 컬렉션 이름, 개수, 메타데이터, 청크 2개 미리 보기
  docker compose run --rm -T --no-deps api python - <<'EOF'
  import chromadb
  client = chromadb.HttpClient(host="chroma", port=8000)
  for col in client.list_collections():
      print(col.name, "개수:", col.count())
      print(col.metadata)
      got = col.get(limit=2, include=["documents", "metadatas", "embeddings"])
      for cid, meta, text, vec in zip(got["ids"], got["metadatas"], got["documents"], got["embeddings"]):
          print("-", cid, meta, "벡터 차원:", len(vec))
          print("  ", text[:150].replace("\n", " "))
  EOF
  ```
  정상이라면:
    - index_status가 ready입니다.
    - 개수와 chunk_count가 청크 파일의 줄 수와 같습니다.
    - embedding_dimension이 1536입니다(text-embedding-3-small의 기본 차원).

**주의사항**
- 색인 이름에는 `[embedding]`의 `provider`, `model`과 청크 파일의 해시가 들어갑니다. 
- 셋 중 하나를 바꾸면 3번부터 다시 실행해야 합니다. 
- `docker compose down` 후에도 `chroma-data` 볼륨이 유지됩니다. 
- 색인에는 원문과 메타데이터도 포함되므로 공유하거나 커밋하면 안됩니다.

## GPU로 CE 리랭킹 켜기 (팀 VM)

설정 파일에 `[reranking]`이 있으면 `api`가 검색할 때마다 Cross-Encoder(CE)를 돌립니다. CPU에서는 검색 한 번에 수십 초가 걸려 GPU가 있는 팀 VM에서만 켭니다.
`compose.gpu.yaml`은 `api` 이미지에 `torch`, `transformers`(`requirements-reranking.txt`)를 넣고 컨테이너에 GPU를 연결합니다. GPU가 없는 PC에서는 쓰지 않습니다.

**준비**

1. VM에 NVIDIA 드라이버와 [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)이 있어야 합니다. 아래 두 명령이 모두 GPU 이름(`NVIDIA L4`)을 보여 주면 됩니다.
    ```bash
    nvidia-smi
    docker run --rm --gpus all ubuntu nvidia-smi
    ```
2. CE 모델을 `{RFP_DATA_DIR}/models`에 둡니다. 받는 방법은 [ce-parent-reranking.md](retrieval/ce-parent-reranking.md#2-담당자-환경-준비)에 있습니다. 컨테이너의 사용자는 VM 계정과 다르므로 읽기 권한을 엽니다.
    ```bash
    chmod -R a+rX data/models
    ```
3. VM의 `.env`에 적습니다. `COMPOSE_FILE`이 있으면 `-f` 없이 실행한 `docker compose` 명령도 두 파일을 함께 읽습니다. 빠뜨리면 다음 `docker compose up --build`에서 `torch`가 없는 이미지로 바뀌어 `api`가 시작하지 않습니다.
    ```bash
    COMPOSE_FILE=compose.yaml:compose.gpu.yaml
    ```

**CE만 먼저 확인**

실행 중인 `api`를 바꾸지 않고, 새 이미지로 잠깐 띄운 컨테이너에서 CE만 돌려 봅니다. 이미지에 `torch`와 CUDA 라이브러리가 들어가 처음 build할 때 약 3GB를 내려받고, 이미지는 약 10GB가 됩니다. 먼저 `df -h /`로 남은 디스크를 확인하세요.

```bash
docker compose build api
docker compose run --rm -T --no-deps -e RFP_CONFIG_FILE=configs/87-agent-prompt-rules-ce-hybrid-top-8-cuda.toml api python - <<'EOF'
import asyncio, time
import torch
from src.config import load_settings
from src.retrieval.bge_reranker import BgeCrossEncoder

settings = load_settings()
ce = BgeCrossEncoder(settings.reranking, settings.data_dir / "models")
print("장치:", ce.identity["device"], ce.identity["dtype"], torch.cuda.get_device_name())
for _ in range(2):
    start = time.perf_counter()
    scores = asyncio.run(ce.score("사업 기간은 얼마인가?", ["사업 기간은 계약일부터 12개월이다.", "제안서는 10부를 제출한다."]))
    print("점수:", [round(score.score, 2) for score in scores], f"{time.perf_counter() - start:.2f}초")
EOF
```

장치가 `cuda torch.float16`이고 첫 번째 점수가 두 번째보다 높으면 정상입니다.

**서버에 적용**

`.env`의 `RFP_CONFIG_FILE`을 `configs/87-agent-prompt-rules-ce-hybrid-top-8-cuda.toml`로 바꾸고 `api`를 다시 켭니다.

```bash
docker compose up -d --wait api
docker compose logs api | grep "CE Parent 검색"    # {... 'device': 'cuda' ...}
```

되돌리려면 `RFP_CONFIG_FILE`을 예전 값으로 바꾸고 `docker compose up -d --wait api`를 다시 실행합니다. `torch`가 든 이미지에서도 `[reranking]`이 없는 설정은 그대로 쓸 수 있습니다.

| 증상 | 원인과 할 일 |
|---|---|
| `Driver/library version mismatch` | 드라이버가 업데이트된 뒤 재부팅하지 않아, 실행 중인 커널 모듈과 라이브러리의 버전이 다름. 팀에 알리고 `sudo reboot` |
| `could not select device driver "nvidia"` | Docker가 NVIDIA Container Toolkit을 모름. `sudo nvidia-ctk runtime configure --runtime=docker` 뒤 Docker를 다시 시작 |
| `선택한 CUDA 장치를 사용할 수 없습니다.` | 컨테이너에 GPU가 연결되지 않음. `.env`의 `COMPOSE_FILE`과 `nvidia-smi`를 확인 |
| `CE 의존성이 없습니다.` | `torch`가 없는 이미지로 build함. `.env`의 `COMPOSE_FILE`을 확인하고 `docker compose build api` |
| `BGE 모델을 읽을 수 없습니다.` | `data/models`에 모델이 없거나 읽기 권한이 없음. 준비 2번 |
| `CUDA out of memory` | GPU는 vLLM 서버와 함께 씀([local-models.md](local-models.md)). `nvidia-smi`로 확인하고 팀과 시간을 맞춤 |

VM을 재부팅하면 `api`, `db`, `chroma`는 자동으로 켜지지 않습니다. 저장소 폴더에서 `docker compose up -d --wait`를 실행합니다.

## 계정 등록

회원가입 API는 없습니다. 따라서 실행 중인 `api` 컨테이너에서 직접 계정을 등록해야합니다. 

```bash
# 계정 등록 명령어
docker compose exec api python -m src add-consultant --email consultant1@example.com --name 김입찰
# 비밀번호를 입력하라는 창이 나옵니다. 8자리 이상 비밀번호를 입력해주세요. 
```

- email은 앞뒤 공백을 지우고 소문자로 저장합니다. 대소문자만 다른 email은 이미 등록된 것으로 봅니다.
- script에서 실행할 때는 비밀번호를 표준 입력 한 줄로 넘기세요: 
  ```bash
  echo "$PASSWORD" | docker compose exec -T api python -m src add-consultant ...
  ```
- Docker 없이 실행하면 `.env`의 `RFP_DATABASE_URL`이 가리키는 DB에 등록됩니다. 

## 공고 메타데이터 적재

데이터 파트가 만든 metadata CSV를 DB의 `documents` 테이블에 넣는 작업입니다. 

실제 CSV는 commit하지 않고 `RFP_DATA_DIR`(기본값 `data/`)의 `processed/`에 둡니다. 컨테이너에서는 이 폴더가 `/app/data`입니다.

1. `data/processed/metadata_100.csv` 위치시키기
2. 적재 명령어 실행
  ```bash
  docker compose exec api python -m src load-documents --file /app/data/processed/metadata_100.csv
  ```

**주의사항**
- upsert 방식으로 동작합니다. 즉, 같은 데이터로 다시 실행하면 아무런 영향이 없습니다. 
- 만약 특정 doc_id의 메타데이터 값이 달라졌다면, 그 doc_id의 메타데이터 값만 수정됩니다. 
- CSV에서 특정 doc_id 행을 지우고 적재를 다시 해도, 그 지워진 공고는 여전히 `documents` 테이블에 남아있습니다. 
- 규격에 맞지 않는 값이 하나라도 있으면 `doc_id: 열 이름, 이유`를 모두 출력하고 아무것도 저장하지 않습니다. 만일의 불상사를 대비하기 위해서입니다. 이 오류가 떴다면 CSV를 고친 뒤 다시 실행하세요. 
- csv의 열 이름이 곧 `documents`의 컬럼 이름입니다. 저장하는 열은 `src/services/document_service.py`의 `CSV_COLUMNS`이고, 그 밖의 열(`verified`, `budget_check`, `g2b_budget_krw`, `other_notices`)은 읽거나 저장하지 않습니다.
- Docker 없이 실행하면 `.env`의 `RFP_DATABASE_URL`이 가리키는 DB에 적재합니다.
- 샘플 공고(`src/db/sample_documents.csv`)의 `doc_id`는 실제 공고(`R001` ~ `R100`)와 겹치지 않는 900번대입니다. 2026-12-23 전에 샘플을 적재한 DB는 `R023`, `R031`, `R047`, `R052`가 가상 값이므로, 실제 CSV를 다시 적재해 실제 값으로 되돌리세요.

## 고객사 프로필 적재

가상 고객사 5곳(`C001` ~ `C005`)의 프로필을 DB의 `clients`, `client_qualifications`, `client_projects`, `client_staff` 테이블에 넣는 작업입니다.

CSV는 `data/raw/clients_profiles.csv`이고, 진짜 회사의 정보가 아니라 가상으로 만든 값이라 git으로 관리합니다. 컨테이너에서는 `RFP_DATA_DIR`이 `/app/data`입니다.

```bash
docker compose exec api python -m src load-clients --file /app/data/raw/clients_profiles.csv
```

성공하면 `OK: 고객사 5곳 적재 (qualification 13행, project 8행, staff 9행)`을 출력합니다.

**주의사항**
- `RFP_DATA_DIR`을 저장소의 `data/`가 아닌 다른 폴더로 두었다면, 그 폴더의 `raw/`에 `clients_profiles.csv`를 복사한 뒤 실행하세요. 컨테이너에는 `RFP_DATA_DIR`만 연결됩니다.
- 실행할 때마다 4개 테이블을 모두 지우고 CSV의 내용으로 다시 넣습니다. CSV에서 지운 고객사와 행은 DB에서도 없어집니다. 공고 적재(upsert)와 다릅니다.
- 규격에 맞지 않는 값이 하나라도 있으면 `N번째 줄(table client_id): 열 이름, 이유`를 모두 출력하고 아무것도 저장하지 않습니다.
- Docker 없이 실행하면 `.env`의 `RFP_DATABASE_URL`이 가리키는 DB에 적재합니다.
  ```bash
  python -m src load-clients --file data/raw/clients_profiles.csv
  ```

**CSV 쓰는 법**
- 행마다 `table` 컬럼에 `client`, `qualification`, `project`, `staff` 중 하나를 적고, 그 테이블의 열만 채웁니다. 다른 테이블의 열에 값이 있으면 오류입니다.
- 여러 값은 `;`로 나눕니다(`tags`, `capabilities`, `preferred_fields`, `preferred_regions`).
- 날짜는 `YYYY-MM-DD`, 참·거짓은 `true`·`false`입니다.
- `experience`는 JSON입니다. `[{"field": "ISP", "years": null, "project_cnt": 3}]`처럼 적습니다. `[]`는 경력이 없다는 뜻이고, 빈 칸은 프로필에 적지 않았다는 뜻입니다.
- 값은 공고 문서의 표기대로 한글로 적습니다. 정해진 값만 받는 열은 `company_size`(`소기업`, `중기업`, `중견기업`, `대기업`), `region`과 `preferred_regions`(`서울`, `강원` 같은 시·도 17곳), `type`(`소프트웨어사업자`, `정보통신공사업`, `직접생산확인`), `grade`(`초급`, `중급`, `고급`, `특급`)입니다.

**컬럼을 추가하거나 고칠 때**
1. `src/db/models.py`의 model에 컬럼을 추가하고 `info`에 `label`을 적습니다. 정해진 값만 받으면 `choices`, 형식이 있으면 `pattern`과 `example`도 적습니다.
2. [새 revision](#db-구조-버전)을 만듭니다.
3. CSV에 같은 이름의 열을 추가합니다.

CSV 변환(`src/services/client_service.py`)과 도구 결과(`src/agents/tools/clients.py`)는 model의 컬럼을 그대로 돌며 만들므로 고치지 않습니다. 그 컬럼을 고객사 검색 조건으로 쓸 때만 `src/db/crud.py`의 `search_clients`와 `select_clients_with_profile`의 인자를 함께 고칩니다.

## 공고 PDF 준비

`GET /documents/{doc_id}/raw`가 반환할 PDF를 두는 방법입니다. Frontend에서 PDF 화면을 확인할 때도 필요합니다. PDF 100건이 모두 없어도 되고, **확인할 공고의 PDF 하나만 있으면 됩니다.**

1. 데이터 파트가 변환한 PDF를 `RFP_DATA_DIR`(기본값 `data/`)의 `raw/PDF/`에 둡니다. 파일명은 metadata CSV의 `file_name`에서 확장자만 `.pdf`로 바꾼 이름이어야 합니다. 받은 파일명 앞에 `R001_`처럼 `doc_id`가 붙어 있으면 지우세요.
2. 서버를 실행합니다. Chroma 색인이 없으면 [Chroma 색인 없이 실행](#chroma-색인-없이-실행)합니다.
3. [공고 메타데이터 적재](#공고-메타데이터-적재)대로 실제 CSV를 적재합니다. PDF가 없는 공고는 `WARN`으로 모두 표시되며, 적재는 정상으로 끝납니다.
4. 브라우저에서 login한 뒤 `http://localhost:8080/api/documents/R013/raw#page=12`처럼 엽니다.

**주의사항**
- hwp를 다른 도구로 직접 변환하지 마세요. page가 달라져 citation이 엉뚱한 곳을 가리킬 수 있습니다. 꼭 데이터 파싱 담당자가 변환한 PDF를 그대로 받아서 적재하세요.
- 중복 공고(`R075`, `R098`)의 PDF는 필요 없습니다. 대표 공고(`R006`, `R017`)의 PDF를 보여 줍니다.
- 폴더 이름은 대문자 `PDF`입니다. Linux는 대소문자를 구분하므로, 소문자로 두면 파일을 찾지 못하고 `.gitignore`에도 걸리지 않습니다.
- PDF는 commit하지 않으므로 VM에는 따로 복사합니다. Docker로 실행하면 이 폴더가 컨테이너의 `/app/data/raw/PDF/`로 연결됩니다.
- 샘플 공고의 PDF는 없습니다. 조회하면 404 `PDF 파일을 찾을 수 없습니다.`를 반환합니다.

## 비슷한 이름 찾기

"강릉어선안전국 상황관제 구축"처럼 사용자가 공고의 이름을 조금 다르게 말해도 찾을 수 있게, `src/db/crud.py`의 `search_documents`는 기관명과 사업명을 점수(0.0 ~ 1.0)로 비교합니다. PostgreSQL의 `pg_trgm` 확장(revision `0004`)을 씁니다.


| 경우                                     | 점수                           |
| -------------------------------------- | ---------------------------- |
| 찾는 이름이 공고의 이름에 그대로 들어 있음(띄어쓰기와 기호는 무시) | 1.0                          |
| 그 외                                    | (낱말별 점수의 평균 + 이름 전체의 점수) / 2 |


- **낱말별 점수**: 찾는 이름의 낱말마다 공고의 이름에 들어 있으면 1.0, 아니면 `word_similarity`. 낱말이 조금씩 다른 이름을 찾습니다.
- **이름 전체의 점수**: 이름 전체의 `word_similarity`. "구축", "시스템"처럼 흔한 낱말만 같은 공고의 점수를 낮춥니다.
- 기관명은 사업명에서도 찾습니다. 발주 기관이 아니라 사업명에만 나오는 기관이 있습니다(`R045`의 강릉어선안전조업국).
- 기관명과 사업명 중 하나라도 `configs/01-baseline.toml`의 `min_name_similarity` 이상이면 후보가 되고, 점수가 높은 순으로 정렬합니다.

**기준값 0.6을 정한 근거**

V1 평가 질문에서 사람이 뽑은 이름 61건을 실제 공고 100건에서 쟀습니다(2026-12-20).


| 구분          | 건수  | 결과                                                  |
| ----------- | --- | --------------------------------------------------- |
| 100건에 있는 공고 | 53  | 모두 정답이 맨 위. 가장 낮은 점수는 0.66("지도정보 플랫폼 고도화 사업")       |
| 100건에 없는 공고 | 8   | 7건은 0.57 이하. 가장 높은 것은 한국전력공사를 물었을 때의 한국전기안전공사(0.57) |


- 0.57과 0.66 사이에서 0.6으로 정했습니다. 이 값에서 놓치는 정답은 0건입니다.
- 없는 공고 1건은 1.0으로 후보에 나옵니다. "한국전력공사 관제시스템 구축"의 사업명 "관제시스템 구축"이 `R045`의 사업명에 그대로 들어 있습니다. 흔한 사업명은 기준값으로 거를 수 없고, 이런 후보는 LLM이 기관명을 보고 판단합니다.
- 사례는 `scripts/measure_name_similarity.py`의 `CASES`에 있습니다. 공고가 바뀌거나 계산식을 고치면 다시 재서 기준값을 정합니다. LLM을 부르지 않으므로 비용이 없습니다.
  ```bash
  python -m src load-documents --file data/processed/metadata_100.csv
  python scripts/measure_name_similarity.py
  ```
- `pg_trgm`은 DB의 문자 분류가 UTF-8일 때만 한글을 비교합니다. `compose.yaml`의 PostgreSQL image는 기본값이 `en_US.utf8`이라 그대로 쓰면 됩니다. DB를 따로 만들 때 locale을 `C`로 두면 한글 이름의 점수가 0이 됩니다.

## 실제 LLM으로 확인

자동 테스트는 고정된 응답을 주는 가짜 LLM을 쓰므로, 실제 LLM의 답변은 Postman으로 직접 확인해야 합니다. 

**주의: **질문마다 OpenAI API 비용이 듭니다.**

1. `.env`의 `OPENAI_API_KEY`에 key를 넣습니다. 모델은 `configs/01-baseline.toml`의 `[llm] model`입니다.
2. 서버를 실행하고 계정과 샘플 공고를 넣습니다.
   ```bash
     docker compose up --build -d --wait
     docker compose exec api python -m src add-consultant --email consultant1@example.com --name 김입찰
     # 가짜 데이터로 가볍게 테스트하고싶으면
     docker compose exec api python -m src load-documents --file src/db/sample_documents.csv
   ```
3. Postman collection의 `5. 에이전트 기본 답변` 폴더를 위에서부터 요청을 보냅니다. 이 폴더는 실제 공고를 묻습니다. [실제 공고 적재](#공고-메타데이터-적재)와 [Chroma 색인](#chroma-서버와-색인)을 마친 서버에서 보내고, 기대 결과는 요청마다 설명에 있습니다. 샘플 공고로 실행한 기록은 [BACKLOG.md 5단계](BACKLOG.md#5-에이전트-기본-답변)의 테스트케이스 표에 있습니다.
4. citation의 `page`가 인용문이 있는 page인지는 `6. 인용문의 실제 page` 폴더로 확인합니다. 요청마다 Postman console에 `doc_id`, `page`, `quote`가 찍히니 그 page의 PDF와 대조합니다([BACKLOG.md 13단계](BACKLOG.md#13-인용문의-실제-page)).

5. 고객사 질문은 [고객사 프로필 적재](#고객사-프로필-적재)를 마친 뒤 Postman collection의 `8. 고객사 프로필` 폴더로 보냅니다. 기대 결과는 [BACKLOG.md 14단계](BACKLOG.md#14-고객사-프로필)의 테스트케이스 표(TC-CLT-03 ~ 08)와 요청의 설명에 있습니다.

- 답변이 실패하면 `docker compose logs api`에 오류 종류와 실패한 위치가 남습니다.
- 에이전트가 어떤 도구를 어떤 순서로 불렀는지는 [에이전트 흐름 추적](#에이전트-흐름-추적)으로 확인할 수 있습니다.

## Postman으로 확인

`tests/postman/rfp-insight.postman_collection.json`을 Postman에 import하면 login부터 message 전송, 지난 message와 대화 목록 조회, 공고 metadata와 PDF 조회, 에이전트 답변까지 순서대로 보낼 수 있습니다. 준비와 실행 방법은 collection의 설명에 있습니다.

- message를 보내는 요청은 실제 LLM을 호출합니다. [실제 LLM으로 확인](#실제-llm으로-확인)의 준비가 필요합니다.
- `7. 답변 실패와 재시도` 폴더는 `OPENAI_API_KEY`를 바꿔 가며 직접 실행합니다. Collection Runner에서는 뺍니다.
- collection 변수 `email`, `password`에는 [계정 등록](#계정-등록)으로 만든 값을 넣습니다. 값을 넣은 채로 export해 commit하지 않습니다.
- API를 바꾸면 이 파일도 같은 PR에서 고칩니다.

## 에이전트 흐름 추적

질문 하나에 에이전트가 어떤 node를 거쳤고, 어떤 도구를 어떤 인자로 불렀고, 얼마나 걸렸는지 봅니다. LangGraph는 node를 하나 실행할 때마다 state를 DB의 `checkpoints` 테이블에 저장하고, `scripts/trace_conversation.py`가 이 기록을 읽습니다. DB를 읽기만 하고 LLM을 부르지 않으므로 비용이 없습니다.

서버를 Docker로 실행하고 질문을 보낸 뒤, 저장소 폴더에서 실행합니다.

1. conversation ID를 찾습니다. 최근 20개가 나옵니다.
   ```bash
     docker compose exec -T api python - < scripts/trace_conversation.py
   ```
   ```text
   최근 conversation (conversation ID, 만든 시각, 질문 수, 첫 질문)
     c_2    2026-12-21 00:00  1개  스마트 가로등 통합관제 예산 얼마야?
     c_1    2026-12-20 23:50  1개  스마트 가로등 통합관제 보안 요구사항 정리해줘
   ```
2. 그 conversation의 흐름을 봅니다.
   ```bash
     docker compose exec -T api python - c_2 < scripts/trace_conversation.py
   ```
   ```text
   질문 1  (2026-12-21 00:00:40 KST)
     00:00:40  start    0.00초  질문: 스마트 가로등 통합관제 예산 얼마야?
     00:00:42  agent    1.91초  → select_rfp_with_metadata({"project_name": "스마트 가로등 통합관제", "limit": 10, "sort": "relevance"})
                               (입력 1912 token 중 cache 0, 출력 39)
     00:00:42  tools    0.05초  ← select_rfp_with_metadata: {"total": 2, "missing_value_count": 0, "documents": [{"doc_id": "R923", …
                               출처 8개 (+8)
     00:00:44  agent    1.78초  → select_metadata_with_doc_ids({"doc_ids": ["R923"]})
                               (입력 2550 token 중 cache 1909, 출력 24)
     00:00:44  tools    0.01초  ← select_metadata_with_doc_ids: {"documents": [{"doc_id": "R923", …
     00:00:48  agent    4.52초  → 답변을 냄
                               (입력 2877 token 중 cache 2547, 출력 118)
     00:00:48  answer   0.01초  answer: **스마트 가로등 통합관제** 사업예산은 **3억 5천만 원**이며, 부가가치세 포함입니다.[1]
                                 [1] R923 12쪽 “사업예산: 350,000,000원 (VAT 포함)”
     합계: 8.3초, LLM 호출 3번, 도구 실행 2번, agent의 token 입력 7339 / 출력 181
   ```
3. 도구 결과와 답변은 200자까지만 나옵니다. 모두 보려면 `--full`을 붙입니다.
   ```bash
     docker compose exec -T api python - c_2 --full < scripts/trace_conversation.py
   ```

**출력 읽는 법**


| 표시                 | 뜻                                                                                                                                   |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| `질문 n`             | 질문 하나의 기록. 같은 conversation의 다음 질문은 `질문 2`, `질문 3`으로 이어짐                                                                             |
| 둘째 열               | 실행한 node. `start`는 질문을 받은 시점                                                                                                        |
| 셋째 열               | 그 node가 걸린 시간. `agent`는 LLM 응답을 기다린 시간. `answer`는 출처 검사만 하므로 다시 쓰게 할 때만 길어짐                                                                                    |
| `→ 도구(인자)`         | `agent`의 LLM이 고른 도구와 인자                                                                                                             |
| `← 도구: 결과`         | `tools`가 LLM에 돌려준 결과. 인자가 틀려 실패하면 도구 이름 뒤에 `[error]`                                                                                |
| `출처 n개 (+m)`       | 인용할 수 있는 출처(`sources`)의 수. `(+m)`이 없는 `tools` 줄은 새 근거를 찾지 못한 호출                                                                     |
| `→ 답변을 냄`          | `agent`의 LLM이 `AnswerDraft`를 불러 답변을 냄. 다음이 `answer`이고 답변 본문은 그 줄에 표시 |
| `도구 없이 끝냄`         | `agent`가 도구를 부르지 않고 글로만 답함. 지금은 도구를 꼭 부르게 하므로 나오지 않고, 답변을 `answer`가 쓰던 때의 기록에서 `준비됨`으로 나옴                                                                                               |
| `[n] R923 12쪽 “…”` | 답변에 붙은 citation                                                                                                                     |
| `출처가 틀려 다시 씀`      | 답변의 번호나 `source_id`가 틀려 `answer`가 다시 씀. 틀린 이유와 버린 답변을 함께 표시                                                                         |
| `실패: 오류 종류`        | 그 node가 오류로 끝남. 오류 문구는 API key 일부가 들어 있을 수 있어 종류만 표시. `AnswerFormatError`는 틀린 이유와 버린 답변도 표시. 실패한 위치는 `docker compose logs api`에서 확인 |
| `재시도로 성공`          | 실패한 질문을 다시 보내, 실패한 node부터 이어서 실행함. 이 줄의 걸린 시간에는 다시 보낼 때까지 기다린 시간이 들어 있음                                                             |
| `끝나지 않음`           | 답변까지 가지 못한 질문. 실패한 뒤 재시도하지 않았거나 지금 실행 중                                                                                             |


- `.venv`가 있으면 `python scripts/trace_conversation.py c_2`로도 실행합니다. `.env`의 `RFP_DATABASE_URL`이 실행 중인 DB를 가리켜야 합니다. `<`를 쓸 수 없는 PowerShell에서는 이 방법을 씁니다.
- LLM에 보낸 지시문과, `answer`가 답변을 다시 쓰게 할 때의 LLM 호출 token 수는 checkpoint에 남지 않아 나오지 않습니다. 지시문은 `src/agents/prompts.py`에 있습니다.
- conversation을 지우는 기능이 없으므로 기록은 DB volume을 지울 때(`docker compose down -v`)까지 남습니다.

## DB 구조 버전

테이블 구조는 [Alembic](https://alembic.sqlalchemy.org/) revision으로 관리합니다. `api`가 시작할 때 `upgrade head`를 실행하므로, `git pull` 뒤 `docker compose up`만 해도 DB가 최신 구조가 됩니다.


| 테이블                                                                | 관리                                            | 버전 기록                   |
| ------------------------------------------------------------------ | --------------------------------------------- | ----------------------- |
| `consultants`, `conversations` 등 앱 테이블                             | `src/db/migrations/versions/`의 revision       | `alembic_version`       |
| `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` (LangGraph) | `AsyncPostgresSaver.setup()`. `api`가 시작할 때 실행 | `checkpoint_migrations` |


LangGraph 테이블의 구조와 저장 형식은 라이브러리가 정하므로 직접 고치지 않습니다. `requirements.txt`의 `langgraph`, `langgraph-checkpoint`, `langgraph-checkpoint-postgres` 버전을 올릴 때는 세 개를 함께 올리고, 기존 DB에서 되묻기에 이어서 답하기(BACKLOG TC-MSG-05)가 되는지 확인합니다. `conversations`와 FK는 없고 `thread_id`가 `c_7` 형식의 conversation ID입니다.

**테이블을 바꿀 때**

1. `src/db/models.py`를 고칩니다.
2. 로컬 DB를 최신으로 맞춘 상태에서 revision을 만듭니다. 번호는 4자리 순번입니다.
   ```bash
     alembic revision --autogenerate --rev-id 0005 -m "add_something"   # 0005_add_something.py
   ```
3. 만들어진 파일을 반드시 읽고 고칩니다. 컬럼 이름 변경은 "삭제 + 추가"로 만들어지므로 `op.alter_column`으로 바꿉니다. `downgrade`도 확인합니다.
4. revision 파일은 `models.py`를 import하지 않고 `op.create_table` 등을 직접 씁니다. model이 나중에 바뀌어도 옛 revision의 결과가 달라지지 않게 하기 위함입니다.
5. `models.py`와 revision은 같은 PR에 넣습니다. `tests/test_migrations.py`가 둘의 차이와 head 개수를 검사합니다.

**지킬 것**

- develop에 병합된 revision은 고치지 않습니다. 바꿀 것이 있으면 새 revision을 만듭니다.
- PR을 연 동안 다른 revision이 develop에 병합되면, rebase한 뒤 번호와 `down_revision`을 다시 맞춥니다. 맞추지 않으면 head가 2개가 되어 테스트가 실패합니다.
- 다른 branch로 바꿨는데 DB가 코드보다 최신이면 `api`가 시작하지 않고 log에 모르는 revision 번호를 표시합니다. 원래 branch에서 `alembic downgrade <돌아갈 revision>`을 실행한 후 다시 시작합니다. DB 초기화 목적으로 `down -v`를 실행하면 Chroma 색인도 삭제됩니다.


| 명령                                   | 용도                                  |
| ------------------------------------ | ----------------------------------- |
| `alembic upgrade head`               | 수동 적용. 서버를 켤 때 자동으로 실행되므로 보통은 필요 없음 |
| `alembic downgrade -1`               | 한 단계 되돌리기                           |
| `alembic current`, `alembic history` | 현재 버전과 이력 확인                        |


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

`pytest`는 커밋한 노트북도 검사합니다(`tests/test_notebook_outputs.py`). 점수처럼 숫자만 나오는 셀의 출력은 정리 명령을 거치면 남겨도 되지만,
그 밖의 출력(RFP 내용이나 개인 PC의 경로가 남을 수 있음)이나 `ALLOW_MODEL_CALLS = True`, `RUN = True`, `REAL = True`가 있으면 실패합니다.
정리한 뒤 출력을 남긴 셀의 코드를 고쳐도 실패하므로, 고쳤으면 다시 정리합니다.
CI는 Push한 뒤에 실행되므로, 노트북은 커밋하기 전에 저장하고 직접 정리합니다.

```bash
.venv/bin/python scripts/clean_notebook.py notebooks/02-top-k-9.ipynb
git add notebooks/02-top-k-9.ipynb
.venv/bin/python -m pytest tests/test_notebook_outputs.py
```

출력을 남길 셀은 `scripts/clean_notebook.py`의 `KEEP_CELLS`에 있습니다. 실험 템플릿을 쓰지 않는 노트북의 출력을 남겨야 하면,
RFP 내용이 없는지 리뷰에서 확인한 뒤 같은 파일의 `EXEMPT`에 경로를 추가합니다.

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

점검에는 API Key가 필요 없습니다. `OPENAI_API_KEY`는 서버를 켤 때만 확인하고,
실제 Key는 개인 환경의 `.env`나 서버의 인증정보 관리 수단에서 주입합니다.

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