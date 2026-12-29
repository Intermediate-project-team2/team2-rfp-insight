# 생성 베이스라인

## 1. 목적

Naive RAG 기반으로 검색된 청크를 LLM에 전달하여 답변을 생성하고, 생성 평가에 필요한 결과 및 실험 정보를 저장한다.

## 2. 사전 준비

- 프로젝트 의존성 설치
- `.env`에 `OPENAI_API_KEY` 설정
- LangSmith 및 LangChain 외부 추적 기능 비활성화
- `RFP_CHROMA_HOST`, `RFP_CHROMA_PORT` 설정
- 설정 TOML의 `[chunking] path`에 적은 청크 파일 준비(기본 설정은 `data/processed/chunks/structure-v2/structure_chunks.jsonl`)
- 동일한 청크 파일과 임베딩 모델로 구축된 Chroma 색인 준비

색인 구축 및 관리 방법은 [청크 임베딩과 Chroma 저장](retrieval/embedding-indexing.md)을 참고한다.

V0 질문셋은 전체 문서의 색인에서 문서 10건만 골라 검색한다(`evaluation/corpus.py`). 생성 베이스라인은 기존 색인만 사용하며, 새로운 문서 임베딩을 생성하지 않는다. 단, 질문 임베딩 및 OpenAI 답변 생성 비용은 발생한다.

## 3. 실행 방법

### 스모크 (모델 호출 없음)

```bash
RFP_CONFIG_FILE=configs/01-baseline.toml python -m evaluation.generation.baseline \
  --demo --limit 5 --changed "스모크" \
  --questions data/evaluation/v0/v0_questions_50.json
```

demo 색인으로 검색하고 정해진 답변을 쓴다. 비용이 없고 답변에는 의미가 없다. demo 색인이 없으면 `python -m src.pipelines.rag.build_index`를 먼저 실행한다.

### 소규모 검증 (5문항)

```bash
RFP_CONFIG_FILE=configs/01-baseline.toml python -m evaluation.generation.baseline \
  --changed "V0 생성 베이스라인 검증" \
  --questions data/evaluation/v0/v0_questions_50.json \
  --limit 5
```

### 전체 평가

```bash
RFP_CONFIG_FILE=configs/01-baseline.toml python -m evaluation.generation.baseline \
  --changed "V0 생성 베이스라인 전체 평가" \
  --questions data/evaluation/v0/v0_questions_50.json
```

### 실행 옵션

| 옵션 | 설명 | 필수 여부 |
|---|---|---|
| `--changed` | 실험 변경사항 | 필수 |
| `--questions` | 평가 질문 파일 경로 | 필수 |
| `--limit` | 평가 문항 수 제한. 흐름 확인용 | 선택 |
| `--demo` | 스모크. 임베딩과 생성 모델을 부르지 않음 | 선택 |

`--limit`을 지정하면 질문 유형별로 순환 선택한다. 생략하면 전체 문항을 평가한다.

실험 이름은 `RFP_CONFIG_FILE`로 고른 실험설정 파일 이름이며, [실험 이름 규칙](experiment-naming.md)을 따른다. 같은 실험의 생성 결과가 이미 있거나, 결과가 나온 뒤 설정 파일을 고쳤으면 실행하지 않는다. 답변을 만들다 중단된 실행을 다시 하려면 해당 `generation/` 폴더를 먼저 지운다.

## 4. 실험 결과

저장 경로

- 전체 평가: `{RFP_DATA_DIR}/runs/{실험 이름}/generation/`. 검색 평가 결과와 같은 실험 폴더에 모인다.
- `--limit`, `--demo` 실행: `{RFP_DATA_DIR}/runs/_demo/{실험 이름}-{시각}/`. 실험 결과로 치지 않으므로 채점과 비교 대상이 아니다.

| 파일 | 내용 |
|---|---|
| `answers.jsonl` | 문항별 답변, 검색 근거(문서 ID, 청크 ID, 기관명, 사업명, 페이지, 본문), 모델명, 응답시간, 토큰 수, 오류. 답변 생성 기법을 켰으면 기법이 남긴 기록(`technique`) |
| `run_info.json` | 데이터 해시, 평가 조건, 켠 답변 생성 기법(`techniques`), parent-child 검색 설정(`retrieval.parent_child`, 쓰지 않으면 `null`), 임베딩 및 색인 정보, 프롬프트 및 코드 버전 |
| `setting.toml` | 실험설정 파일 사본. 전체 평가에서는 한 단계 위인 `runs/{실험 이름}/`에 둔다 |
| `prompt.txt` | 실제로 쓴 지시문. 기법을 모두 끄면 시스템 프롬프트만, 켜면 기법이 따로 보내는 지시문도 이어 붙인다 |

답변 생성 기법은 설정 파일의 `[generation]`에서 켠다. 방법은 [답변 생성 기법](../evaluation/generation/techniques/README.md)을 참고한다.

생성 모델에 전달한 검색 근거는 출처 정보와 함께 저장하며, 채점 시 동일한 근거를 활용한다.

생성 결과의 채점 및 비교 방법은 [생성 평가 안내](../evaluation/generation/README.md)를 참고한다.

## 5. 로컬 LLM 사용

[로컬 LLM 서버 안내](local-models.md)에 따라 별도의 설정 파일과 접속 주소를 지정한다.

현재 생성 베이스라인은 생성 모델 변경과 관계없이 OpenAI 임베딩 모델을 사용한다.

| 구분 | OpenAI Track | 생성 모델만 변경 | 향후 Local Track |
|---|---|---|---|
| 임베딩 모델 | text-embedding-3-small | text-embedding-3-small | PIXIE-Rune-v1.5 |
| 생성 모델 | gpt-6-luna | Qwen3.5-9B | Qwen3.5-9B |

로컬 임베딩 모델은 관련 모듈 구축 및 연동 이후 적용한다.

Docker 컨테이너의 localhost는 호스트를 가리키지 않으므로 실행 환경에 맞는 접속 주소를 사용한다. 상세 접속 방법은 로컬 LLM 서버 안내 문서를 참고한다.

## 6. 예외 처리

- 일반 오류: 해당 문항의 오류 유형을 기록하고 다음 문항을 평가한다.
- API 인증, 권한 및 호출 한도 오류: 평가를 중단한다.
- 기존 색인이 없거나 데이터 및 모델 설정이 일치하지 않는 경우: 실행을 중단한다.
- LangSmith 또는 LangChain 외부 추적 기능이 활성화된 경우: 데이터 로딩 및 모델 초기화 전에 실행을 중단한다.

## 7. 검증 방법

### CLI 및 의존성 검증

```bash
python -m evaluation.generation.baseline --help
python -m pip check
```

### 자동화 테스트

```bash
python -m pytest tests/evaluation/test_generation_baseline.py -q
```

주요 검증 항목:

- 실험 경로 및 질문 선택
- 답변 생성 및 오류 처리
- 실험 재현 정보 저장
- 전체 실행 흐름
- 검색 근거 출처 정보 및 프롬프트 일치
- 외부 추적 활성화 시 실행 차단

전체 프로젝트의 회귀 테스트는 다음 명령으로 수행한다.

```bash
python -m pytest -q
```

### 실제 실행 검증

사전 준비 완료 후 3절의 소규모 검증 명령으로 실제 검색 및 답변 생성을 확인한다.

실험별 검증 결과는 PR 및 실험 기록에서 관리한다.
