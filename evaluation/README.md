# 평가 (`evaluation/`)

RAG의 각 단계를 V0·V1 질문셋으로 평가하는 코드입니다. 평가 대상별로 폴더를 나눕니다.
질문셋과 라벨 같은 평가 데이터는 여기가 아니라 `data/evaluation/`에 있습니다.

| 폴더 | 평가 대상 | 하는 일 | 사용법 |
|---|---|---|---|
| [retrieval/](retrieval/) | 검색 | V1 문항으로 상위 K개 청크가 필수 근거를 찾았는지(Recall, Hit, MRR), 정답 문서가 상위에 있는지, 검색이 얼마나 걸리는지 잽니다 | [retrieval-evaluation.md](../docs/retrieval/retrieval-evaluation.md) |
| [generation/](generation/) | 생성 | RAG가 만든 답변을 채점 모델로 채점하고, 요약하고, 실행끼리 비교합니다 | [generation/README.md](generation/README.md) |
| [v0/](v0/) | V0 질문셋 | 기준 커밋의 코드를 임시 사본에서 돌려 V0 50문항의 검색·생성·채점 흐름을 확인합니다. `sources/`는 그때의 코드 사본이라 고치지 않습니다 | [v0/README.md](v0/README.md) |

## 실행

저장소 루트에서 실행합니다.

```bash
# 검색 평가 (--openai를 붙이면 실제 유료 임베딩)
python -m evaluation.retrieval.experiment

# 생성 평가: 예상 비용 → 채점 → 비교
python -m evaluation.generation estimate --run exp-001
python -m evaluation.generation score --run exp-001
python -m evaluation.generation compare
```

## 결과 위치

| 평가 | 결과 위치 |
|---|---|
| 검색 | `evaluation/results/run-{시각}/` (저장소 안, Git 제외) |
| 생성 | `{RFP_DATA_DIR}/evaluation/runs/{run_id}/` |

두 위치를 실험설정 단위의 `{RFP_DATA_DIR}/runs/{실험 이름}/retrieval/`, `generation/`으로 합치는 안을 [실험 이름 규칙](../docs/experiment-naming.md)과 함께 논의하고 있습니다.

## 지키는 것

- 평가 코드는 `src/`를 가져다 쓰지만, `src/`는 `evaluation/`을 가져다 쓰지 않습니다.
- 결과 원본은 Git에 올리지 않습니다. 생성 답변과 채점 결과(`answers.jsonl`, `judgments.jsonl`, `failures.md`)에는 RFP 내용이 들어 있습니다. 숫자만 든 요약(`comparison.csv`, `summary.json`)은 공유해도 됩니다.
