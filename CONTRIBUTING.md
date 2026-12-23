# RFP Insight 협업 가이드

## 1. 프로젝트 운영 기준

- Organization: `Intermediate-project-team2`
- AI Repository: `team2-rfp-insight` (Public)
- 팀원 6명

## 2. Branch 전략

| Branch | 구분 | 목적 |
|---|---|---|
| `main` | 프로젝트 종료 후 default | 검증된 코드 및 마일스톤 결과물 관리 |
| `develop` | 프로젝트 중 default | 기능 통합 및 테스트(Default Branch) |
| 작업 branch | | 최신 develop에서 분기하여 작업별 개발 |

**참고사항**

- 프로젝트 개발 기간에는 `develop`을 Default Branch로 설정한다.
- `main`, `develop`에 직접 Push하지 않는다. Force push 및 삭제를 금지한다.
- 병합된 작업 branch는 삭제한다. main과 develop은 삭제하지 않는다.
- 일반 작업 PR의 base는 `develop`으로 지정한다.
- 마일스톤별로 테스트로 검증된 코드를 main에 병합하고 VM에서 운영 테스트를 진행한다. 
- 프로젝트 종료 후 default branch를 main으로 변경한다.

```mermaid
flowchart LR
    A[Task Branch] -->|Merge commit| B[develop]
    B -->|Squash merge| C[main]
```
- 작업 Branch → develop: PR 및 Merge commit(Create a merge commit)
- develop → main: 통합 테스트 후 PR 및 Squash merge(Squash and merge)

## 3. Commit Convention

기본 형식: `type: 작업 내용` (영어 Type + 한국어 내용)

선택 형식: `type(scope): 작업 내용 (#Issue번호)`

| Type | 목적 | 예시 |
|---|---|---|
| feat | 신규 기능 | `feat: PDF 파싱 기능 추가` |
| fix | 오류 수정 | `fix: 검색 결과 중복 수정` |
| docs | 문서 변경 | `docs: 협업 가이드 작성` |
| refactor | 동작 변경 없는 구조 개선 | `refactor: LLM 모듈 분리` |
| test | 테스트 추가 및 수정 | `test: 검색 기능 테스트 추가` |
| exp | 실험 결과 추가 | `exp: 02-top-k-9 실험 결과 추가` |
| chore | 환경 및 관리 작업 | `chore: requirements.txt 설정` |
| style | 동작 변경 없는 코드 형식 수정 | `style: 들여쓰기 정리` |
| perf | 성능 개선 | `perf: 임베딩 처리 속도 개선` |

## 4. Branch Naming Convention

- 기본: `type/task-name`
- Issue 번호 선택 사용: `type/12-task-name`
- Commit Type 9개를 동일하게 사용한다. 신규 기능은 `feat/`로 시작한다.
- 실험 결과는 항상 `exp/{실험 이름}`으로 한다. 예: `exp/02-top-k-9`
- kebab-case로 작명한다. 
    - 예: `feat/pdf-parser`, `feat/agent-tools`, `fix/retrieval-error`, `docs/collaboration-guide`
    - 영어 소문자, 하이픈으로 단어 구분, 공백 금지
- 브랜치는 팀원별이 아닌 **작업별로 생성**한다.

## 5. Pull Request Convention

- 제목은 Commit Convention과 동일하게 작성한다.
- 일반 작업 PR은 `base: develop`, `compare: 작업 Branch`로 설정되었는지 확인한다.
- PR 양식의 모든 항목을 작성한다.
- 실험 결과를 올리는 PR은 실험용 양식([experiment.md](.github/PULL_REQUEST_TEMPLATE/experiment.md))을 쓴다. PR 작성 화면의 주소 끝에 `?expand=1&template=experiment.md`를 붙이면 양식이 채워진다(주소에 이미 `?`가 있으면 `&template=experiment.md`만 붙인다).
- 테스트하지 않았다면 미실행 사실과 이유를 명시한다. 해당 없는 항목은 해당 없음으로 표시한다.
- **PR 작성자가 관련 팀원에게 직접 리뷰를 요청**하거나 팀 채팅을 통해 PR을 알린다.
- `develop` 및 `main` 대상 PR은 PR 작성자 외 **팀원 최소 1명의 승인**이 필요하다. 보호 Ruleset의 필수 승인 인원은 1명으로 운영한다.
- 승인 후 검토 대상 변경 내용이 달라지면 기존 승인이 무효화되어 재승인이 필요하다.
- 미해결 리뷰 대화를 해결한 후 병합한다.
- 미귀속 Copilot PR에는 추가 승인 1명이 필요하다.
- 조건 충족 후 모든 팀원이 Merge할 수 있다(PR 작성자도 가능).
- 관리자에게도 동일한 보호 규칙을 적용한다(우회 권한 없음).

## 6. 실제 작업 순서 (터미널 예시)

### 6-1. 처음 참여하는 경우

```bash
git clone https://github.com/Intermediate-project-team2/team2-rfp-insight.git
cd team2-rfp-insight
git status
```

개발 기간에는 Default Branch인 develop을 기준으로 Clone된다.

Default Branch 변경 이전에 Clone한 팀원은 다음 명령어로 원격 기본 Branch 정보를 갱신한다.

```bash
git remote set-head origin -a
```

### 6-2. 매 작업 시작 시

기존 작업이 커밋 또는 안전하게 보관된 상태에서 진행한다.

```bash
git switch develop
git pull --ff-only origin develop
git switch -c feat/pdf-parser
```

### 6-3. 코드 수정 및 테스트 후

```bash
git status
git --no-pager diff
git add <변경한-파일-경로>
git --no-pager diff --cached
git commit -m "feat: PDF 파싱 기능 추가"
git push -u origin feat/pdf-parser
```

위 파일 경로와 Branch 이름은 실제 작업에 맞게 변경한다.

### 6-4. Pull Request 생성 및 병합

- GitHub에서 base: develop, compare: 작업 Branch인지 확인한다.
- PR 양식에 따라 내용을 작성하고 리뷰를 요청한다.
- 승인 및 기타 병합 조건 충족 후 Create a merge commit으로 병합한다.
- GitHub에서 병합된 작업 Branch를 삭제한다.

### 6-5. 로컬 작업 Branch 정리

```bash
git switch develop
git pull --ff-only origin develop
git fetch --prune
git branch -d feat/pdf-parser
```

일반 삭제(-d)가 거부되면 GitHub에서 해당 PR이 정상적으로 병합되었는지 확인하고,
로컬 Branch에 미반영 작업이나 추가 커밋이 없는지 검토한다.

```bash
git --no-pager diff develop feat/pdf-parser
```

차이가 없다면 두 Branch의 추적 파일 내용이 동일한 상태이다. 차이가 있다면 다른 팀원의 후속 변경 사항인지 미반영 작업인지 확인한다.

작업 내용이 모두 반영되었고 보존할 작업이 없음을 확인한 경우에만 로컬 Branch를 강제 삭제한다.

```bash
git branch -D feat/pdf-parser
```

다음 작업은 최신 develop에서 새로운 작업 Branch를 생성하여 진행한다.

## 7. 개발 환경 및 보안

- 설치, 검증 및 JupyterHub 개인 커널 운영은 [개발환경 가이드](docs/development.md)를 따른다.
- 패키지, 모델, 환경변수가 변경되면 PR에 변경 사항을 명시한다.
- Public Repository이므로 API Key, 비밀번호, SSH 개인키, 개인정보, 비공개 RFP 원본을 커밋하지 않는다.
- 환경변수, 가상환경, 원본 데이터, 전처리 데이터, 벡터 인덱스, 모델 가중치 및 인증정보 관련 파일은 .gitignore 규칙에 따라 제외한다.
- data 폴더는 원칙적으로 .gitkeep을 통해 폴더 구조만 공유한다. 팀에서 공개하기로 합의한 V1 평가 질문 JSON과 설명 문서(README)는 `data/evaluation/v1/`에서 예외적으로 공유한다. 그 외 실제 데이터는 개인 PC 또는 GCP VM에서 별도로 관리한다. 실험 결과(`{RFP_DATA_DIR}/runs/{실험 이름}/`)는 Git에 올리지 않고 팀 Google Drive의 `runs/` 폴더에 그대로 옮겨 공유한다([evaluation/README.md](evaluation/README.md#결과-공유)).
- Python 코드, 설정 파일 및 Jupyter Notebook의 실행 결과에 민감정보가 포함되지 않도록 주의한다.
- .gitignore는 이미 추적 중인 파일이나 소스 코드 내부에 작성된 민감정보를 보호하지 못하므로 커밋 전에 반드시 변경 파일과 내용을 확인한다.

## 8. 프로젝트 종료 및 최종 결과물 관리

- develop에서 최종 통합 테스트를 실시한다.
- base: main, compare: develop으로 PR을 생성한다.
- 팀원 리뷰 및 승인 후 Squash and merge 방식으로 병합한다. PR 제목을 통합 커밋 제목으로 사용한다.
- main에 최종 결과물이 정상적으로 반영되었는지 확인한다.
- GitHub Repository의 Default Branch를 main으로 변경한다.
- 필요한 경우 최종 결과물에 버전 Tag 및 Release를 생성한다.
- 기존 로컬 Repository의 원격 기본 Branch 정보를 갱신한다.

```bash
git remote set-head origin -a
```

- Default Branch 변경 이후에도 main과 develop은 유지한다.
