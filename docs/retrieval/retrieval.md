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

## Agent 검색 계약

검색 CLI와 평가는 [Retriever 계약](../../src/retrieval/contract.py)을 구현한 같은 클래스를 사용한다. 이미 색인된 코사인 거리 저장소를 전달하면 검색기 생성 시 재색인하지 않는다. Agent의 실제 검색기 교체는 별도 통합 단계에서 진행한다.

```python
from src.retrieval.chroma_retriever import ChromaRetriever

retriever = ChromaRetriever(store, aliases)
hits = await retriever.retrieve(query, doc_ids=doc_ids, top_k=settings.retrieval.top_k)
```

`doc_ids=None`은 전체 검색이다. 빈 목록이면 질문 임베딩 없이 빈 결과를 반환한다. 원본 청크의 `duplicate_doc_ids`로 만든 `aliases`를 전달하면 중복 문서 ID로도 대표 문서를 찾을 수 있다.

## 반환 형태

| 호출 | 반환값 | 용도 |
|---|---|---|
| `await retriever.retrieve(query, doc_ids, top_k)` | `list[RetrievedChunk]` | 첫 줄 머리말을 제외한 본문, 문서·청크 ID, 페이지 범위, 유사도, spans를 반환한다.|
| `format_context(results, documents)` | `str` | CLI가 출력하는 문자열이다. 각 본문 앞에 문서 ID, 기관명, 사업명, 페이지를 붙인다. |
| 평가용 [`search_chroma()`](../../evaluation/retrieval/baseline.py) | `list[RetrievedChunk]` | 청크 ID, 문서 ID, 본문, 페이지 범위와 유사도 점수(`1 - 거리`)를 반환한다. |

`spans`는 본문을 이루는 조각마다 `[앞 조각과의 구분자, 페이지, 시작, 끝]`을 적은 목록이다. API 서버는 답변의 citation에 인용문의 출처 페이지를 넣을 때 쓴다. Chroma 색인에는 청크의 페이지 범위만 있고, LLM이 인용한 인용문의 정확한 페이지에 대한 정보는 없으므로 [`create_retriever()`](../../src/retrieval/factory.py)가 청크 파일에서 `chunk_id → spans` 딕셔너리를 만들어 `ChromaRetriever`를 생성할 때 함께 넘긴다. `ChromaRetriever`객체 생성 시 이 딕셔너리를 넘기지 않는다면 `RetrievedChunk`의 `spans`는 항상 빈 리스트이다.

**결과 해석** · 점수 하한이 없어 관련성이 낮은 청크도 반환될 수 있다. 필터에 맞는 문서가 없으면 빈 목록을 반환한다.

## 검색 테스트

[test_chroma_store.py](../../tests/test_chroma_store.py)는 로컬 임베딩으로 컬렉션 간 격리, 검색 및 필터 동작을 검증한다. 아래 명령은 공통 API·DB 테스트 설정을 건너뛴다.

```bash
python -m pytest -q --noconftest tests/test_chroma_store.py tests/test_retrieval_contract.py
```
