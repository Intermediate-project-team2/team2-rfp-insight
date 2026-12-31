# 2. 질문에서 근거 청크까지

[임베딩과 저장](embedding-indexing.md) · [검색 평가](retrieval-evaluation.md)

## 실행

미리보기 외에는 [최초 색인](embedding-indexing.md)을 먼저 완료하고 같은 모델 옵션과 청크 파일을 사용한다. 프로젝트 루트에서 실행한다. `RFP_CONFIG_FILE`로 지정한 TOML의 `retrieval.top_k`를 사용하며, `--k`를 지정하면 해당 실행에서 우선 적용한다. 청크 파일은 같은 TOML의 `[chunking] path`(`RFP_DATA_DIR` 기준)로 정한다.

```bash
# 색인 없이 처음 세 청크 확인
python -m src.pipelines.rag.search --preview

# 로컬 임베딩으로 검색 동작 확인
python -m src.pipelines.rag.search "제안서 제출 기한은?"

# 실제 의미 검색 · OPENAI_API_KEY 필요, 유료
python -m src.pipelines.rag.search --openai

# 설정 파일의 [embedding] provider(openai 또는 local)로 검색
python -m src.pipelines.rag.search --configs-provider
```

질문을 생략하면 대화형으로 실행된다. 같은 색인에서 여러 질문을 검색할 수 있고 빈 줄을 입력하면 종료한다.

## 검색 흐름과 관련 파일

```text
K와 문서 필터 설정 → 질문 임베딩 → Chroma 코사인 거리순 검색
                                           ↓
                       출처와 본문 출력 ← 상위 K개 청크
```

1. [search.py](../../src/pipelines/rag/search.py)의 `main()`이 구조 청크를 읽어 기존 Chroma 색인을 검증한 뒤 검색기를 준비한다.
2. [filters.py](../../src/retrieval/filters.py)의 `filter_doc_ids()`가 검색할 문서 ID를 추린다. [01-baseline.toml](../../configs/01-baseline.toml)의 기본값은 **K=4**다. `--k`로 변경할 수 있다.
3. `--agency`나 `--title`을 지정하면 `matches()`가 기관명과 사업명을 비교해 대상 문서 ID를 추린다. 정규화한 문자열이 부분 일치하거나 문자열 유사도가 `retrieval.metadata_similarity_threshold` 이상이면 일치로 본다. 베이스라인에서는 1.0으로 설정해 정규화 후 부분 일치만 허용한다. 이 기준은 벡터 검색 점수에는 적용하지 않는다. 두 조건을 지정하면 둘 다 충족해야 한다.
4. [ChromaRetriever](../../src/retrieval/chroma_retriever.py)의 `retrieve()`가 색인과 같은 모델로 질문을 벡터화한다. Chroma는 코사인 거리가 가까운 순으로 최대 K개를 반환한다.

## parent-child 검색

작은 child 청크로 찾고, 답변에는 그 child가 속한 큰 parent 청크를 쓰는 방식이다. 설정 파일에 `[parent_child]`가 있으면 쓰고, 없으면 위의 흐름대로 찾은 청크를 그대로 돌려준다.

```toml
[chunking]
method = "structure_v2"
path = "processed/chunks/v1-trim-ocr-v1-child-b-300-o10/structure_chunks.jsonl"          # child. 이 파일로 색인을 만든다

[vectorstore]
collection_name = "rfp-v1-trim-ocr-v1-child-b-300-o10"                                    # child 색인의 접두사

[parent_child]
parent_path = "processed/chunks/v1-trim-ocr-v1-structure-v16/structure_chunks.jsonl"     # parent. 색인하지 않는다
candidate_k = 20                                                                          # 질문마다 찾을 child 수. top_k 이상, 100 이하
```

```text
질문 → child 색인에서 candidate_k개 검색 → 같은 parent의 child를 하나로 합침 → parent 최대 top_k개
```

- parent의 점수는 그 parent의 child 중 가장 높은 점수다. 본문, 페이지, `chunk_id`, `spans`는 parent의 값이다.
- 서로 다른 parent가 `top_k`개보다 적으면 적은 대로 돌려준다. child를 더 찾아 채우지 않는다.
- child 파일의 각 행에는 parent의 `chunk_id`를 적은 `parent_chunk_id`가 있어야 한다. 구조 청킹이 나눈 조각을 묶는 `parent_id`와는 다른 필드다.
- parent는 [`read_parents()`](../../src/retrieval/factory.py)가 검색기를 만들 때 한 번 읽어 메모리에 둔다. child의 parent가 파일에 없거나, 공고가 다르거나, child 본문이 parent 본문 안에 없으면 `ConfigurationError`로 멈춘다. parent 파일의 형식이 틀려도 같다. `chunk_id`는 문서 안의 순번이라 다른 방법으로 나눈 파일에도 같은 값이 있어 본문까지 확인한다.
- `[chunking] method`에는 child 파일의 `method`를 적는다. parent 파일의 `method`는 이 값과 달라도 된다.
- 색인 CLI는 그대로 쓴다. `[chunking] path`의 child만 색인한다.
- [검색 평가](retrieval-evaluation.md#parent-child-검색의-평가)는 근거 지표만 재고 문서 지표는 비워 둔다.

## 하이브리드 검색

벡터 검색에 BM25(낱말 검색)를 더하는 방식이다. 벡터 검색은 뜻이 비슷한 글을 찾고, BM25는 질문과 같은 낱말이 든 글을 찾는다. 설정 파일에 `[hybrid]`가 있으면 쓰고, `[parent_child]`가 함께 있어야 한다.

```toml
[retrieval]
top_k = 8                 # 두 검색을 합쳐 돌려줄 parent 수

[parent_child]
parent_path = "processed/chunks/v1-trim-ocr-v1-structure-v16/structure_chunks.jsonl"
candidate_k = 20          # 벡터 검색과 BM25가 각각 찾을 child 수

[hybrid]
method = "vector_first"   # "vector_first", "bm25_first", "rrf"
n_bm25 = 4                # parent 중 BM25의 몫. 벡터 검색의 몫은 top_k - n_bm25. "rrf"에서는 적지 않는다
```

```text
질문 ┬→ child 색인에서 candidate_k개 검색 ┐
     └→ BM25로 child candidate_k개 검색 ──┴→ method대로 합침 → parent 최대 top_k개
```

| `method` | 합치는 방법 | 검색 평가 |
|---|---|---|
| `vector_first` | 벡터 검색의 parent를 앞에 두고, BM25의 parent 중 겹치지 않는 것을 뒤에 붙인다 | 61번 |
| `bm25_first` | BM25의 parent를 앞에 두고, 벡터 검색의 parent 중 겹치지 않는 것을 뒤에 붙인다 | 62번 |
| `rrf` | 두 검색의 child 순위를 `1 / (60 + 순위)`의 합으로 섞은 뒤 parent로 바꿔 앞에서부터 고른다 | 63번 |

- `top_k`는 두 검색을 합친 수다. 61~63번 설정 파일의 `top_k = 4`는 벡터 검색의 수라서, 같은 검색을 하려면 `top_k = 8`, `n_bm25 = 4`로 적는다. `top_k`가 `n_bm25` 이하이면 설정을 읽을 때 멈춘다.
- 한쪽 검색의 parent가 몫보다 적어도 다른 쪽으로 채우지 않는다.
- BM25는 [`retriever_builder()`](../../src/retrieval/factory.py)가 검색기를 만들 때 `[chunking] path`의 child 전체를 한 번 세어 메모리에 둔다. 색인을 따로 만들지 않는다. 벡터 색인처럼 머리말(기관명, 사업명)까지 넣어 센다.
- 한글은 두 글자씩 잘라 비교하고, 영문과 숫자는 통째로 비교한다([bm25.py](../../src/retrieval/bm25.py)). 형태소 분석기는 쓰지 않는다.
- `doc_ids`로 공고를 좁히면 두 검색 모두 그 공고 안에서 찾는다. 낱말이 얼마나 드문지는 언제나 전체 child로 센다.
- 점수는 `vector_first`에서 벡터 검색의 parent는 벡터 검색의 점수 그대로, BM25가 붙인 parent는 0이다. `bm25_first`와 `rrf`는 `1 / 순위`다. 두 검색의 점수는 단위가 달라 함께 쓰지 않는다.
- 평가를 실행하면 `run_info.json`의 `retrieval.hybrid`에 `method`, `n_bm25`, `n_parents`, BM25의 `k1`·`b`가 남는다. 쓰지 않으면 `null`이다.

### CE 리랭킹과 함께 쓰기

`[hybrid]`와 `[reranking]`을 함께 적으면 하이브리드 검색이 고른 parent를 Cross-Encoder가 다시 줄 세운다([parent_reranker.py](../../src/retrieval/parent_reranker.py)의 `ParentPoolRerankingRetriever`). CE 모델과 `[reranking]`의 값은 [ce-parent-reranking.md](ce-parent-reranking.md)와 같다.

```toml
[retrieval]
top_k = 4                 # CE가 줄 세운 뒤 돌려줄 parent 수

[parent_child]
candidate_k = 40          # 벡터 검색과 BM25가 각각 찾을 child 수

[hybrid]
method = "vector_first"
n_bm25 = 4
n_parents = 8             # CE에 넘길 parent 수. 벡터 검색의 몫은 n_parents - n_bm25

[reranking]
device = "mps"
```

```text
질문 ┬→ child 색인에서 candidate_k개 검색 ┐
     └→ BM25로 child candidate_k개 검색 ──┴→ method대로 합침 → parent 최대 n_parents개 → CE로 재정렬 → parent 최대 top_k개
```

- `[reranking]`이 없을 때 `top_k`가 하던 일(두 검색을 합친 수)을 `n_parents`가 하고, `top_k`는 CE 뒤에 남길 수가 된다. `n_parents`는 `top_k` 이상이고 `n_bm25`보다 커야 한다.
- `n_parents`는 `[reranking]`과 함께 쓸 때만 적는다. 한쪽만 적으면 설정을 읽을 때 멈춘다.
- 두 검색이 찾은 parent 전체를 CE에 넘기려면 `method = "vector_first"`, `n_bm25 = candidate_k`, `n_parents = candidate_k × 2`로 적는다. 벡터 검색의 parent 전부에 BM25의 parent 중 겹치지 않는 것이 모두 붙는다. 순서는 CE가 다시 정하므로 `method`에 따른 차이는 없다.
- CE 점수가 같으면 하이브리드 검색이 돌려준 순서를 따른다. 돌려주는 `score`는 CE 점수(logit)다.
- CE가 본문을 읽는 시간은 넘긴 parent 수에 비례한다(Mac MPS에서 parent 하나에 약 0.1초).
- 에이전트 평가(`evaluation.agent.agent_run`)는 CE에 넘긴 parent 전체를 `agent_records.jsonl`의 `searches[].rerank`에 남긴다. 형식은 [agent-evaluation.md](../agent-evaluation.md)에 있다.

## Agent 검색 계약

서버, 검색 CLI, 평가는 [Retriever 계약](../../src/retrieval/contract.py)을 구현한 검색기를 [`retriever_builder()`](../../src/retrieval/factory.py)로 만든다. `[parent_child]`가 있으면 `ParentChildRetriever`, 없으면 `ChromaRetriever`다. `[hybrid]`나 `[reranking]`이 함께 있으면 `HybridRetriever`, `ParentRerankingRetriever`, `ParentPoolRerankingRetriever` 중 하나다. `ChromaRetriever`를 직접 만들면 `[parent_child]`가 있어도 child를 그대로 돌려주므로 이 함수를 쓴다. 이미 색인된 코사인 거리 저장소를 전달하면 검색기 생성 시 재색인하지 않는다.

```python
from src.retrieval.factory import retriever_builder

build_retriever = retriever_builder(settings, rows)   # rows는 [chunking] path의 청크 파일
retriever = build_retriever(store)
hits = await retriever.retrieve(query, doc_ids=doc_ids, top_k=settings.retrieval.top_k)
```

`doc_ids=None`은 전체 검색이다. 빈 목록이면 질문 임베딩 없이 빈 결과를 반환한다. 원본 청크의 `duplicate_doc_ids`로 `aliases`를 만들어 넘기므로 중복 문서 ID로도 대표 문서를 찾을 수 있다.

## 반환 형태

| 호출 | 반환값 | 용도 |
|---|---|---|
| `await retriever.retrieve(query, doc_ids, top_k)` | `list[RetrievedChunk]` | 첫 줄 머리말을 제외한 본문, 문서·청크 ID, 페이지 범위, 유사도, spans를 반환한다.|
| `format_context(results, documents)` | `str` | CLI가 출력하는 문자열이다. 각 본문 앞에 문서 ID, 기관명, 사업명, 페이지를 붙인다. |
| 평가용 [`search_chroma()`](../../evaluation/retrieval/baseline.py) | `list[RetrievedChunk]` | 청크 ID, 문서 ID, 본문, 페이지 범위와 유사도 점수(`1 - 거리`)를 반환한다. |

`spans`는 본문을 이루는 조각마다 `[앞 조각과의 구분자, 페이지, 시작, 끝]`을 적은 목록이다. API 서버는 답변의 citation에 인용문의 출처 페이지를 넣을 때 쓴다. Chroma 색인에는 청크의 페이지 범위만 있고, LLM이 인용한 인용문의 정확한 페이지에 대한 정보는 없으므로 [`retriever_builder()`](../../src/retrieval/factory.py)가 청크 파일에서 `chunk_id → spans` 딕셔너리를 만들어 `ChromaRetriever`를 생성할 때 함께 넘긴다. `ChromaRetriever`객체 생성 시 이 딕셔너리를 넘기지 않는다면 `RetrievedChunk`의 `spans`는 항상 빈 리스트이다.

**결과 해석** · 점수 하한이 없어 관련성이 낮은 청크도 반환될 수 있다. 필터에 맞는 문서가 없으면 빈 목록을 반환한다.

## 검색 테스트

[test_chroma_store.py](../../tests/test_chroma_store.py)는 로컬 임베딩으로 컬렉션 간 격리, 검색 및 필터 동작과, 찾은 child를 parent로 합치는 규칙을 검증한다. 아래 명령은 공통 API·DB 테스트 설정을 건너뛴다.

```bash
python -m pytest -q --noconftest tests/test_chroma_store.py tests/test_retrieval_contract.py
```
