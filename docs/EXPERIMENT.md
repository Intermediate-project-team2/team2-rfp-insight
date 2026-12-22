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
     data/processed/structure_chunks.jsonl
   ```
   - 내 PC: 청킹 담당자에게 받은 파일을 위 경로에 저장
   - JupyterHub: 왼쪽 파일 목록에서 `team2-rfp-insight/data/processed/`로 이동 → 업로드 버튼(↑)
3. 청크 파일이 색인과 같은지 확인 (앞 24자가 컬렉션 이름 끝 24자와 같아야 함)
   - Mac
     ```bash
     shasum -a 256 data/processed/structure_chunks.jsonl
     ```
   - Linux/JupyterHub
     ```bash
     sha256sum data/processed/structure_chunks.jsonl
     ```
   - Windows Powershell (대문자로 나옴)
     ```powershell
     Get-FileHash data\processed\structure_chunks.jsonl
     ```
   - Windows cmd
     ```bat
     certutil -hashfile data\processed\structure_chunks.jsonl SHA256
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

> TODO