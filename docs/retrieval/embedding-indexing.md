# 1. 청크 임베딩과 Chroma 저장

[검색 흐름](retrieval.md) · [검색 평가](retrieval-evaluation.md)

청킹 담당자가 전달한 `structure_v2` 파일을 설정 TOML의 `[chunking] path` 위치에 둔다. 경로는 `RFP_DATA_DIR` 기준이고, 기본 설정에서는 `data/processed/chunks/structure-v2/structure_chunks.jsonl`다. 이미 분할된 청크의 **머리말과 본문 전체**를 임베딩한다.

실제 임베딩은 선택한 TOML의 `[embedding]`(`provider`, `model`)을 따른다. `provider`가 `openai`면 개인 `.env` 또는 프로세스 환경변수에 `OPENAI_API_KEY`, `local`이면 `RFP_LOCAL_EMBEDDING_BASE_URL`(OpenAI 호환 로컬 임베딩 서버 주소)을 설정한다. 값이 없으면 색인 전에 오류가 표시된다. 로컬 데모에는 둘 다 필요 없다. 키는 TOML이나 평가 결과에 기록하지 않는다.

## 청크 하나가 저장되는 과정

| 순서 | 관련 파일과 함수 | 처리 내용 |
|---|---|---|
| 1 | [embedding_input.py](../../src/chunking/embedding_input.py) · `read_chunks()` | JSONL을 한 줄에 한 청크씩 읽는다. |
| 2 | [documents.py](../../src/vectorstore/documents.py) · `structure_documents()` | 필수 필드를 검사하고 1번 파일의 `to_records()`로 변환한 뒤 LangChain 문서로 만든다. |
| 3 | [01-baseline.toml](../../configs/01-baseline.toml) · [openai_embeddings.py](../../src/embeddings/openai_embeddings.py) | `--openai` 또는 `--configs-provider`를 지정하면 `create_embeddings()`가 선택한 TOML의 `embedding.provider`와 `embedding.model`(기본 설정은 `openai`, `text-embedding-3-small`)로 임베딩을 준비한다. 기본 실행은 [demo_embeddings.py](../../src/embeddings/demo_embeddings.py)의 로컬 임베딩을 쓴다. |
| 4 | [chroma.py](../../src/vectorstore/chroma.py) · `index_documents()` | Chroma 컬렉션을 만들고 256개씩 `add_documents()`를 호출한다. 이때 본문을 벡터로 변환하고 벡터·텍스트·메타데이터를 함께 저장한다. |

원본 `chunk_id`가 저장 ID다. 검색용 메타데이터에는 `chunk_id`, `doc_id`, `agency`, `title`, `page`, `page_end`를 남긴다. `spans`는 색인에 넣지 않는다. 평가와 서버(citation의 페이지)는 원본 JSONL에서 ID로 조회한다.

임베딩에는 머리말과 본문을 모두 사용한다. 검색 결과의 `RetrievedChunk.text`에는 첫 줄 머리말을 제외한 본문만 담는다. 본문이 없으면 색인 전에 오류를 반환한다.

## 최초 색인과 재사용

프로젝트 루트에서 [Docker 설정](../development.md)을 준비한 뒤 Chroma를 실행한다. 아래 색인 명령 중 사용할 모델에 맞는 하나를 선택한다. API 서버가 검색할 색인은 서버와 같은 설정 파일로 `--openai` 또는 `--configs-provider`를 붙여 만든다.

```bash
docker compose up -d --wait chroma
# 로컬 데모
python -m src.pipelines.rag.build_index
# OpenAI 유료 색인. [embedding] provider가 openai일 때만 받는다
python -m src.pipelines.rag.build_index --openai
# 설정 파일의 [embedding] provider(openai 또는 local)로 색인
python -m src.pipelines.rag.build_index --configs-provider
```

검색 확인(`src.pipelines.rag.search`), 검색 평가(`evaluation.retrieval.experiment`)도 같은 옵션을 받는다. `--openai`와 `--configs-provider`는 함께 쓸 수 없다.

청크 파일은 선택한 TOML의 `[chunking] path`로 정하고, 명령줄 옵션으로는 바꿀 수 없다. 색인, 검색 확인, 검색·생성 평가, API 서버가 같은 값을 읽으므로, 같은 TOML을 쓰면 같은 파일과 색인을 쓴다. 다른 청크 파일을 색인하려면 그 파일을 `processed/chunks/{청크 버전}/`에 두고 `path`에 적은 [실험설정](../experiment-naming.md)을 `RFP_CONFIG_FILE`로 선택한다.

컬렉션 이름은 `vectorstore.collection_name` 접두사, 제공자, 모델명과 원본 파일의 해시로 결정된다. 같은 색인 명령을 반복하거나 K만 바꿀 때는 완료된 색인을 재사용한다. 검색·평가는 문서를 다시 임베딩하지 않는다. OpenAI 사용 시 질문 임베딩 비용은 발생한다.

파일 내용이나 모델을 바꾸면 새 색인 명령이 필요하며 이전 컬렉션은 보존한다. 파일을 옮기거나 `path`만 고친 경우에는 해시가 같으므로 기존 색인을 재사용한다. 색인이 중단되면 `building` 상태가 남는다. 진행 중인 작업이 없는지 확인한 뒤 다른 접두사로 새 색인을 만들 수 있다. 이미 임베딩한 청크에도 비용이 다시 발생할 수 있다. `ready` 상태, 모델, 파일 해시, 거리 기준, 저장 건수와 차원이 맞는 컬렉션만 사용한다.

데이터는 `chroma-data` 볼륨에 저장된다. `docker compose down`으로 종료해도 유지되지만 `docker compose down -v`는 PostgreSQL 데이터와 색인을 함께 삭제한다.
