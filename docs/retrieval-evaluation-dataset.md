# V1 검색 평가 데이터셋 설계안

[Generation V1 질문 50개](../data/evaluation/v1/v1_questions_50.json)는 그대로 유지한다. 검색 평가용 정보는 **별도 JSON 파일에 문항별로 `qid`와 `retrieval` 객체를 저장**하고 평가 실행 시 원본과 결합한다. 이 문서는 팀 협의용 설계안이며 라벨 파일은 아직 생성하지 않았다.

[Generation 필드 규칙](../data/evaluation/v1/README.md) · [평가지표 선정안](retrieval-evaluation.md) · [구현 로드맵](retrieval-evaluation-roadmap.md)

## 1. 데이터 구성

| 경로 | 역할 |
|---|---|
| `data/evaluation/v1/v1_questions_50.json` | 기존 17개 필드 유지. 질문, 대화 이력, 정답, 원문 인용과 검토 기록을 제공한다. |
| `data/evaluation/v1/v1_retrieval_labels.json` (예정) | 원본과 동일한 50개 `qid`에 검색 조건과 채점 기준을 붙인다. 초기 평가에서 제외한 문항도 구분할 수 있게 남긴다. |

파일 순서와 무관하게 같은 `qid`끼리 일대일로 연결한다. 검색기에는 질문과 사용자가 제공한 맥락·필터만 전달한다. 정답 문서, 인용문, 모범 답안은 검색 후 채점에만 사용한다.

### 라벨 예시

`V1-M-01`은 두 대학 사업의 기간과 예산을 비교한다. 네 사실을 따로 채점하면 어느 사업의 어떤 항목을 놓쳤는지 알 수 있다. 아래는 전체 배열에서 한 문항만 표시한 예시다.

```json
[
  {
    "qid": "V1-M-01",
    "retrieval": {
      "evaluation_mode": "multi_document",
      "relevant_doc_ids": ["R061", "R059"],
      "evidence_groups": [
        {"group_id": "G1", "description": "조선대 사업 기간", "evidence_indices": [0], "match_type": "all"},
        {"group_id": "G2", "description": "조선대 사업 예산", "evidence_indices": [1], "match_type": "all"},
        {"group_id": "G3", "description": "전북대 사업 기간", "evidence_indices": [2], "match_type": "all"},
        {"group_id": "G4", "description": "전북대 사업 예산", "evidence_indices": [3], "match_type": "all"}
      ],
      "filters": {},
      "filter_source": null,
      "standalone_question": null,
      "retrieval_tags": ["numeric", "multi_evidence"]
    }
  }
]
```

| 필드 | 작성 기준 |
|---|---|
| `evaluation_mode` | 일반 검색, 복수 문서, 정보 부재, 대화형 검색, 검색 불필요를 구분한다. |
| `relevant_doc_ids` | 정답 문서 목록. 원본 근거에서 추출한 뒤 문항별로 검토한다. |
| `evidence_groups` | 독립적으로 채점할 필수 사실 목록. `evidence_indices`는 해당 문항의 원본 `evidence` 배열에서 0부터 세는 위치다. `all`은 모든 조각, `any`는 대체 출처 중 하나가 필요하다. |
| `filters`, `filter_source` | 검색 조건과 출처. 정답으로 만든 필터는 별도 진단에만 쓴다. |
| `standalone_question` | 대화 이력만으로 복원한 독립 질문. 원래 질문과 구분해 평가한다. |
| `retrieval_tags` | 숫자, 표, 복수 근거 등 검색 특성을 여러 개 기록한다. |

## 2. 평가 범위

기존 5개 유형을 유지한다. 50문항 모두 현재 `draft`이며 첫 실험은 **F·S·M 30문항**으로 진행한다. 추가 시나리오는 따로 보고한다.

| 유형 | 문항 / 인용문 수 | 처리 방안 |
|---|---:|---|
| F 단순 사실 | 10 / 11 | 정확한 값과 조건 검색 |
| S 단일 문서 | 10 / 47 | 한 문서 안의 필수 근거 확보 |
| M 복수 문서 | 10 / 41 | 문서별 필수 사실을 분리해 비교 |
| N 문서에 없는 질문 | 10 / 3 | 01~08은 정보 부재로 분리. 09는 전제 정정, 10은 답변 가능한 부분만 검토 후 추가 |
| C 맥락 유지 | 10 / 24 | 대화 이력 활용과 독립 질문 변환을 구분하고 추가 검색 필요 여부를 판정 |

## 3. 채점 원칙

- **Evidence Recall@5, Hit Rate@5, MRR@5**는 필수 사실 단위로 계산한다. 한 인용에 여러 사실이 있거나 여러 인용이 같은 사실을 뒷받침할 수 있다. 중복된 사실은 한 번만 센다.
- **Document Hit Rate@1, @5**는 최초 등장 순서로 중복을 제거한 문서 순위에서 계산한다.
- **Retrieval Latency**는 필터 준비부터 출처가 포함된 컨텍스트 완성까지 측정한다. 시간과 순위는 실행 로그에 저장한다.
- 원문 인용 126개 중 119개는 페이지가 없다. 문서 ID와 정규화한 인용문을 대조하고, 페이지가 확인되면 위치도 검증한다. 섹션명은 보조 정보다. 확인이 어려운 사례는 수동 검토한다.
- 정보 부재나 검색 불필요 문항은 일반 검색 품질 평균에서 제외하고 사유와 건수를 기록한다. 정답이 있는데 검색 결과가 비면 0점이다.

## 4. 통합 전 확인 사항

- [ ] 두 파일의 `qid` 집합과 고유성, 근거 참조 범위, 문서 ID를 검증한다. 원본 버전과 해시를 기록해 인용 순서 변경을 탐지한다.
- [ ] Generation과 Retrieval 담당자가 필수 사실, 대체 출처, 일부 답변 가능 문항을 함께 검토한다.
- [ ] Parsing·Chunking 담당자와 페이지 기준, 표와 원문 위치 추적 방법을 확인한다.
- [ ] 현재 Git 추적 예외는 원본 JSON과 README에만 적용된다. 새 라벨 파일을 공유하기 전에 공개 범위와 해당 파일의 추적 예외, README 갱신을 협의한다. 실행 결과는 공개 대상에서 제외한다.

기존 [평가기](../evaluation/rfp_metrics.py)는 단일 근거 형식만 읽는다. 두 파일을 결합하는 로더와 근거 그룹 매칭을 구현한 뒤 [평가지표 함수](../evaluation/metrics/)에 연결한다.
