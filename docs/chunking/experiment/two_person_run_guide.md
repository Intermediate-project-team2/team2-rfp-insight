# V0 청킹 실험 · A/B 담당자 실행 가이드

[03-chunk-e0-run-all.ipynb](../../../notebooks/03-chunk-e0-run-all.ipynb)를 두 사람이 각자 실행한다. **A가 E0 기준 기록을 공유한 뒤부터 두 그룹은 병렬로 진행할 수 있다.**

| 담당 | 직접 검색 8개 조건 | E0 최초 생성 | Parent-Child 조건 |
|---|---|---|---|
| A | `GROUP_A` | 최초 1회만 `True` | `["A-PC"]` |
| B | `GROUP_B` | 항상 `False` | `["B-PC"]` |

**실행 순서**　`test` → `dry_run` → `full` → `collect` → Parent 선정 확인 → PC `dry_run` → PC `full` → 최종 `collect`

## 1. 두 사람 모두 준비하기

같은 Git 커밋과 동일한 원본 파일을 사용한다. 경로는 저장소 루트 기준이다. VS Code에서는 프로젝트의 Python 3.12 가상환경을 노트북 커널로 선택한다.

| 필요한 파일 | 위치 |
|---|---|
| 전체 파싱본 | `data/parsed/final/rfp_parsed_final.jsonl` |
| 메타데이터 | `data/parsed/final/metadata_98.csv` |
| V0 질문셋 | `data/evaluation/v0/v0_questions_50.json` |
| 개인 설정 | `team2-rfp-insight/.env` (`compose.yaml`과 같은 폴더) |

### 팀 공용 Chroma 연결

**로컬 VS Code에서 노트북을 돌려도 된다.** 청크와 결과 파일은 노트북 커널이 실행되는 컴퓨터에 저장된다. `full`에서 팀 VM의 Chroma에 벡터 색인을 만들거나 기존 색인을 재사용한다. 공용 Chroma에 연결해도 두 사람의 파일은 자동으로 공유되지 않는다.

**로컬 VS Code 기준**으로 각자 `.env`에 다음 값을 설정한다. 키는 개인 키로 바꾸고 Git에 올리지 않는다.

```dotenv
OPENAI_API_KEY=<본인 OpenAI API 키>
RFP_CHROMA_HOST=localhost
RFP_CHROMA_PORT=8000  (jupyterhub를 사용한다면, 18000)
```

`full` 전에 로컬 8000번 포트를 비운다. 로컬 Chroma가 쓰고 있다면 `docker compose stop chroma`로 중지한다. VM 사용자명과 IP를 바꿔 SSH 터널을 열고 실행 중에는 터미널을 유지한다.

```bash
ssh -N -L 8000:127.0.0.1:18000 <VM사용자>@<VM외부IP>
```

다른 터미널에서 `curl http://127.0.0.1:8000/api/v2/heartbeat`로 응답을 확인한다.

**팀 VM의 JupyterHub에서 실행한다면** SSH 터널 없이 `RFP_CHROMA_PORT=18000`을 사용한다. [팀 실험 문서의 접속 안내](../../EXPERIMENT.md)를 참고한다.

## 2. test · 설정 파일 준비

첫 코드 셀 **0-1**에서 담당 그룹을 지정한 뒤 **Run All**을 누른다. 이후에도 모드나 조건을 바꿀 때마다 Run All을 실행한다.

```python
DATASET = "V0"
EXPERIMENT_IDS = GROUP_A  # B 담당자는 GROUP_B
RUN_MODE = "test"
```

~~1. 노트북 **부록 A**에서 설정 목록을 확인한다. 모두 `일치`이면 생성은 건너뛴다.~~

2. 설정이 없다면(없을 겁니다!) 팀과 실험 번호를 확인한 뒤 **정식 설정 생성** 셀에서만 `RUN = True`로 바꾸고 **그 셀만 실행**한다. (하위 이미지를 참고해주세요!. 노트북에서 해당 셀에 가셔서 설정 RUN=False로 되어 있는 걸 RUN=True로 바꾸시면 됩니다!)

![alt text](image.png)

3. 설정을 변경했으면 다시 Run all을 클릭해 전체 노트북을 한번 돌린다

4. 노트북 전체 셀에서 성공적으로 실행이 끝났다면 프로젝트 폴더의 configs/ 를 확인한다. 실험할 toml 파일(각 담당자마다 9개씩(parent-child. toml 하나 포함) 생성되어 있을 겁니다!)이 생성되어 있음을 확인한다.  

5. 4의 과정에서 문제없이 마무리 되었다면 **`RUN = False`로 복원**한다. 
## 3. dry_run · 청크 생성과 품질 검사

```python
DATASET = "V0"
EXPERIMENT_IDS = GROUP_A  # B 담당자는 GROUP_B
RUN_MODE = "dry_run"
```

담당 그룹(EXPERIMENT_IDS)을 유지하고 `RUN_MODE = "dry_run"`으로 바꾼다. **OpenAI와 Chroma 연결 없이** 진행할 수 있다.

#### 1. **A 담당자**는 공유 E0 기준 기록이 없을 때만 0-2의 `INITIALIZE_E0 = True`로 Run All을 실행한다. 생성 후 즉시 `False`로 복원한다. (하단 이미지의 셀 위치로 가시면 됩니다!)

![alt text](image-2.png)
![alt text](image-3.png)

#### 2. **A → B**로 `data/processed/chunks/_references/v0-structure-v2.json`을 공유한다. B는 같은 상대 경로에 저장한다. 이미 팀 기준 기록이 있다면 두 사람 모두 그 파일을 사용한다.
#### 3. **B 담당자**는 0-2의 **`INITIALIZE_E0 = False`** 를 확인하고 Run All을 실행한다. B의 컴퓨터에 E0 청크가 없으면 노트북이 원본에서 재생성한 뒤 공유 기준과 대조한다.

두 컴퓨터에서 각각 `final/`의 지정 문서 10건이 `data/parsed/v0/`로 자동 추출된다. 노트북 **3-1에서 품질 검사 5개 항목**, **3-2에서 청크 수와 색인 토큰**을 확인한다.

| 저장 위치 | 생성되는 파일 |
|---|---|
| `data/processed/chunks/v0-<청크 버전>/` | `structure_chunks.jsonl` 청크 본문, `version.json` 생성 기록, `chunk_table_boundary_log.csv` 표 경계 판정 |
| `data/runs/<실험 이름>/` | `manifest.json` 실행 상태·출처, `quality.json` 품질·통계, `setting.toml` 설정 사본 |
 
#### 이때 위 표의 저장 위치에 해당 파일들이 생성되었음이 확인되고, 전체 셀 실행이 끝났다면 다음 단계로 넘어간다

예를 들어 A-R20은 `v0-structure-v8/`에 청크를, `09-chunk-a-r20/`에 결과를 저장한다. [품질 지표 읽는 법](../quality_json_guide.md)

## 4. full · 유료 임베딩과 검색 평가

```python
DATASET = "V0"
EXPERIMENT_IDS = GROUP_A  # B 담당자는 GROUP_B
RUN_MODE = "full"
```

1. 팀 Chroma 연결을 확인한다. 담당 그룹을 그대로 두고 `RUN_MODE = "full"`로 Run All을 실행한다.

2. Run All을 눌렀다면 VS code 입력창에 커서가 뜰 것이다. **VS Code 입력창에 대문자 `FULL`을 입력하고 Enter**를 누른다. 빈칸이나 다른 값은 청크 검사·저장까지만 진행한다.

3. 승인하면 신규 색인의 문서와 검색 질문에 **유료 OpenAI 임베딩**을 사용한다. 노트북 4-5에서 담당 조건 8개 모두 `completed`, 30문항 채점 완료, 미평가 없음인지 확인한다.

`full`은 `dry_run` 과정도 포함한다. 비용을 쓰기 전에 청크를 확인할 수 있도록 첫 실행은 두 단계로 나눠 진행하는 것을 권장한다.

## 5. collect · 그룹별 Parent 선정

```python
DATASET = "V0"
EXPERIMENT_IDS = GROUP_A  # B 담당자는 GROUP_B
RUN_MODE = "collect"
```

각자 `RUN_MODE = "collect"`로 Run All을 실행한다. 노트북은 **현재 컴퓨터의 실행 폴더 전체**를 읽고 `data/runs/chunking_comparison/`에 다음 파일을 저장한다.

| 파일 | 확인할 내용 |
|---|---|
| `summary.csv` | 조건별 청크 수, 품질, 검색 점수, 토큰 수, 완료 상태 |
| `selection_A.json`, `selection_B.json` | 그룹별 선정 상태와 선정된 조건 ID |

각 그룹 8개 조건이 모두 품질 검사와 채점을 마치면 **Recall@4 최대 → Hit Rate@4 최대 → MRR@4 최대 → 색인 토큰 최소** 순으로 비교한다. 동점인 후보끼리만 다음 기준을 적용한다.

**summary.csv를 열어 status를 확인한다 자기 그룹의 `status`가 `selected`이면 PC 실험을 시작한다.** 다른 그룹이 `incomplete`여도 된다. 자기 그룹이 `incomplete`이면 `pending` 조건을 마치고 다시 취합한다. `tie`이면 팀 검토 전까지 PC를 보류한다.

## 6. Parent-Child 실험과 최종 취합

첫 코드 셀의 `EXPERIMENT_IDS`를 A는 `["A-PC"]`, B는 `["B-PC"]`로 바꾼다. 노트북이 선정 파일의 `selected_id`로 Parent 청크를 자동 연결하므로 **TOML을 수정하지 않는다.**

| 순서 | `RUN_MODE` | 확인할 내용 |
|---|---|---|
| 1. 권장 | `"dry_run"` | 선정된 Parent ID와 생성된 Child 수, 품질 검사 결과 |
| 2. 평가 | `"full"` | `FULL` 승인 후 Child로 검색하고 Parent 기준으로 30문항 채점 |
| 3. 최종 비교 | `"collect"` | 갱신된 `summary.csv`와 노트북 6-2의 비교표 |

**두 그룹을 한 표로 합치려면** 한 사람이 상대 담당자의 `data/runs/<실험 이름>/` 폴더 전체를 PC까지 포함해 같은 상대 경로에 모은다. PC를 실행한 그룹은 당시 사용한 `selection_A.json` 또는 `selection_B.json`도 해당 담당자에게 받아 둔다. 다른 사람이 만든 미완료 선정 파일로 덮어쓰지 않는다. 마지막으로 `collect`를 다시 실행한다.

[전체 실험 조건표와 오류 대응](experiment_run_guide.md) · [dry-run 결과 해석](../dry_run_results.md)
