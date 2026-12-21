# V0 평가 검증

저장소 루트에서 V0 50문항의 검색·답변 생성·채점 흐름을 검증합니다.

```powershell
python evaluation/v0/v0_eval.py --repo . --v0-dir data/evaluation/v0 --chunks '<구조 청크 JSONL 경로>' --output '<저장소 밖의 새 결과 JSON 경로>'
```

팀 프로젝트의 Python 환경과 Git이 필요합니다. 답변 생성 `44222a5`, 생성 채점 `6980b6b`, 검색 평가 `572fdf9` 커밋이 로컬 저장소에 있어야 합니다. 평가 브랜치가 없는 체크아웃에서는 먼저 아래 명령으로 해당 이력을 가져옵니다.

```powershell
git fetch origin feat-generation-baseline feat/generation-evaluation feat/retrieval-evaluation
```

완성된 Python 소스는 `sources`에 있습니다. 실행은 기준 커밋의 임시 사본에서 이루어집니다. V1 질문은 ID 충돌 확인에 사용합니다. 검색 지표는 로컬 검색 결과이며 생성·채점은 모의 검증입니다.
