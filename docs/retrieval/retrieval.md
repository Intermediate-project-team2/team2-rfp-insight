# 2. 질문에서 근거 청크까지

[임베딩과 저장](embedding-indexing.md) · [검색 평가](retrieval-evaluation.md)

## 실행

프로젝트 루트에서 실행한다. `RFP_CONFIG_FILE`로 지정한 TOML의 `retrieval.top_k`를 사용하며, `--k`를 지정하면 해당 실행에서 우선 적용한다. 기본 청크 경로는 `RFP_DATA_DIR` 아래의 `processed/structure_chunks.jsonl`이다. `--structure 파일경로`로 다른 청크를 선택할 수 있다.

```bash
# 색인 없이 처음 세 청크 확인
python -m src.pipelines.rfp_baseline --preview

# 로컬 임베딩으로 검색 동작 확인
python -m src.pipelines.rfp_baseline "제안서 제출 기한은?"

# 실제 의미 검색 · OPENAI_API_KEY 필요, 유료
python -m src.pipelines.rfp_baseline --openai
```

질문을 생략하면 대화형으로 실행된다. 같은 색인에서 여러 질문을 검색할 수 있고 빈 줄을 입력하면 종료한다.

## 검색 흐름과 관련 파일

```text
K와 문서 필터 설정 → 질문 임베딩 → Chroma 코사인 거리순 검색
                                           ↓
                       출처와 본문 출력 ← 상위 K개 청크
```

1. [rfp_baseline.py](../../src/pipelines/rfp_baseline.py)의 `main()`이 구조 청크를 읽어 Chroma에 색인하고 검색기를 준비한다.
2. [rfp_search.py](../../src/retrieval/rfp_search.py)의 `get_retriever()`가 검색 개수와 필터를 설정한다. [baseline.toml](../../configs/baseline.toml)의 기본값은 **K=4**다. `--k`로 변경할 수 있다.
3. `--agency`나 `--title`을 지정하면 `matches()`가 기관명과 사업명을 비교해 대상 문서 ID를 추린다. 정규화한 문자열이 부분 일치하거나 문자열 유사도가 `retrieval.metadata_similarity_threshold` 이상이면 일치로 본다. 기본 설정은 0.75이며 벡터 검색 점수에는 적용하지 않는다. 두 조건을 지정하면 둘 다 충족해야 한다.
4. `retriever.invoke(question)`이 색인과 같은 모델로 질문을 벡터화한다. Chroma는 코사인 거리가 가까운 순으로 최대 K개를 반환한다.

## 반환 형태

| 호출 | 반환값 | 용도 |
|---|---|---|
| `retriever.invoke(question)` | `list[Document]` | 각 청크의 `page_content`와 `metadata`에서 본문과 출처를 읽는다. |
| `format_context(results)` | `str` | CLI가 출력하는 문자열이다. 각 본문 앞에 문서 ID, 기관명, 사업명, 페이지를 붙인다. |
| 평가용 [`search_chroma()`](../../evaluation/baseline.py) | `list[RetrievedChunk]` | 청크 ID, 문서 ID, 본문, 페이지 범위와 유사도 점수(`1 - 거리`)를 반환한다. |

**결과 해석** · 점수 하한이 없어 관련성이 낮은 청크도 반환될 수 있다. 필터에 맞는 문서가 없으면 빈 목록을 반환한다.

## 검색 테스트

[test_chroma_store.py](../../tests/test_chroma_store.py)는 로컬 임베딩으로 컬렉션 간 격리, 검색 및 필터 동작을 검증한다. 아래 명령은 공통 API·DB 테스트 설정을 건너뛴다.

```bash
python -m pytest -q --noconftest tests/test_chroma_store.py
```
