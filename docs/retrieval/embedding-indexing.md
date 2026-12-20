# 1. 청크 임베딩과 Chroma 저장

[검색 흐름](retrieval.md) · [검색 평가](retrieval-evaluation.md)

청킹 담당자가 전달한 `structure_v2` 파일을 `data/processed/structure_chunks.jsonl`에 둔다. 이미 분할된 청크의 **머리말과 본문 전체**를 임베딩한다.

검색과 평가에서 `--openai`를 사용하려면 개인 `.env` 또는 프로세스 환경변수에 `OPENAI_API_KEY`를 설정한다. 키가 없으면 색인 전에 오류가 표시된다. 로컬 데모에는 키가 필요 없다. 키는 TOML이나 평가 결과에 기록하지 않는다.

## 청크 하나가 저장되는 과정

| 순서 | 관련 파일과 함수 | 처리 내용 |
|---|---|---|
| 1 | [embedding_input.py](../../src/chunking/embedding_input.py) · `read_chunks()` | JSONL을 한 줄에 한 청크씩 읽는다. |
| 2 | [rfp_documents.py](../../src/utils/rfp_documents.py) · `structure_documents()` | 필수 필드를 검사하고 1번 파일의 `to_records()`로 변환한 뒤 LangChain 문서로 만든다. |
| 3 | [baseline.toml](../../configs/baseline.toml) · [rfp_openai.py](../../src/embeddings/rfp_openai.py) | `--openai`를 지정하면 `create_embeddings()`가 선택한 TOML의 `embedding.model`(기본 설정은 `text-embedding-3-small`)을 준비한다. 기본 실행은 [rfp_demo.py](../../src/embeddings/rfp_demo.py)의 로컬 임베딩을 쓴다. |
| 4 | [memory.py](../../src/vectorstore/memory.py) · `build_store()` | Chroma 컬렉션을 만들고 256개씩 `add_documents()`를 호출한다. 이때 본문을 벡터로 변환하고 벡터·텍스트·메타데이터를 함께 저장한다. |

원본 `chunk_id`가 저장 ID다. 검색용 메타데이터에는 `chunk_id`, `doc_id`, `agency`, `title`, `page`, `page_end`를 남긴다. 평가에 필요한 `spans` 등은 원본 JSONL에서 ID로 조회한다.

임베딩에는 머리말과 본문을 모두 사용한다. 검색 결과의 `RetrievedChunk.text`에는 첫 줄 머리말을 제외한 본문만 담는다. 본문이 없으면 색인 전에 오류를 반환한다.

## 저장 범위와 변경 가능성

검색과 평가는 실행할 때마다 **새 메모리 컬렉션**을 만든다. 종료하면 색인이 사라지므로 유료 모델로 재실행하면 전체 청크의 임베딩 비용이 다시 발생한다.

향후 영구 저장이나 서버형 DB를 도입하면 베이스라인의 컬렉션 생성·재사용 방식, 중복 색인 방지 로직, 평가 시 저장 건수 확인 방식이 달라질 수 있다.
