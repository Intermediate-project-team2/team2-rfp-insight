## 1. 실험 설정 변수

| 변수 | 설정값 | 역할 | 변경 여부 |
|---|---|---|---|
| DATASET | "V0" | 평가 데이터셋 | 고정 |
| INPUT_ROOT | None | 실험 데이터 경로 | 기본값 권장 |
| TARGETS | None 또는 ID 리스트 | 평가할 청킹 조건 | 변경 가능 |
| RUN | True / False | 실제 생성 및 채점 실행 | 변경 가능 |
| LIMIT | None 또는 양의 정수 | 조건별 평가 문항 수 | 변경 가능 |

실질적으로 실험자가 조작하는 변수는 TARGETS, RUN, LIMIT 세 가지입니다.


## 2. 실험 방법

| 실험 목적 | TARGETS | RUN | LIMIT |
|---|---|---|---|
| 전체 선정 조건 사전 검증 | None | False | None |
| 특정 조건 사전 검증 | ["A-R10"] | False | None |
| 전체 선정 조건 예비 평가 | None | True | 3 |
| 특정 조건 예비 평가 | ["A-R10"] | True | 3 |
| 특정 조건 전체 평가 | ["A-R10"] | True | None |
| 최종 선정 조건 전체 평가 | None | True | None |
| 기존 평가 결과 확인 | None | False | None |


