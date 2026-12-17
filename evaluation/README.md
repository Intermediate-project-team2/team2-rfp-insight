# 평가 자료

팀에서 GitHub 공개에 합의한 V1 평가 질문 50문항을 공유한다.

- [평가 데이터 JSON](../data/evaluation/v1/v1_questions_50.json): 자동 평가에 사용할 질문·모범 답안·근거
- [검토용 Markdown](../data/evaluation/v1/v1_questions_50.md): 사람이 읽고 검토하는 질문 목록

수정할 때는 JSON을 기준으로 두 파일을 함께 갱신한다.
문항 상태(`status`)는 팀이 확정하기 전까지 `초안`으로 둔다. 50문항 모두 작성자가 원본을 확인했고,
근거 인용문이 RFP 파싱 결과에 있는지도 대조했다(`original_verified: true`).

각 10문항씩 단순 사실·문서 1개 참고·여러 문서 참고·문서에 없는 질문·맥락 유지 질문으로 구성된다.
파일에서 언급하는 `data/processed/review/`의 원본 대조 자료는 이 PR에 포함하지 않는다.

`data/evaluation/v1/`은 평가 입력 자료의 위치이며, `evaluation/`은 평가 방법과 도구를 관리하는 위치다.
Git 추적 예외는 위 두 파일만 허용한다. 다른 데이터와 평가 실행 결과는 자동 공개하지 않는다.

## 필드 규칙

모든 문항은 같은 필드를 가진다. 값이 없으면 필드를 빼지 않고 `null`, `[]`, `""`로 채운다.

| 필드 | 값 |
|---|---|
| `answerable` | `"yes"`, `"no"`, `"partial"` 중 하나. `"partial"`은 아는 것만 답해야 하는 문항이다(`V1-N-10`) |
| `key_facts` | 답변에 꼭 들어갈 내용 |
| `min_key_facts` | 정답으로 인정할 `key_facts`의 최소 개수. `null`이면 전부 필요 |
| `required_key_facts` | `min_key_facts`를 채워도 반드시 포함해야 하는 `key_facts`. 없으면 `[]` |
| `scoring_note` | 위 필드로 표현할 수 없는 문항별 채점 예외. 없으면 `""` |
| `review_note` | 정답을 검토하며 확인한 내용. 채점에는 쓰지 않는다. 없으면 `""` |
| `original_verified` | 원문 대조를 마쳤으면 `true`, 아니면 `false` |
| `evidence` | 아래 7개 필드를 가진 근거 목록. 근거가 없으면 `[]` |
| `absence_check` | 문서에 없음을 확인한 기록. 해당하지 않으면 `null` |

`evidence`의 `doc_id`, `file_name`, `quote`는 필수다. `source_label`, `location`, `review_file`,
`file_name_status`는 값이 없으면 `null`로 둔다.

`absence_check.scope`는 찾아본 범위다. `"all"`이면 전체 문서를 찾아본 것이고 `doc_ids`는 `[]`이다.
`"documents"`이면 `doc_ids`에 적힌 문서만 찾아본 것이다.

## 기본 채점 규칙

정확성은 `answerable`이 `"yes"` 또는 `"partial"`인 문항을 0~2점으로 채점한다.

| 점수 | 기준 |
|---|---|
| 2점(정답) | `min_key_facts`개 이상(`null`이면 전부) 말했고 `required_key_facts`를 모두 포함함 |
| 1점 | 2점 기준에는 못 미치지만 `key_facts`를 하나 이상 말함 |
| 0점 | `key_facts`를 하나도 말하지 않았거나 `must_not`에 해당함 |

- `must_not`에 해당하면 다른 기준을 채워도 0점이다.
- 표현이나 단위가 달라도 뜻과 값이 같으면 맞은 것으로 본다.
- `answerable`이 `"no"`인 문항은 정보가 없다고 답했고 `must_not`에 해당하지 않으면 성공이다.
- `scoring_note`가 있으면 그 내용을 함께 적용한다.
