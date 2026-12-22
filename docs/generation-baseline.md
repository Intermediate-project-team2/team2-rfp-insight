# 생성 베이스라인

## 1. 목적

Naive RAG 기반으로 검색된 청크를 LLM에 전달하여 답변을 생성하고, 생성 평가에 필요한 결과 및 실험 정보를 저장한다.

## 2. 사전 준비

- 프로젝트 의존성 설치
- `.env`에 `OPENAI_API_KEY` 설정
- `RFP_CHROMA_HOST`, `RFP_CHROMA_PORT` 설정
- `data/processed/structure_chunks.jsonl` 준비
- 동일한 청크 파일과 임베딩 모델로 구축된 Chroma 색인 준비

색인 구축 및 관리 방법은 [청크 임베딩과 Chroma 저장](retrieval/embedding-indexing.md)을 참고한다.

생성 베이스라인은 기존 색인만 사용하며, 새로운 문서 임베딩을 생성하지 않는다. 단, 질문 임베딩 및 OpenAI 답변 생성 비용은 발생한다.

## 3. 실행 방법

### 소규모 검증 (5문항)

```bash
python -m evaluation.generation_baseline \
  --run baseline-v0-smoke-001 \
  --changed "V0 생성 베이스라인 검증" \
  --questions data/evaluation/v0/v0_questions_50.json \
  --limit 5
```

### 전체 평가

```bash
python -m evaluation.generation_baseline \
  --run baseline-v0-001 \
  --changed "V0 생성 베이스라인 전체 평가" \
  --questions data/evaluation/v0/v0_questions_50.json
```

### 실행 옵션

| 옵션 | 설명 | 필수 여부 |
|---|---|---|
| `--run` | 실험 식별자 | 필수 |
| `--changed` | 실험 변경사항 | 필수 |
| `--questions` | 평가 질문 파일 경로 | 필수 |
| `--limit` | 평가 문항 수 제한 | 선택 |

`--limit`을 지정하면 질문 유형별로 순환 선택한다. 생략하면 전체 문항을 평가한다.

실험 식별자는 영문, 숫자, 하이픈, 밑줄만 허용하며 기존 실험명은 재사용할 수 없다.

## 4. 실험 결과

저장 경로: `data/evaluation/runs/<run_id>/`

| 파일 | 내용 |
|---|---|
| `answers.jsonl` | 문항별 답변, 검색 근거, 모델명, 응답시간, 토큰 수, 오류 |
| `run_info.json` | 데이터 해시, 평가 조건, 임베딩 및 색인 정보, 프롬프트 및 코드 버전 |
| `experiment.toml` | 실험 설정 복사본 |
| `prompt.txt` | 시스템 프롬프트 원문 |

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

## 7. 테스트 및 검증 현황

| 검증 항목 | 결과 |
|---|---|
| CLI 및 Import 검증 | 정상 |
| 설정 및 LLM 테스트 | 41 passed |
| 생성 베이스라인 자동화 테스트 | 15 passed |
| 전체 프로젝트 자동화 테스트 | 670 passed, 181 skipped |
| 패키지 의존성 검증 | 정상 |
| 로컬 LLM 서버 연결 | 정상 (모델 목록 조회) |
| 로컬 LLM 실제 답변 생성 | 보류 (VM 실행 환경 미구성) |
| 검색·생성·채점 통합 테스트 | 보류 (Chroma 색인 및 실행 환경 미확보) |

실제 통합 테스트는 검색 실행 환경 확보 후 진행하며, 로컬 LLM 호출 검증은 Local Track 실험 시 수행한다.