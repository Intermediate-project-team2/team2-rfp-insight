# 실험 가이드

## 1. 가상환경 준비

모든 명령은 저장소 루트에서 실행합니다.

1. 가상환경 만들고 켜기 (만들기는 처음 한 번)
   - Mac/Linux
     ```bash
     python3.12 -m venv .venv
     source .venv/bin/activate
     ```
   - Windows Powershell
     ```powershell
     py -3.12 -m venv .venv
     .\.venv\Scripts\Activate.ps1
     # 실행 정책 오류가 나면 먼저: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
     ```
   - Windows cmd
     ```bat
     py -3.12 -m venv .venv
     .venv\Scripts\activate.bat
     ```
2. 의존성 설치 (가상환경을 켠 상태로 진행. 모든 OS 동일)
   ```bash
     python -m pip install -r requirements-dev.txt
     python -c "import chromadb; print(chromadb.__version__)"    # 1.5.9
   ```

---

## 2. GCP VM의 Chroma에 접속하기

VM에 있는 공유 Chroma에 접속하기 위해서는 아래 두 가지 방법을 사용할 수 있습니다. 편의에 따라 선택하시면 됩니다. 

| 실행 위치              | 접속 방법                                            | Chroma 주소         |
| ------------------ | ------------------------------------------------ | ----------------- |
| 내 PC               | [2.1. SSH 터널링](#21-ssh-터널링으로-접속하기)               | `localhost:8000`  |
| VM의 JupyterHub 터미널 | [2.2. JupyterHub 터미널](#22-jupyterhub-터미널에서-접속하기) | `localhost:18000` |

- VM의 Chroma는 VM 안(`127.0.0.1:18000`)에서만 열려 있습니다.
- VM 방화벽 설정에서 Chroma 포트를 열지 않았습니다. 인증 수단이 없고, 인덱스에 RFP 원문이 들어 있기 때문입니다.
- 팀이 공유 색인이므로 컬렉션을 지우지 마세요(`delete_collection`, `docker compose down -v` 금지).

### 2.1. SSH 터널링으로 접속하기

1. gcloud 설치 (처음 한 번)
   - Mac/Linux
     ```bash
     brew update && brew install --cask gcloud-cli
     gcloud --version
     ```
   - Windows Powershell
    
    > 참고: Windows에서 실행하는 명령은 작성자가 직접 테스트해보지 못했습니다. 

     ```powershell
     (New-Object Net.WebClient).DownloadFile("https://dl.google.com/dl/cloudsdk/channels/rapid/GoogleCloudSDKInstaller.exe", "$env:Temp\GoogleCloudSDKInstaller.exe")
     & $env:Temp\GoogleCloudSDKInstaller.exe
     # 설치가 끝나면 새 터미널에서
     gcloud --version
     ```
2. 로그인과 계정·프로젝트 지정 (처음 한 번)
  1. 브라우저에 코드잇 계정(`spai...`)이 로그인되어있는 지 확인해주세요. 
  2. 이 프로젝트 전용 gcloud 설정 만들기 (개인 GCP 설정과 섞이지 않음)
   ```bash
     # <프로젝트 ID>, <VM 이름>, <zone>은 GCP 콘솔 VM 인스턴스 개요에서 확인할 수 있습니다.
     gcloud config configurations create codeit-rfp     # gcloud에서 설정을 관리하는 단위인 configuration을 codeit-rfp라는 이름으로 새로 만들고, 그 설정을 활성화합니다. 
     gcloud config configurations list                  # 활성화된 configuration 확인
     gcloud auth login                                  # 브라우저에서 코드잇 계정 선택
     gcloud config set project <프로젝트 ID>              # 이 config에서 사용할 프로젝트를 지정
     gcloud config set compute/zone <zone>              # 이 config에서 사용할 zone을 지정
     gcloud config list                                 # account, project, zone 확인
   ```
  3. 설정 확인과 전환
   ```bash
     gcloud auth list                                  # 로그인한 계정 목록. * 표시가 지금 계정
     gcloud config configurations list                 # 설정 목록. IS_ACTIVE가 True인 것이 지금 설정
     gcloud config configurations activate codeit-rfp  # 이 프로젝트 설정으로
     gcloud config configurations activate default     # 원래 설정으로
   ```
3. VM에 처음 접속하기 
  - 이 단계를 마치면 SSH key pair가 자동으로 생성됩니다. 
   ```bash
     gcloud compute ssh <VM 이름> --zone <zone>
     # ~/.ssh/google_compute_engine(개인 key)이 없으면 ssh-keygen으로 새로 만듭니다
     #   passphrase 를 물어보면: Enter를 두 번 쳐서 넘어가세요. 비밀번호 같은 거라서 입력하면 접속할 때마다 물어서 귀찮습니다
     # 공개 key(~/.ssh/google_compute_engine.pub)를 프로젝트 메타데이터에 등록합니다
     # 이제 VM에 접속되었을 겁니다
     whoami     # VM에서 실행. 출력된 사용자 이름을 4번 별칭에 씁니다
     exit       # VM에서 나가는 명령입니다
   ```
   - **`~/.ssh/google_compute_engine`은 개인 key입니다. 절대로 공유하거나 커밋하지 마세요.**

4. 별칭 만들기 
  - 이 단계는 선택적으로 하셔도 됩니다. 다만 별칭을 한 번 설정해놓으면 매우 편리합니다. 저는 `2. 짧은 별칭 직접 쓰기`대로 하시기를 추천합니다. 
  1. gcloud가 자동으로 만들기 (별칭: `<VM 이름>.<zone>.<프로젝트 ID>`으로 자동 생성됩니다)
   ```bash
     gcloud compute config-ssh --dry-run       # ~/.ssh/config에 추가될 내용 미리 보기. 파일은 안 바뀜
     gcloud compute config-ssh                 # 프로젝트의 실행 중인 VM마다 별칭 추가
     ssh <VM 이름>.<zone>.<프로젝트 ID>           # 접속되면 exit
   ```
  2. 짧은 별칭 직접 쓰기 (별칭: `rfp-vm`)
   ```bash
     gcloud compute instances list             # EXTERNAL_IP 확인
   ```
   `~/.ssh/config`파일 맨 아래에 추가. 없으면 생성. (Windows: `C:\Users\<사용자>\.ssh\config`)
   ```text
     Host <본인이 짓고싶은 편한 별칭>
       HostName <VM 외부 IP>
       User <3번 whoami 결과>
       IdentityFile ~/.ssh/google_compute_engine
       IdentitiesOnly yes
       LocalForward 8000 127.0.0.1:18000
   ```
   - 만약 별칭을 `rfp-vm`으로 지었다면, 다음과 같이 아주 간단한 명령으로 VM에 접속할 수 있습니다. 
      ```bash
        ssh rfp-vm whoami                         # 처음엔 yes 입력. 3번과 같은 이름이 나오면 성공
      ```
5. 내 PC의 8000 포트 비우기 (로컬 Chroma를 띄워 둔 경우만)
  1. 8000번 포트를 점유하고 있는 게 있는 지 확인
   ```bash
     # mac
     lsof -i :8000                                      
     # powershell/cmd
     netstat -ano | findstr :8000
   ```  
  2. 8000번 포트를 점유하고 있는 프로세스를 종료시키거나, 그게 chroma라면 꺼야합니다. 
   ```bash
     docker compose stop chroma                         
   ```
6. ssh 터널 열기 (이 터미널은 닫지 마세요. 작업을 마쳤으면 Ctrl+C로 터널링을 종료한 후 터미널을 닫아주세요)
   ```bash
     # 넷 중 하나로 ssh 터널을 열 수 있습니다. 넷 중 하나만 실행하세요.
     gcloud compute ssh <VM 이름> --zone <zone> --ssh-flag="-N" --ssh-flag="-L 8000:127.0.0.1:18000"
     ssh -N -L 8000:127.0.0.1:18000 <VM 이름>.<zone>.<프로젝트 ID>       # gcloud로 자동으로 별칭을 만든 경우에는 이걸 사용하세요
     ssh -N rfp-vm                                                    # ~/.ssh/config 파일 편집으로 직접 별칭을 만들었다면 이걸 사용하세요
     ssh -N -L 8000:127.0.0.1:18000 <VM 사용자>@<VM 외부 IP>             # 별칭을 안 쓴다면 이걸 사용하세요
     
     # 아무것도 출력되지 않고 멈춰 있으면 정상입니다
   ```
7. 연결 확인 (새 터미널에서 가상환경을 켠 상태에서 실행해주세요)
   ```bash
     curl http://localhost:8000/api/v2/heartbeat
     # Windows는 curl.exe http://localhost:8000/api/v2/heartbeat
     
     python -c "import chromadb; c = chromadb.HttpClient(host='localhost', port=8000); [print(x.name, x.count(), x.metadata.get('index_status')) for x in c.list_collections()]"
   ```
   
   다음과 같이 나오면 정상입니다. 이제 로컬 PC 8000 포트와 GCP VM 18000 포트가 연결됐습니다.
   ```text
   {"nanosecond heartbeat":...}
   rfp-structure-v2-openai-31a7134a5bdc1c09-c6ee4e1aadbe277e214cc580 14563 ready
   ```

### 2.2. JupyterHub 터미널에서 접속하기

1. JupyterHub 터미널 열기
   ```text
     브라우저에서 http://<VM 외부 IP>:8000 로그인 → File → New → Terminal
   ```
2. 레포 클론과 가상환경 설정 (처음 한 번)
   ```bash
     unset PYTHONPATH                      # JupyterHub 터미널을 열 때마다 먼저 실행
     git clone https://github.com/Intermediate-project-team2/team2-rfp-insight.git
     cd team2-rfp-insight
     /usr/bin/python3.12 -m venv .venv     # 터미널의 python3는 공용 환경이므로 쓰지 않음
     source .venv/bin/activate
     python -m pip install -r requirements-dev.txt
   ```
3. 다음부터 터미널을 열면
   ```bash
     unset PYTHONPATH
     cd ~/team2-rfp-insight
     source .venv/bin/activate
   ```
4. Chroma와 연결 확인
   ```bash
     curl http://127.0.0.1:18000/api/v2/heartbeat
     python -c "import chromadb; c = chromadb.HttpClient(host='localhost', port=18000); [print(x.name, x.count(), x.metadata.get('index_status')) for x in c.list_collections()]"
   ```
   다음과 같이 나오면 성공입니다. 
   ```text
   {"nanosecond heartbeat":...}
   rfp-structure-v2-openai-31a7134a5bdc1c09-c6ee4e1aadbe277e214cc580 14563 ready
   ```

### 2.3. 질문 하나로 검색 확인하기

SSH 터널링으로 연결했든 JupyterHub에 접속했든 상관없이 테스트해보세요.

1. `.env` 만들기
   - Mac/Linux/JupyterHub
     ```bash
     cp .env.example .env
     ```
   - Windows Powershell
     ```powershell
     Copy-Item .env.example .env
     ```
   - Windows cmd
     ```bat
     copy .env.example .env
     ```
   - `.env`에서 고칠 줄
     ```dotenv
     OPENAI_API_KEY=<본인 key>
     ```
   - JupyterHub에 접속하셨다면 .env 파일에서 RFP_CHROMA_PORT=18000으로 설정해놔야 합니다.
     ```bash
     sed -i 's/^RFP_CHROMA_PORT=.*/RFP_CHROMA_PORT=18000/' .env
     ```
2. 청크 파일 두기
   ```text
     data/processed/chunks/structure-v2/structure_chunks.jsonl
   ```
   - 설정 파일의 `[chunking] path`가 가리키는 위치입니다. 위 경로는 `01-baseline`의 값입니다.
   - 내 PC: 청킹 담당자에게 받은 파일을 위 경로에 저장
   - JupyterHub: 왼쪽 파일 목록에서 `team2-rfp-insight/data/processed/chunks/structure-v2/`로 이동(폴더가 없으면 만들기) → 업로드 버튼(↑)
   - 예전 위치(`data/processed/structure_chunks.jsonl`)에 있는 파일은 위 경로로 옮기면 됩니다. 색인은 그대로 씁니다.
3. 청크 파일이 색인과 같은지 확인 (앞 24자가 컬렉션 이름 끝 24자와 같아야 함)
   - Mac
     ```bash
     shasum -a 256 data/processed/chunks/structure-v2/structure_chunks.jsonl
     ```
   - Linux/JupyterHub
     ```bash
     sha256sum data/processed/chunks/structure-v2/structure_chunks.jsonl
     ```
   - Windows Powershell (대문자로 나옴)
     ```powershell
     Get-FileHash data\processed\chunks\structure-v2\structure_chunks.jsonl
     ```
   - Windows cmd
     ```bat
     certutil -hashfile data\processed\chunks\structure-v2\structure_chunks.jsonl SHA256
     ```
   결과가 아래와 같으면 통과입니다.
     ```text
     c6ee4e1aadbe277e214cc580...    # 2026-12-22 색인 기준
     ```
4. 질문 하나 테스트 검색으로 정상 동작 확인 
  - 질문 임베딩 때문에 OpenAI를 직접 1회 호출합니다. 
   ```bash
     python -m src.pipelines.rag.search "한국로봇산업진흥원의 온라인평가 체계 구축 사업 예산은 얼마야?" --openai -k 9
   ```
   
   아래와 같이 나오면 정상입니다.
   ```text
   [R073 | 한국로봇산업진흥원 | ... | p.3]
   ... 사업예산 : 77,241,000원 이내 (VAT포함) ...
   ```
5. Trouble Shooting

| 오류                                   | 해결                                                              |
| ------------------------------------ | --------------------------------------------------------------- |
| `No module named 'chromadb'`         | 가상환경 켜기 → `python -m pip install -r requirements-dev.txt`       |
| 2.1의 3번 `gcloud compute ssh`에서 권한(permission) 오류 | VM 관리자에게 이 프로젝트의 SSH 접속 권한 요청 |
| `Permission denied (publickey)`      | 별칭의 `User`가 2.1의 3번 `whoami` 결과와 같은지, `IdentityFile` 경로 확인 |
| 별칭 접속이 멈추거나 `Connection timed out` | VM 외부 IP가 바뀜. 4-1은 `config-ssh --remove` 후 다시 실행, 4-2는 `HostName` 고치기 |
| 터널 열 때 `Address already in use`      | `docker compose stop chroma` 또는 8000을 쓰는 프로그램 끄기                |
| `Chroma 연결 실패`, `Connection refused` | 2.1: 터널 터미널이 열려 있는지 확인. 2.2: `.env`의 `RFP_CHROMA_PORT=18000` 확인 |
| `색인 없음: ...`                         | `--openai` 빠짐, 또는 2.3의 3번 해시가 다름                                 |
| `OPENAI_API_KEY가 필요합니다`              | `.env`의 `OPENAI_API_KEY` 확인                                     |
| JupyterHub에서 pip 설치가 깨짐              | `unset PYTHONPATH` 후 다시 설치                                      |


---

## 3. 실험하기

실험 하나는 **기준 실험에서 한 가지만 바꾸고, 같은 질문셋으로 다시 재서, 점수가 달라진 이유까지 적는 것**입니다.
질문 하나로 가볍게 시험해 보는 것은 실험 번호 없이 노트북 3장에서 자유롭게 하면 됩니다.

| 순서 | 하는 일 | 남는 것 |
| --- | --- | --- |
| [3.1](#31-무엇을-바꿀지-정하기) | 무엇을 왜 바꿀지, 어떤 점수가 오를지 정하기 | 설정 파일, 노트북 |
| [3.2](#32-노트북으로-실행하기) | 스모크 → 검색 평가 → 답변 생성 → 채점 | `runs/{실험 이름}/` |
| [3.3](#33-기준-실험과-비교하기) | 기준 실험과 비교하기 | 노트북 9장 |
| [3.4](#34-틀린-원인-찾기) | 틀린 문항의 원인 찾기 | 노트북 10장 |
| [3.5](#35-정리하고-공유하기) | 결과 공유 | Drive, PR |

### 3.1. 무엇을 바꿀지 정하기

1. **틀린 문항에서 시작합니다.** 기준 실험 노트북의 결론을 보고, 가장 많이 틀린 원인 하나를 고릅니다.
2. **예상을 먼저 적습니다.** 예: "`top_k`를 늘리면 복수 문서의 근거 Recall이 오른다." 결과를 본 뒤에 적으면 어떤 결과든 맞아 보입니다.
3. **한 가지만 바꿉니다.** 두 가지를 함께 바꾸면 무엇 때문에 점수가 달라졌는지 알 수 없습니다.
4. **설정 파일을 만듭니다.** 기준 설정을 복사해 새 번호를 붙이고, 맨 위 주석에 기준과 바꾼 점을 적습니다. 번호는 `configs/`와 팀 Drive의 `runs/`를 모두 보고 정합니다. 자세한 규칙은 [실험 이름 규칙](experiment-naming.md)에 있습니다.
   ```bash
     cp configs/01-baseline.toml configs/03-top-k-6.toml
   ```

무엇을 바꾸는지에 따라 준비할 것이 다릅니다.

| 바꾸는 것 | 고치는 곳 | 새 색인 |
| --- | --- | --- |
| `top_k`, 생성 모델 | 설정 파일 | 필요 없음 |
| 프롬프트 | `evaluation/generation/baseline.py`의 `SYSTEM_PROMPT`와 `PROMPT_VERSION`을 함께 | 필요 없음 |
| 답변 생성 기법 (예: 앞 대화 반영) | 설정 파일의 `[generation]`([사용법](../evaluation/generation/techniques/README.md)) | 필요 없음 |
| 검색 방식 (예: 문서별 검색) | 실험 노트북 안의 새 코드([아래 원칙](#새-코드는-노트북에만-둡니다)). 무엇을 바꿨는지 설정 파일 맨 위 주석에도 적기 | 대개 필요 없음 |
| parent-child 검색 (2026-12-29 채택) | 설정 파일의 `[parent_child]`([사용법](retrieval/retrieval.md#parent-child-검색)). `[chunking] path`에는 child 청크 파일을 적기 | child 색인이 **필요함. 먼저 팀과 정하기**. parent는 색인하지 않음 |
| 하이브리드 검색, CE 리랭킹 (2026-12-31 채택) | 설정 파일의 `[hybrid]`, `[reranking]`([사용법](retrieval/retrieval.md#하이브리드-검색)). `[parent_child]`가 있어야 함. 채택한 값은 `configs/79-agent-prompt-rules-ce-hybrid-top-8.toml` | 필요 없음. parent-child의 child 색인을 그대로 씀. CE는 `requirements-reranking.txt` 설치와 모델 내려받기가 필요함([준비](retrieval/ce-parent-reranking.md)) |
| 임베딩 모델 | 설정 파일의 `[embedding]` | **필요함. 먼저 팀과 정하기** |
| 청크 | 새 청크 파일을 `data/processed/chunks/{청크 버전}/`에 두고, 설정 파일의 `[chunking] path`에 그 경로를 적기 | **필요함. 먼저 팀과 정하기** |

- 새 색인은 전체 문서를 다시 임베딩하는 비용이 들고 공유 Chroma에 추가됩니다. 만드는 방법은 [임베딩과 저장](retrieval/embedding-indexing.md)에 있습니다.
- `[parent_child]`를 켠 설정은 에이전트 평가, 생성 베이스라인, 검색 평가에서 쓸 수 있습니다. 검색 평가는 [근거 지표만 재고 문서 지표는 비워 둡니다](retrieval/retrieval-evaluation.md#parent-child-검색의-평가). 노트북 템플릿(`experiment_template.ipynb`)은 3장, 4.2, 9장에서 child로 검색하거나 대조하므로 아직 지원하지 않습니다. 명령으로 실행하세요.
- 코드나 프롬프트를 바꿨다면 **커밋한 뒤에 실행합니다.** 결과에는 커밋 번호만 기록되므로, 커밋하지 않은 변경은 나중에 확인할 수 없습니다.

#### 새 코드는 노트북에만 둡니다

**실험하려고 새로 쓴 코드는 모듈로 만들지 않고 실험 노트북 안에 둡니다. 팀에서 그 방법을 고정하기로 정하면 그때 `src/`로 옮겨 모듈로 만듭니다.** 실험은 채택되지 않는 경우가 많고, 미리 모듈로 만들면 쓰지 않는 코드가 서비스 코드에 남기 때문입니다.

**예외: 답변 생성 기법은 `evaluation/generation/techniques/`에 모듈로 둡니다.** 같은 기법을 여러 실험에서 켜고 끄며 비교하고, 다른 기법 위에 쌓아야 하기 때문입니다. 실험설정 파일의 `[generation]`에서 켜며, 서비스 코드인 `src/`에는 넣지 않습니다. 채택하기로 정한 기법만 `src/`로 옮깁니다. 켜는 방법은 [techniques/README.md](../evaluation/generation/techniques/README.md)에 있습니다.

| 단계 | 코드 위치 | 할 일 |
| --- | --- | --- |
| 실험 중 | `notebooks/{실험 이름}.ipynb` | 새 함수는 노트북 셀에 씁니다. `src/`의 기존 모듈은 불러다 쓰되 고치지 않습니다 |
| 채택하지 않음 | 노트북에 그대로 | 옮기지 않습니다. 노트북이 기록으로 남습니다 |
| 팀에서 고정하기로 함 | `src/` | 모듈로 옮기고 테스트를 추가합니다. 실험 결과 PR과 나눠 `feat` PR로 올립니다 |

모듈로 옮긴 뒤에는 노트북과 같은 결과가 나오는지 몇 문항으로 확인합니다.

### 3.2. 노트북으로 실행하기

공유 Chroma에 연결한 상태에서 합니다([2장](#2-gcp-vm의-chroma에-접속하기)).

1. 템플릿을 실험 이름으로 복사하고, 1장의 `CONFIG`와 `CHANGED`를 채웁니다.
   ```bash
     cp notebooks/experiment_template.ipynb notebooks/03-top-k-6.ipynb
   ```
2. 노트북을 위에서부터 실행합니다. 모델을 부르는 셀은 `ALLOW_MODEL_CALLS`와 그 셀의 `RUN`을 모두 `True`로 바꿔야 돌아갑니다.

| 노트북 | 하는 일 | 다음으로 넘어가기 전에 볼 것 | 비용 |
| --- | --- | --- | --- |
| 4.1 | 무료 스모크 | 끝까지 도는지. 점수에는 의미가 없음 | 없음 |
| 4.2 | API 스모크 (문항 1개) | 키와 모델 이름이 맞는지 | 아주 적음 |
| 5장 | 공유 색인 확인 | "공유 색인 있음"이 나오는지 | 없음 |
| 6장 | 검색 평가 (30문항) | 근거 Recall | $0.001 미만 |
| 7장 | 답변 생성 (5문항 → 50문항) | 5문항의 답변을 직접 읽어 보기 | 약 $0.02 |
| 8장 | 채점 (50문항) | 채점 전에 나오는 예상 비용 | 약 $0.17 |

비용은 `01-baseline`에서 잰 값입니다. `top_k`를 늘리거나 모델을 바꾸면 달라집니다. 팀 전체의 OpenAI 한도는 $20입니다.

- **채점하기 전에 근거 Recall부터 봅니다.** 비용의 대부분은 채점에서 나오므로, 기준보다 떨어졌다면 채점까지 할지 다시 생각합니다. 설정만 바꾼 실험은 6장에서, 후속 질문이나 답변 생성 기법(`[generation]`)을 켠 실험, 노트북에 새 코드를 쓴 실험은 답변을 만든 뒤 9장의 Recall 표에서 봅니다.
- **결과가 나온 뒤에는 설정 파일을 고치지 않습니다.** 값을 바꾸려면 새 번호로 만듭니다.
- **`01-baseline`, `02-top-k-9`의 예전 결과 폴더에는 이어서 실행하지 않습니다.** 2026-12-24에 두 설정 파일에 `[chunking] path`를 추가했습니다. 값은 그대로이고 같은 청크 파일을 가리키지만, 그 전에 만든 `runs/{실험 이름}/setting.toml`과 내용이 달라 그 폴더에서는 평가가 시작하지 않습니다. 다시 재려면 새 번호의 실험설정을 만듭니다.
- **노트북에 새 코드를 쓴 실험은 6장과 7장 대신 직접 답변을 만듭니다.** 두 장은 저장소의 명령을 그대로 부르므로 노트북의 새 코드가 반영되지 않습니다. 50문항의 답변을 노트북에서 만들어 `runs/{실험 이름}/`에 아래처럼 저장하면 8장 채점과 9장 비교를 그대로 쓸 수 있습니다.
  - `generation/answers.jsonl`, `generation/run_info.json`: 형식은 [생성 평가 안내](../evaluation/generation/README.md#2-입력-파일-형식)를 따릅니다. 9장의 Recall 표에 나오려면 `run_info.json`에 `chunk_data.sha256`(청크 파일의 해시)도 넣습니다.
  - `setting.toml`: `runs.keep_setting(settings.config_file, EXP)`로 설정 파일의 사본을 남깁니다.
  - 검색할 때는 노트북 3.2처럼 `ScopedRetriever`를 씁니다. V0는 문서 10건에서만 찾아야 기준 실험과 비교할 수 있습니다.
- 노트북 없이 명령으로 실행하는 방법은 [evaluation/README.md](../evaluation/README.md)에 있습니다.

### 3.3. 기준 실험과 비교하기

노트북 9장에서 봅니다. **질문셋, 채점 모델, 검색한 문서 범위가 같은 실험끼리만** 비교합니다. 다른 팀원의 결과는 Drive에서 내려받아 `runs/`에 두면 함께 나옵니다.

| 볼 것 | 알 수 있는 것 |
| --- | --- |
| 근거 Recall | 답에 필요한 근거를 얼마나 찾았나 (검색) |
| 성공 수 | 답변이 맞았나 (검색 + 생성) |
| 잘못된 거절 | 답이 있는데 "없다"고 했나 |
| 충실성 | 자료에 없는 말을 지어냈나 |
| 답변 시간, 비용 | 좋아진 만큼 느려지거나 비싸졌나 |

- **유형별로 봅니다.** 전체 점수가 같아도 한 유형이 오르고 다른 유형이 떨어졌을 수 있습니다.
- **한두 문항 차이로 우열을 정하지 않습니다.** 유형마다 10문항이고 한 번만 잰 점수라, 우연일 수 있습니다. 바뀐 문항의 ID를 보고, 예상한 이유로 바뀌었는지 확인합니다.
- **V0 점수는 실제 서비스보다 쉬운 조건의 점수입니다.** 전체 문서가 아니라 문서 10건에서만 검색합니다. V1 점수와 비교하지 않습니다.

### 3.4. 틀린 원인 찾기

점수만으로는 다음에 무엇을 할지 정할 수 없습니다. 틀린 문항을 다음 순서로 나눕니다.

1. **근거를 찾았는데 틀렸나, 근거를 못 찾아서 틀렸나?**
   `generation/failures.md`에는 틀린 답변이, `retrieval/failures.csv`에는 근거를 놓친 문항이 있습니다. 후속 질문은 `failures.csv`에 없으므로, `generation/answers.jsonl`의 `contexts`(모델에게 준 청크)를 보고 따로 판단합니다.
2. **근거를 못 찾았다면 어디서 놓쳤나?**
   `retrieval/records.jsonl`에서 `relevant_doc_ids`(정답 문서)와 `service_doc_ids`(찾은 문서)를 비교합니다.

| 어디서 틀렸나 | 확인 방법 | 시도해 볼 것 |
| --- | --- | --- |
| 정답 문서가 빠짐 | `service_doc_ids`에 정답 문서가 없음 | 문서별로 나눠 검색 |
| 문서는 맞는데 다른 청크를 고름 | 문서는 있지만 `missing_groups`가 비어 있지 않음 | `top_k`, 키워드 검색 함께 쓰기, 리랭커, 청크 |
| 질문만으로는 대상을 알 수 없음 | 후속 질문이고, 앞 대화를 봐야 어느 사업인지 알 수 있음 | 앞 대화를 반영해 검색 (설정 파일의 `[generation]`에서 `history` 켜기) |
| 근거는 있는데 답이 틀림 | 근거를 모두 찾았는데 실패 | 프롬프트, 생성 모델 |

원인을 적을 때 지킬 것:

- **맞은 문항도 함께 봅니다.** 틀린 문항에서 보인 특징이 맞은 문항에도 똑같이 있다면 원인이 아닙니다.
- **놓친 정답은 대신 뽑힌 청크와도 비교합니다.** 예를 들어 "청크가 길어서 놓쳤다"고 하려면, 찾은 정답보다 긴지뿐 아니라 그 질문에서 대신 뽑힌 청크보다 긴지도 봐야 합니다.
- **우연히 맞은 문항을 따로 적습니다.** 근거를 못 찾았는데 성공한 문항입니다.
- **확인한 것과 짐작한 것을 나눠 적습니다.** 짐작은 다음 실험의 가설로 씁니다.

**돈을 쓰기 전에 저장된 기록으로 먼저 확인할 수 있습니다.** `records.jsonl`의 `document_candidates`에는 문항마다 상위 50개 청크가 순위대로 있습니다(`[parent_child]`를 켠 실험은 비어 있습니다). 정답 청크가 7위라면 `top_k`를 9로 늘려 찾을 수 있지만, 30위라면 `top_k`로는 어렵습니다. 이렇게 본 것은 실험할지 정하는 데만 쓰고, 채택은 실제로 돌린 점수로 정합니다.

### 3.5. 정리하고 공유하기

1. **노트북 10장 결론을 씁니다.** 채택할지, 무엇이 얼마나 바뀌었는지, 예상과 무엇이 달랐는지 적습니다. 점수가 떨어진 실험도 남깁니다. 같은 시도를 되풀이하지 않게 해 줍니다.
2. **노트북을 정리하고 검사합니다.** RFP 내용이 나올 수 있는 출력이 지워지고 점수 표는 남습니다.
   ```bash
     python scripts/clean_notebook.py notebooks/03-top-k-6.ipynb
     git add notebooks/03-top-k-6.ipynb
     python -m pytest tests/test_notebook_outputs.py
   ```
3. **`runs/{실험 이름}/` 폴더를 팀 Drive의 `runs/`에 그대로 올립니다.** `_demo/`는 올리지 않습니다. 결과 원본에는 RFP 내용이 들어 있으므로 Git에 올리지 않습니다.
4. **실험용 양식으로 PR을 올립니다.** 여는 방법은 [CONTRIBUTING.md](../CONTRIBUTING.md) 5장에 있습니다. RFP 내용은 적지 않고, 문항은 `V0-F-01`처럼 ID로만 적습니다.
5. **팀에서 채택하기로 정하면** 노트북의 새 코드를 [모듈로 옮기고](#새-코드는-노트북에만-둡니다), 새 번호의 기준 실험을 만듭니다([팀 기준 설정](experiment-naming.md#팀-기준-설정)).
