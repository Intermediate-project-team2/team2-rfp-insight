# 청킹 실행 기록

시작 2026-12-18 01:07:30, 끝 2026-12-18 01:09:10. Python 3.14.6, Pydantic 2.12.5, Windows. 오류 없이 끝남(오류가 나면 이 파일은 만들어지지 않는다).

| 단계 | 시간(초) | 경고 |
|---|---|---|
| 입력 점검 (check_input) | 2.4 | 0건 |
| 기준 청킹 (chunk_baseline) | 2.5 | 0건 |
| 구조 기반 청킹 (chunk_structure) | 3.3 | 0건 |
| 전수 검사 (check_chunks) | 10.2 | 0건 |
| 규칙 확인 (check_rules) | 6.7 | 0건 |
| 표본 대조 (sample_check) | 2.7 | 0건 |
| 쪽 경계 검토표 (review_table_boundaries) | 13.7 | 0건 |
| 짧은 청크 분류 (review_short_chunks) | 0.3 | 0건 |
| 문서 만들기 (write_docs) | 2.0 | 0건 |
| 품질 검사: 숫자·근거 보존 (check_quality) | 8.6 | 0건 |
| 토큰 길이 (check_tokens) | 5.9 | 0건 |
| 입력 탐색 (explore_input) | 42.1 | 0건 |
| 실행 기록·문서 수치 대조 (build_manifest) | 0.1 | 0건 |

## 청크 파일과 방식의 대응 (실행 중 출력과 파일에서 직접 확인)

- 기준 청킹 (chunk_baseline): `baseline_1000_200.jsonl: 청크 13,260개 | 길이 평균 841, 중앙값 922, 최소 193, 최대 1000`
- 구조 기반 청킹 (chunk_structure): `structure_chunks.jsonl: 청크 14,568개 | 길이 평균 697, 중앙값 705, 최소 86, 최대 1784 | 유형 {'section': 3467, 'mixed': 2346, 'table': 3326, 'requirement': 5429}`
- 기준(1000/200) = `baseline_1000_200.jsonl`, 줄 수 13,260, method 값 {'baseline_1000_200_v2': 13260}
- 구조 기반 = `structure_chunks.jsonl`, 줄 수 14,568, method 값 {'structure_v2': 14568}
