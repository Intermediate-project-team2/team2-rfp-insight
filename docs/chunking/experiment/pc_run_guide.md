# Parent-Child 실험 실행 가이드

**03에서 Parent 선정 완료 → 04에서 `test` → `dry_run` → `full` → 결과 공유 → `collect`**

A/B 담당자는 같은 PC 커밋에서 [04-chunk-pc-run-all.ipynb](../../../notebooks/04-chunk-pc-run-all.ipynb)를 연다. 03에서 사용한 E0와 선정된 Parent의 청크·설정·실행 기록을 유지하고, `data/runs/chunking_comparison/v1-trim-ocr-v0/`에 담당 그룹의 `manual_selection_A.json` 또는 `manual_selection_B.json`이 있는지 확인한다.

첫 설정 셀의 `EXPERIMENT_IDS`를 A 담당자는 `GROUP_A_PC`, B 담당자는 `GROUP_B_PC`로 지정한다. **모드를 바꿀 때마다 커널을 재시작하고 Run All을 실행한다.**

| 순서 | RUN_MODE | WRITE_CONFIGS | 실행 후 확인 |
|---|---|---|---|
| 1 | `"test"` | `True` | 테스트 통과 메시지와 `configs/`의 26~43번 TOML 18개 확인. 기존 파일과 동일하면 재사용 |
| 2 | `"dry_run"` | `False` | 담당 그룹 9개 조건의 청크 수와 색인 토큰 확인. `data/processed/chunks/`에 `structure_chunks.jsonl`과 `child_to_parent.json`, `data/runs/`에 조건별 `manifest.json`과 `quality.json` 생성 |
| 3 | `"full"` | `False` | 승인창에 대문자 `FULL` 입력 시 유료 API 호출 가능. 9개 조건 모두 채점 30/30, `manifest.json`의 `status`가 `completed`인지 확인 |
| 4 | `"collect"` | `False` | 취합 담당자가 아래 자료를 모은 뒤 실행. 비교표 34행과 A/B 추천 결과 확인 |

## 결과 공유 및 최종 선정

1. 취합 담당자에게 `data/runs/`의 조건별 폴더 전체를 같은 상대 경로로 전달한다. Direct 08~23번과 PC 26~43번(A 26~34, B 35~43), 두 그룹의 `manual_selection_*.json`이 필요하다.
2. `collect` 후 `data/runs/chunking_comparison/v1-trim-ocr-v0/pc_grid/`에서 `summary.csv`와 `recommendations.json`을 확인한다. `incomplete`면 표시된 조건의 완료 여부와 폴더 누락을 확인한다.
3. 최종 확정할 때만 `PC_SELECTION`의 A/B에 선택한 PC 실험 ID를 입력하고 `collect`를 다시 실행한다. `manual_pc_A.json`, `manual_pc_B.json` 생성을 확인한다.
