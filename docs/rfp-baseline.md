# 입찰메이트 · LangChain RFP 검색

## 프로젝트 개요

파싱된 RFP 문서를 기반으로 LangChain을 활용하여
청킹, 임베딩, 벡터 저장 및 검색 기능을 구현한 베이스라인입니다.

## 실행 환경

- Python 3.12
- LangChain
- OpenAI Embeddings
- InMemoryVectorStore

## 1. 설치와 첫 검색

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-rfp.txt
python -m src.pipelines.rfp_baseline "제안서는 어떻게 제출하나요?" --agency "가온 시청" -k 1
```

Windows PowerShell에서는 활성화 명령을 `.venv\Scripts\Activate.ps1`로 바꾼다.
가온시청의 민원 챗봇 구축 2페이지에서 나라장터 전자 제출 문구가 나온다.
기본 모드는 src/embeddings/rfp_demo.py에서 한 글자와 두 글자 조합을 벡터화한다. 연결 확인용이며 의미 검색 성능을 평가하는 데 쓰지 않는다.

수업 흐름대로 따라가려면 Jupyter 또는 VS Code에서 notebooks/rfp_baseline.ipynb를 열고 위 가상환경을 커널로 선택한다. 필요하면 같은 환경에 `python -m pip install ipykernel`을 실행한다.
실행 순서는 src/pipelines/rfp_baseline.py에서 확인한다. 기본값은 src/pipelines/rfp_settings.py에서 수정한다.

## 실행 옵션 한눈에 보기

프로젝트 루트에서 `python -m src.pipelines.rfp_baseline` 뒤에 필요한 옵션을 붙인다.

| 인자 | 기본값 | 동작 |
|---|---|---|
| `"질문 내용"` | 생략 | 질문이 있으면 한 번 검색한다. 없으면 빈 줄을 입력할 때까지 질문을 받는다. |
| `--data 파일` | `data/processed/rfp_sample.jsonl` | 검색할 문서의 JSONL 경로 |
| `--openai` | 꺼짐 | 로컬 문자 검색에서 OpenAI 임베딩으로 전환한다. API 비용이 발생한다. |
| `--agency "기관명"` | 제한 없음 | 발주기관 필터 |
| `--title "사업명"` | 제한 없음 | 사업명 필터. 기관명과 함께 쓰면 두 조건을 모두 적용한다. |
| `--size 정수` | 500 | 청크 최대 문자 수 |
| `--overlap 정수` | 50 | 목표 중첩 문자 수. 0 이상이고 size보다 작아야 한다. |
| `-k 정수` | 4 | 검색할 최대 청크 수. 1 이상이며 평가에도 적용한다. |
| `--eval 파일` | 꺼짐 | 질문과 정답이 담긴 JSONL로 기본 검색과 필터 검색을 평가하고 종료한다. |
| `--preview` | 꺼짐 | 임베딩 전에 처음 세 청크를 출력하고 종료한다. |
| `-h`, `--help` | 꺼짐 | 사용 가능한 인자 목록을 출력한다. |

실행 순서는 미리보기 → 평가 → 일반 검색이다. 앞 단계가 선택되면 이후 단계는 실행하지 않는다. 평가에서는 명령줄의 질문과 필터 대신 평가 파일의 질문과 필터를 사용한다.

```bash
# 옵션 목록 확인
python -m src.pipelines.rfp_baseline --help
# 수업 설정으로 청킹만 확인
python -m src.pipelines.rfp_baseline --preview --size 200 --overlap 20
# 기관과 사업명을 함께 지정해 한 번 검색
python -m src.pipelines.rfp_baseline "제출 방법은?" --agency "가온 시청" --title "민원챗봇" -k 2
# 샘플 문서에서 질문별 상위 2개 청크로 평가
python -m src.pipelines.rfp_baseline --eval evaluation/rfp_cases.jsonl -k 2
```

## 2. OpenAI 의미 검색

루트의 .env에 OPENAI_API_KEY=발급받은키 를 추가하고 .gitignore에 .env가 포함됐는지 확인한다.
--openai를 사용하면 문서 청크와 질문을 OpenAI로 전송하며 API 비용이 발생한다. 외부 전송이 허용되는 자료만 사용한다.
키, 실제 데이터, 실행 결과가 남은 노트북을 공개 저장소에 올리지 않는다.

```bash
python -m src.pipelines.rfp_baseline --openai --title "민원챗봇" -k 2
```

질문을 입력하고 Enter를 누른다. 빈 줄을 입력하면 종료된다. InMemoryVectorStore는 실행 중에만 유지되므로 여러 질문은 한 세션에서 처리한다. 재실행 시 문서를 다시 임베딩한다. 답변 생성은 팀의 LLM 단계에서 연결한다.

## 3. 실제 파싱 결과 연결

data/processed/parsed.jsonl에 UTF-8 한 줄당 문서 하나를 저장한다. data/processed/rfp_sample.jsonl과 동일한 형식이다.

```json
{"doc_id":"A","agency":"가온시청","title":"민원 챗봇 구축","pages":[{"page":1,"text":"사업 예산은 1억 원이다."}]}
```

문서 ID는 고유 문자열, 페이지 번호는 문서 안에서 고유한 양의 정수다. 빈 본문은 건너뛴다. 필드명이 달라지면 load_documents만 맞춘다.
페이지별로 나눠 출처를 보존한다. 페이지에 걸친 표는 분리되므로 파싱 단계에서 표 헤더를 각 페이지에 남기면 좋다.

```bash
python -m src.pipelines.rfp_baseline --data data/processed/parsed.jsonl --preview --size 500 --overlap 50
python -m src.pipelines.rfp_baseline --data data/processed/parsed.jsonl --openai -k 4
```

--preview는 임베딩 없이 처음 세 청크를 보여준다. 500자와 목표 중첩 50자는 초기 실험값이다. 문단 경계에 따라 중첩은 줄어든다.
--agency와 --title은 질문과 별도로 입력한다. 공백·기호를 제거한 뒤 부분 일치 또는 문자열 유사도 0.75 이상을 허용한다. 둘 다 주면 두 조건을 모두 적용한다. 짧은 약칭과 비슷한 기관명은 오매칭될 수 있다.

## 4. LLM 담당자에게 전달하기

```python
from dotenv import load_dotenv
from src.utils.rfp_documents import load_documents
from src.chunking.recursive import split_documents
from src.embeddings.rfp_demo import DemoEmbeddings
from src.vectorstore.memory import build_store
from src.retrieval.rfp_search import get_retriever, format_context

load_dotenv()
docs = load_documents("data/processed/rfp_sample.jsonl")
chunks = split_documents(docs)
store = build_store(chunks)  # OpenAI 호출, 앱 시작 시 한 번
retriever = get_retriever(store, k=4, agency="가온시청")
results = retriever.invoke("제안서 제출 방법은?")
context = format_context(results)
```

context에 문서 ID, 기관, 사업명, 페이지와 근거 본문이 들어간다. 결과가 비면 필터를 확인한다. 관련성이 낮은 결과도 반환될 수 있으므로 근거가 부족하면 생성 단계에서 답변을 보류한다.

## 5. 검증과 비교 실험

```bash
python -m unittest discover -s tests -p test_rfp_baseline.py -v
python -m src.pipelines.rfp_baseline --eval evaluation/rfp_cases.jsonl -k 2
python -m src.pipelines.rfp_baseline --openai --eval evaluation/rfp_cases.jsonl -k 2
```

평가 모드는 evaluation/rfp_cases.jsonl 각 행의 filters를 켜고 끄며 같은 색인에서 두 번 검색한다. 터미널의 기관·사업명 옵션은 평가에 적용하지 않는다.
정답 문서 ID와 페이지가 일치하고 evidence 원문이 청크 안에 포함되면 적중이다. 순위 0은 미검색이다.
Hit@k는 상위 k개 중 적중한 질문 비율, MRR@k는 첫 적중 순위 역수의 평균이다. 미검색은 0점이다.
가상 문서 2건과 질문 4개는 동작 확인용이다. 실제 문서에서 예산·자격·기간·제출별 질문과 근거를 검수하고 같은 질문으로 200/20과 500/50을 비교한다. 필터가 추가 정보를 제공한다는 점을 보고서에 명시한다.
