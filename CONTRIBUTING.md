# RFP Insight 협업 가이드

## 1. 프로젝트 운영 기준

- Organization: `Intermediate-project-team2`
- AI Repository: `team2-rfp-insight` (Public)
- 팀원 6명
- 시나리오 B(API 기반 RAG)를 먼저 구현하고 시나리오 A(GCP 모델 실행 기반)로 확장한다.
- 패키지 관리 도구는 pip로 통일한다. Python 및 패키지 세부 버전은 별도 확정한다.

## 2. Branch 전략

| Branch | 목적 |
|---|---|
| `main` | 검증된 코드 및 마일스톤 결과물 관리(Default Branch) |
| `develop` | 기능 통합 및 테스트 |
| 작업 Branch | 최신 develop에서 분기하여 작업별 개발 |

- `main`, `develop`에 직접 Push하지 않는다. Force push 및 삭제를 금지한다.
- 작업 Branch → develop: PR 및 Squash merge
- develop → main: 통합 테스트 후 PR 및 Merge commit
- 병합된 작업 Branch는 삭제한다. main과 develop은 삭제하지 않는다.
- Default Branch가 main이므로 작업 PR 생성 시 base를 develop으로 직접 지정한다.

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
| chore | 환경 및 관리 작업 | `chore: requirements.txt 설정` |
| style | 동작 변경 없는 코드 형식 수정 | `style: 들여쓰기 정리` |
| perf | 성능 개선 | `perf: 임베딩 처리 속도 개선` |

## 4. Branch Naming Convention

- 기본: `type/task-name`
- Issue 번호 선택 사용: `type/12-task-name`
- Commit Type 8개를 동일하게 사용한다. 신규 기능은 `feat/`로 시작한다.
- 영어 소문자, 하이픈으로 단어 구분, 공백 금지
- 팀원별이 아닌 작업별로 생성한다.

예: `feat/pdf-parser`, `feat/agent-tools`, `fix/retrieval-error`, `docs/collaboration-guide`

## 5. Pull Request Convention

- 제목은 Commit Convention과 동일하게 작성한다.
- PR 양식에 작업 목적, 주요 변경 사항, 테스트 방법 및 결과, 실행 환경 및 의존성 변경, 관련 Issue, 리뷰 요청 사항 및 체크리스트를 작성한다.
- 테스트하지 않았다면 미실행 사실과 이유를 명시한다. 해당 없는 항목은 해당 없음으로 표시한다.
- PR 작성자가 관련 팀원에게 직접 리뷰를 요청하거나 팀채팅을 통해 PR을 알린다.
- PR 작성자 외 팀원 최소 1명의 승인이 필요하다.
- 승인 후 검토 대상 변경 내용이 달라지면 기존 승인이 무효화되어 재승인이 필요하다.
- 미해결 리뷰 대화를 해결한 후 병합한다.
- 미귀속 Copilot PR에는 추가 승인 1명이 필요하다.
- 조건 충족 후 모든 팀원이 Merge할 수 있다(PR 작성자도 가능).
- 관리자에게도 동일한 보호 규칙을 적용한다(우회 권한 없음).
- 작업 PR은 Squash merge 시 PR 제목을 통합 커밋 제목으로 사용한다. develop → main은 Merge commit을 사용한다.

## 6. 실제 작업 순서 (터미널 예시)

처음 참여하는 경우:

```bash
git clone https://github.com/Intermediate-project-team2/team2-rfp-insight.git
cd team2-rfp-insight
```

매 작업 시작 시(기존 작업이 커밋 또는 안전하게 보관된 상태에서):

```bash
git switch develop
git pull --ff-only origin develop
git switch -c feat/pdf-parser
```

코드 수정 및 테스트 후:

```bash
git status
git diff
git add <변경한-파일-경로>
git diff --cached
git commit -m "feat: PDF 파싱 기능 추가"
git push -u origin feat/pdf-parser
```

위 파일 경로와 Branch 이름은 실제 작업에 맞게 변경한다. GitHub에서 base: develop, compare: 작업 Branch로 PR을 생성하고 리뷰를 요청한다. 승인 및 기타 병합 조건 충족 후 Squash merge하고 작업 Branch를 삭제한다.

다음 작업 시작 전에 develop을 최신 상태로 갱신한다.

## 7. 개발 환경 및 보안

- pip를 사용하며, requirements.txt 기반 버전 공유 방식은 개발 환경 설정 단계에서 확정한다.
- VM을 함께 사용하더라도 개인 Linux 계정 아래 독립적인 Git 작업 폴더와 가상환경을 사용하도록 권장한다.
- 패키지, 모델, 환경변수가 변경되면 PR에 변경 사항을 명시한다.
- Public Repository이므로 API Key, 비밀번호, SSH 개인키, 개인정보, 비공개 RFP 원본을 커밋하지 않는다.
- .env, 가상환경, 원본 데이터 및 모델 파일의 제외 규칙은 별도 보안 설정 단계에서 확정한다. 커밋 전에 반드시 변경 파일을 확인한다.
