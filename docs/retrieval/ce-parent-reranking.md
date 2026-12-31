# ce-parent-k40 모듈과 에이전트 연결

완료된 **58-ce-parent-k40**의 검색 알고리즘을 `src/retrieval`로 옮겼다. 새 `[reranking]` 섹션을 지정하면 기존 검색기 factory가 CE Parent 검색기를 만든다. 에이전트 도구·그래프의 인자 형식은 그대로다. 이 변경에서는 생성·채점 실험이나 새 CE 추론을 실행하지 않았다.

## 1. 코드와 재현 조건

| 파일 | 역할 |
|---|---|
| `src/retrieval/parent_reranker.py` | Child 후보 전체 확장, Parent 중복 제거, CE 순위, 최종 반환, 요청별 trace |
| `src/retrieval/bge_reranker.py` | 로컬 모델 1회 로딩·재사용, 비동기 호출, 입력 길이·절단 기록 |
| `src/retrieval/factory.py` | 설정에 따른 기존 검색기/CE 검색기 선택 |
| `src/config.py` | 선택적 `[reranking]` 검증. 생략하면 기존 동작 |
| `examples/ce-parent-k40.toml` | 58번과 같은 검색 조건의 실행 프로필. 새 실험 번호는 별도 지정 |
| `evaluation/retrieval/replay_parent_reranking.py` | 기존 전체 CE 점수 캐시로 순위 재현. 모델/API 없음 |
| `requirements-reranking.txt` | CE 선택 시에만 필요한 추가 의존성 |

모듈 브랜치: `feat/ce-parent-reranking`. 최신 확인한 `develop`의 `479448f`에서 분기했다. 원래 실험 코드·설정은 [exp/53-60-ce-reranking](https://github.com/Intermediate-project-team2/team2-rfp-insight/tree/exp/53-60-ce-reranking)에 별도로 보존되어 있다. 이 모듈은 실험 Notebook을 import하거나 실행하지 않는다.

처리 순서는 다음과 같다.

1. 기존 Child Chroma 색인에서 **40개**를 검색한다. 요청한 `doc_ids`를 그대로 검색기에 넘기고, 기존 중복 공고 alias 규칙도 유지한다.
2. 모든 Child를 해당 Parent로 확장하고 중복 Parent를 제거한다. Parent의 dense 점수는 연결된 Child의 최대 점수다. 고유 Parent가 4개보다 적어도 추가 검색으로 채우지 않는다.
3. **전체 고유 Parent**를 `질문 + 기존 Parent 본문`으로 CE 점수화한다. 기존 구조 청크의 첫 줄 머리말을 제거하는 공통 `structure_body` 외에 본문을 수정하지 않는다. 기관명·사업명을 별도로 추가하지 않는다.
4. raw scalar logit 내림차순으로 재정렬한다. 동점은 기존 dense Parent 순위, Parent ID 순이다. dense 점수와 CE 점수의 fusion, RRF, 추가 Metadata Filtering은 없다.
5. 최종 Parent **4개**를 반환한다. 반환 `RetrievedChunk.score`는 CE logit이며 확률·cosine similarity가 아니다. 본문, doc_id, chunk_id, page, spans는 Parent의 값을 유지한다.

모델은 `BAAI/bge-reranker-v2-m3`, revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`이다. 원 실험은 **MPS / FP16 / batch2 / 최대8192 / padding multiple32 / only_second 절단 / eval + inference_mode**를 사용했다. 질문은 절단하지 않고, 한도를 넘으면 오류로 중단한다. 각 질문–본문 쌍의 원래 토큰 수, 실제 입력 토큰 수, 절단 여부를 trace에 남긴다.

## 2. 담당자 환경 준비

Python 3.12 환경에서 저장소 루트를 기준으로 실행한다. 아래 명령은 담당자가 환경을 준비하고 실험할 때 쓰는 것이며 이번 모듈 작성 중 실행하지 않았다.

```bash
python -m pip install -r requirements-reranking.txt
```

`torch==2.16.0`, `transformers==5.27.1`은 실제 CE 실험 버전이다. CPU/CUDA용 torch 설치가 필요한 환경은 해당 장치에 맞는 빌드를 설치하고 정확한 버전을 기록한다. 다른 장치·정밀도·라이브러리 버전에서 logit이나 동점 순위가 완전히 같다는 보장은 없다.

기본은 `local_files_only=true`다. 모델이 없을 때 서버가 자동으로 다운로드하지 않고 시작을 중단한다. 모델을 처음 준비할 때만 다음을 실행한다(외부 네트워크·디스크 필요).

```bash
hf download BAAI/bge-reranker-v2-m3 \
  --revision 953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e \
  --cache-dir data/models
```

`RFP_DATA_DIR`가 다른 위치라면 `--cache-dir`를 `{RFP_DATA_DIR}/models`로 맞춘다. 가중치는 Git에 올리지 않는다. 실행 프로필의 `device="mps"`는 Mac 재현용이다. VM에 MPS가 없으면 시작 시 오류가 난다. CUDA는 `device="cuda"`, CPU는 `device="cpu"` 등으로 **새 실험 설정에서** 명시한다. `precision="float32"`로 바꾸면 원 FP16 실험과 다른 조건이다. `auto`도 지원하지만 실제 선택 장치는 시작 로그의 identity로 확인해야 한다.

팀 VM의 `api` 컨테이너에서 GPU로 돌리는 방법은 [development.md](../development.md#gpu로-ce-리랭킹-켜기-팀-vm)에 있다. 설정은 `configs/87-agent-prompt-rules-ce-hybrid-top-8-cuda.toml`이다.

## 3. 데이터·색인 준비

공유 Drive의 58번 결과만으로는 신규 검색을 실행할 수 없다. 아래 청크 원본과 그 Child로 만든 기존 Chroma 색인이 필요하다. **문서를 재임베딩하거나 색인을 다시 만들 필요는 없다.**

| 대상 | `RFP_DATA_DIR` 기준 경로 | 원 실험 SHA-256 |
|---|---|---|
| Child | `processed/chunks/v1-trim-ocr-v1-child-b-300-o10/structure_chunks.jsonl` | `3ddd7032ec5d0838c56eafe4ed5c5b4da684ce2c9d735b707936bdd64ef32241` |
| Parent | `processed/chunks/v1-trim-ocr-v1-structure-v16/structure_chunks.jsonl` | `28ca4ff952969219d9f3a2a5eb97a675a7554e82f4627c71353125d7437f6d55` |

색인 접두사는 `rfp-v1-trim-ocr-v1-child-b-300-o10`, 임베딩 모델은 `text-embedding-3-small`이다. 기존 코드가 모델·파일 해시를 붙여 실제 collection 이름을 결정한다. Parent는 파일에서 읽으며 색인하지 않는다. Child→Parent 매핑·본문·문서 ID가 맞지 않으면 시작 시 실패한다.

`.env`에는 기존 프로젝트 안내에 따라 `RFP_DATA_DIR`, Chroma 호스트·포트, 임베딩 API 인증, 서버/에이전트용 DB·LLM 설정을 준비한다. 예를 들어 기존 터널이 로컬 8000 포트에 연결됐다면 `RFP_CHROMA_HOST=127.0.0.1`, `RFP_CHROMA_PORT=8000`을 사용한다. API 키는 코드에 넣지 않는다. CE를 켠 서버는 Chroma 호스트가 없을 때 가상 공고로 대체하지 않는다.

## 4. 기존 결과 재현: 유료 호출·모델 추론 없음

공유 Drive의 `runs/58-ce-parent-k40/`를 로컬 `{RFP_DATA_DIR}/runs/`에 그대로 둔다. 이 폴더에는 `setting.toml`, 원 실행 `run_identity.json`, `retrieval/v0`, `retrieval/v1`의 `records.jsonl`과 **전체** `rankings.jsonl`이 필요하다. 원래 번호 미정 폴더 `ce-parent-k40`도 같은 구조라면 사용할 수 있다.

```bash
python -m evaluation.retrieval.replay_parent_reranking \
  --run data/runs/58-ce-parent-k40 \
  --data-dir data
```

이 명령은 원 청크 해시·전체 Parent 후보·dense 순위를 확인하고, 저장된 CE logit을 새 검색기에 주입한다. 기존 공식 지표를 재채점하거나 새 모델을 호출하지 않는다. 이번 실행 결과는 다음과 같다.

```json
{
  "matched_top4_and_full_order": {"v0": 30, "v1": 30},
  "model_calls": 0,
  "api_calls": 0,
  "validation": "cached logits / original chunk hashes; not fresh numerical inference"
}
```

즉 **60/60문항의 전체 Parent 순위와 최종 Top-4가 일치**했다. 이는 모듈의 후보 확장·중복 제거·순위·최종 절단 재현이다. 새 모델 추론의 수치 일치나 새 Chroma 검색 후보 일치를 확인한 것은 아니다.

참고로 원래 58번 결과는 V0 Recall@4 68.3333%, V1 80.0556%, 전체 근거 확보 38/60이었다. V0와 V1은 서로 다른 질문셋이다. 모듈 작성 결과를 새 성능 실험으로 계산하지 않는다.

## 5. 에이전트 연결과 후속 생성 평가

새 번호가 정해지면 예시 프로필을 `configs/{새 번호}-agent-ce-parent-k40.toml`로 복사하고 `.env`의 `RFP_CONFIG_FILE`에 지정한다. **완료된 58번 TOML이나 결과를 바꾸지 않는다.** 예시 파일의 `[llm]`은 기존 설정을 보존했으므로 후속 평가에서 사용할 LLM 조건을 확인한다. 이번 작업은 새 실험 번호를 소비하지 않는다.

서버는 `create_retriever`로 만든 검색기를 `build_agent_graph`에 넘기므로 별도의 그래프 수정은 필요 없다. 직접 연결할 때도 같은 factory를 쓴다.

```python
from src.config import load_settings
from src.retrieval.factory import create_retriever
from src.agents.tools.retrieve import build_retrieve_tool
from src.vectorstore.chroma import create_client

settings = load_settings()
client = create_client(settings.chroma_host, settings.chroma_port)
retriever = create_retriever(settings, client)  # 앱 시작 시 1회. 모델도 1회 로드.
tool = build_retrieve_tool(retriever, session_factory, settings.retrieval.top_k)
# 기존 build_agent_graph는 위 도구 구성을 이미 수행한다.
# 앱 종료 시 client.close(); 요청마다 factory/모델을 다시 만들지 않는다.
```

`session_factory`는 기존 앱의 DB 세션 팩토리다. 검색 도구의 query/doc_ids 인자와 Source artifact 형식은 같다. 출처의 spans를 유지하므로 기존 답변 인용 로직을 그대로 사용할 수 있다. CE 오류는 숨기거나 dense 결과로 바꾸지 않고 호출자에게 전달한다.

에이전트 평가의 CLI·비용 확인·채점·비교 방법은 [기존 평가 가이드](../agent-evaluation.md)를 따른다. 설정 파일만 새 파일로 지정하면 기존 `evaluation.agent.agent_run`도 동일 factory를 사용한다. `run_info.json`에는 CE 모델·revision·정밀도·요청 장치·패키지 버전과 logit 의미를 추가 기록한다. `agent_records.jsonl`의 검색 점수도 CE logit이 된다.

**범위 차이에 주의한다.** 원 실험은 V0/V1 모두 전체 98문서를 검색했다. 현재 공식 에이전트 평가는 `evaluation/corpus.py`에 따라 V0 10문서, AG-V0 8문서로 제한하고, 에이전트가 검색 질의·doc_ids를 선택한다. 이 동작을 바꾸지 않았다. 에이전트 생성 결과를 58번 검색 수치와 직접 전후 비교하지 않는다. 후속 생성 평가에서는 CE 미적용 대조군과 CE 적용군의 질문·문서 범위·LLM·프롬프트·최종 K를 같게 맞추고 새 번호를 각각 부여한다. 유료 생성·채점 실행은 별도다.

## 6. 요청별 진단과 검증 범위

직접 만든 `ParentRerankingRetriever`에는 `await retriever.retrieve_with_trace(query, doc_ids, top_k=4)`가 있다. `(hits, trace)`의 `trace.parents`는 전체 고유 Parent 순위다. 각 항목에서 `candidate.dense_score`, `candidate.dense_rank`, `ce.score`, `ce.original_tokens`, `ce.input_tokens`, `ce.truncated`, `rank`를 확인한다. `ParentPoolRerankingRetriever`(`[hybrid]`와 함께 쓸 때)에도 같은 메서드가 있고, 이때 `dense_rank`와 `dense_score`는 하이브리드 검색이 돌려준 순위와 점수이며 `child_count`는 `None`이다. 에이전트 평가(`evaluation.agent.agent_run`)의 recorder는 이 메서드로 전체 후보의 순위와 점수를 `agent_records.jsonl`의 `searches[].rerank`에 본문 없이 남긴다. 그 밖의 진단이 필요하면 이 메서드를 직접 불러 별도 로컬 기록을 남긴다. `trace`에 본문 객체도 연결돼 있으므로 전체 객체를 공개 로그로 출력하지 않는다.

torch/transformers는 CE가 활성화됐을 때만 import한다. 기본 의존성만 설치한 기존 서버와 `[reranking]`이 없는 설정은 모델 로딩이 없다. 모델 호출은 worker thread에서 수행하며 한 모델 인스턴스의 동시 접근은 lock으로 직렬화한다. 따라서 이벤트 루프는 차단하지 않지만, 여러 동시 요청의 추론 처리량이 증가하는 구조는 아니다. MPS unused cache는 요청별로 해제한다. 모델 장애 시 자동 재시도·정밀도 변경·dense fallback은 하지 않는다.

테스트는 후보 전체 점수화, Parent 중복 제거, 음수 logit·동점, 오류, 필터/alias, 본문·page·spans 보존, 기존 Agent 도구 연결, 모델 1회 로딩, batch/절단 입력 정책, 설정 검증과 결과 metadata를 검사한다. 실제 가중치 로딩·장치별 추론·DB 기반 전체 에이전트 실행·생성 채점은 이번 검증에 포함하지 않았다.

이번 로컬 검증 명령은 다음과 같으며 **412 passed, 1 skipped**였다. skip은 저장소 기본 위치에 로컬 V1 검색 라벨이 없는 테스트 1개다. 별도로 확인한 DB 의존 Agent/도구 테스트 50개는 `RFP_DATABASE_URL` 미설정으로 건너뛰었으며, 대신 위의 factory→실제 Agent 검색 도구 연결을 가짜 DB 세션으로 검사했다.

```bash
python -m pytest \
  tests/test_parent_reranker.py tests/test_bge_reranker.py \
  tests/test_config_file.py tests/test_retrieval_factory.py \
  tests/test_retrieval_contract.py tests/test_notebook_guards.py \
  tests/evaluation -q
```
