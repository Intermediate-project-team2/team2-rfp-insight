# 로컬 모델 서버: LLM과 임베딩 (팀 GCP VM)

Hugging Face의 공개 모델을 팀 GCP VM의 GPU에 올려 두고, 팀 코드가 OpenAI API처럼 부르게 하는 방법입니다.
12/19 회의 결정에 따라 실험과 결정은 OpenAI로 하고, 로컬 모델은 12/30에 바꿔 끼워 비교합니다.
이 문서는 그때 쓸 서버를 미리 준비해 두는 용도입니다.

- 서빙 프로그램: [vLLM](https://docs.vllm.ai) 0.35.0. 모델을 GPU에 올려 두고 요청이 오면 답을 돌려주는 서버입니다.
- 모델: [`RedHatAI/Qwen3.5-9B-FP8-dynamic`](https://huggingface.co/RedHatAI/Qwen3.5-9B-FP8-dynamic). `docs/ARCHITECTURE.md`의 Qwen3.5-9B를 FP8(숫자를 8비트로 줄인 형식)로 저장한 공개 모델입니다. 원본(19.3GB)보다 작고, L4 GPU가 FP8을 바로 계산할 수 있습니다. Apache-2.0 라이선스이고 Hugging Face 토큰 없이 받을 수 있습니다.
- 임베딩 모델: [`telepix/PIXIE-Rune-v1.5`](https://huggingface.co/telepix/PIXIE-Rune-v1.5). LLM과 별도의 서버로 켭니다. 설치(2장)는 함께 하고, 켜기·점검·부르는 방법은 [8장](#8-임베딩-서버)에 있습니다. 1장과 3~5장은 LLM 서버 이야기입니다.

**2026-12-21 팀 VM에서 확인한 것(LLM)**: 설치(약 15분)와 모델 다운로드(약 5분) 후 서버를 켜는 데 약 2분.
GPU 메모리 17.5GB 사용(모델 12.7GB + 대화 기록용 KV 캐시 5.5GB). 32,768 토큰짜리 요청을 동시에 4개까지 담을 수 있고,
지어낸 짧은 질문 하나에 0.7초 만에 답했습니다. `check_llm.py`와 OpenAI Python 클라이언트(ChatOpenAI가 안에서 쓰는 것) 모두 통과했습니다.
tool calling 옵션을 켠 뒤에는 도구를 붙인 요청(모델이 도구를 부름)과 도구 결과를 돌려준 다음 요청(모델이 결과로 답함)도 HTTP 200으로 통과했습니다.
Docker Compose로 띄운 팀 서버에서도 확인했습니다(PR #25 리뷰): `api` 컨테이너에서 `host.docker.internal`이 `172.17.0.1`로 이어지고,
컨테이너 안에서 `check_llm.py`가 통과했으며, login → conversation 생성 → message 전송으로 `accepted` → `status` → `result`까지 받았습니다.
RFP 문서로 답변 품질을 재 보지는 않았습니다(12/30 비교 실험에서 합니다).

## 1. 구성

```
VM에서 직접 실행하는 코드·노트북          Docker Compose의 팀 서버(api 컨테이너)
  (base_url=http://172.17.0.1:8010/v1)       (base_url=http://host.docker.internal:8010/v1)
                    │  OpenAI와 같은 요청 형식 (/v1/chat/completions)  │
                    ▼                                                   ▼
          vLLM 서버 (172.17.0.1:8010, 모델 이름 qwen3.5-9b)   ← 팀 VM의 GPU(L4 24GB)
```

| 항목 | 값 | 이유 |
|---|---|---|
| 주소 | `http://172.17.0.1:8010/v1` | Docker 다리 주소(VM이 Docker 컨테이너들과 이어지는 주소)에 엽니다. VM에서 직접 실행하는 코드와 Docker 컨테이너가 모두 닿고, 인터넷과 다른 VM에서는 닿지 않습니다. 그래서 서버를 한 번 켜 두면 모두가 같이 씁니다. JupyterHub(8000)는 인터넷에 열려 있으므로 같은 방식으로 열지 않습니다. 컨테이너 안에서 부르는 주소는 5장 |
| 포트 | 8010 | 8000은 JupyterHub, 8001은 JupyterHub 내부(proxy API)가 이미 씁니다 |
| 모델 이름 | `qwen3.5-9b` | 요청과 팀 설정의 `[llm] model`에 쓰는 이름(`--served-model-name`) |
| GPU 메모리 | 전체의 80% | 나머지는 임베딩 서버와 다른 작업 몫으로 남깁니다 |
| 최대 길이 | 32,768 토큰 | 질문 + 검색한 자료 + 답을 합친 길이 |
| 동시 요청 수 | 16 | 기본값 256이면 L4에서 시작에 실패합니다(7장) |
| 이미지·영상 입력 | 끔 | Qwen3.5는 이미지도 받는 모델이지만 우리는 글만 씁니다. 끄면 KV 캐시가 2.8GB → 5.5GB로 늘어납니다 |
| 생각 모드 | 기본으로 끔 | Qwen3.5는 답하기 전에 "생각" 글을 길게 쓰는 것이 기본입니다. 속도와 비교 공정성을 위해 끕니다 |
| 도구 호출(tool calling) | 켬 (`--enable-auto-tool-choice --tool-call-parser qwen3_coder`) | 팀 에이전트는 모든 요청에 도구 목록을 붙입니다(`src/agents/nodes.py`의 `bind_tools`). 이 옵션이 없으면 vLLM이 그 요청을 HTTP 400으로 거부합니다. 파서 `qwen3_coder`는 Qwen3.5 모델 카드의 vLLM 예시를 따랐습니다 |

## 2. 처음 한 번: 설치 (`scripts/local_models/setup_vllm.sh`)

JupyterHub 사용자 계정에는 sudo와 Docker 권한이 없으므로 본인 홈 폴더의 가상환경에 설치합니다.
팀이 같이 쓰는 `/opt/jhub-venv`에는 아무것도 설치하지 않습니다.

1. 브라우저에서 팀 JupyterHub(`http://<VM 외부 IP>:8000`)에 로그인하고 **File → New → Terminal**을 엽니다.
   이후 명령은 모두 이 **VM 터미널**에서 실행합니다(프롬프트가 `사용자@VM이름:~$` 모양).
   내 PC의 PowerShell이나 Mac 터미널이 아닙니다. 설치하고 켜는 스크립트(`.sh`)는 리눅스이고 `nvidia-smi`(GPU 명령)가 있는지 먼저 확인하고,
   아니면 아무것도 만들지 않고 안내만 출력한 뒤 멈춥니다(`scripts/local_models/require_vm.sh`).
2. 저장소를 받고(처음 한 번) 설치 스크립트를 실행합니다. 20~30분쯤 걸리므로 tmux 안에서 실행합니다.

   ```bash
   git clone https://github.com/Intermediate-project-team2/team2-rfp-insight.git
   cd team2-rfp-insight
   tmux new -d -s setup 'bash scripts/local_models/setup_vllm.sh > ~/llm-serving-setup.log 2>&1'
   tail -f ~/llm-serving-setup.log    # 진행 상황 보기. Ctrl+C로 보기만 멈춤
   ```

내려받는 양: vLLM과 PyTorch·CUDA 라이브러리 수 GB(설치 후 약 10GB), LLM 약 14GB, 임베딩 모델 약 2.3GB.
LLM만 설치해 둔 사람은 같은 명령을 다시 실행하면 됩니다. 이미 받은 것은 건너뛰고 임베딩 모델만 더 받습니다.
VM 디스크(약 100GB)에 남은 공간을 먼저 `df -h ~`로 확인하세요.

**주의: `PYTHONPATH`.** 팀 JupyterHub 터미널은 `PYTHONPATH`에 공용 환경의 패키지 경로를 넣어 둡니다.
그대로 개인 가상환경을 쓰면 pip가 공용 패키지를 먼저 읽어 설치가 깨집니다.
설치하고 켜는 스크립트는 시작할 때 `unset PYTHONPATH`를 합니다. 직접 명령을 칠 때도 먼저 `unset PYTHONPATH`를 하세요.

## 3. 서버 켜기 (`scripts/local_models/serve_llm.sh`)

```bash
cd team2-rfp-insight
tmux new -d -s llm 'bash scripts/local_models/serve_llm.sh > ~/llm-serving/llm.log 2>&1'
tail -f ~/llm-serving/llm.log      # "Application startup complete"가 나오면 준비 완료
```

켜는 데 3~5분 걸립니다(모델을 GPU에 올리고, 처음에는 GPU용 코드를 컴파일함).
tmux 안에서 켰으므로 터미널이나 브라우저를 닫아도 서버는 계속 돕니다.

| 하고 싶은 것 | 명령 |
|---|---|
| 켜져 있는지 보기 | `tmux ls` (목록에 `llm`이 있으면 켜져 있음), `nvidia-smi` |
| 기록 보기 | `tail -n 50 ~/llm-serving/llm.log` |
| 끄기 | `tmux kill-session -t llm` (GPU 메모리가 비워집니다) |

서버는 Docker 다리 주소 `172.17.0.1`에 열립니다. 이 주소는 Docker가 켜져 있어야 VM에 생기므로,
없으면 스크립트가 "Docker 연결이 끊겨 있습니다"라고 알리고 멈춥니다(7장).
다른 주소가 필요하면 `LLM_HOST`로 바꿀 수 있지만, `0.0.0.0`처럼 모든 주소로 여는 값은 스크립트가 막습니다
(VM 방화벽 설정에 따라 인터넷에서 닿을 수 있고, key 없이 쓰는 서버이기 때문입니다).

**GPU는 팀이 같이 씁니다.** 서버가 켜져 있는 동안 GPU 메모리를 약 18GB 차지합니다.
노트북에서 GPU를 쓰는 작업과 부딪힐 수 있으니, 켜고 끌 때 팀 채팅에 알리고 다 쓰면 끄세요.

**서버가 꺼지는 경우.** JupyterHub를 다시 시작하거나 VM을 다시 켜면, 터미널에서 켠 서버도 함께 꺼집니다
(JupyterHub 사용자 서버가 `jupyterhub.service` 안에서 돌기 때문입니다). 다시 위 명령으로 켜면 됩니다.

## 4. 점검 (`scripts/local_models/check_llm.py`)

VM 터미널에서 실행합니다. 지어낸 질문 하나를 보내 답이 오는지 확인하고, 지어낸 도구 하나를 붙여 보내
모델이 도구를 부르는지도 확인합니다(팀 에이전트가 보내는 요청 모양). RFP 원문은 보내지 않습니다.
표준 라이브러리만 써서 가상환경 없이 실행됩니다.

```bash
python3 -I scripts/local_models/check_llm.py
# OK: qwen3.5-9b 응답 0.7초, 입력 토큰 43, 출력 토큰 15
# 답변: 사업 기간은 계약일이 시작점인 8 개월입니다.
# 도구 호출 OK: 모델이 find_project_period 도구를 불렀습니다(팀 에이전트가 쓰는 요청 형식)
```

기본 주소(`http://172.17.0.1:8010/v1`)로 점검합니다. 주소나 이름을 바꿨으면 `--base-url`, `--model`로 넘깁니다.
Docker 컨테이너 안에서 점검할 때는 `--base-url http://host.docker.internal:8010/v1`을 줍니다.

## 5. 팀 코드에서 부르기

vLLM은 OpenAI와 같은 요청 형식(OpenAI 호환 API)으로 답하므로, `ChatOpenAI`에 주소만 바꿔 주면 됩니다.
`src/llm/client.py`의 `create_llm`(`[llm] provider = "local"`)이 이 방식이고, 서버(`src/main.py`)도 이 함수로 LLM을 만듭니다.
따라서 아래 두 설정만 바꾸면 에이전트가 OpenAI API 대신 로컬 LLM을 부릅니다.

`.env`의 주소는 팀 코드를 **어디서 실행하느냐**에 따라 다릅니다.

| 팀 코드를 실행하는 곳 | `RFP_LOCAL_LLM_BASE_URL` |
|---|---|
| VM에서 Docker 없이 직접(`python -m src ...`, 노트북) | `http://172.17.0.1:8010/v1` |
| VM에서 Docker Compose(`docker compose up`) | `http://host.docker.internal:8010/v1` |

서버는 같은 서버(기본 명령으로 켠 것) 하나이고, 부르는 쪽의 주소만 다릅니다.

**왜 Docker에서는 주소가 다른가.** Compose의 `api`는 컨테이너(VM 안의 작은 독립 공간) 안에서 돕니다.
컨테이너 안에서 `127.0.0.1`은 VM이 아니라 컨테이너 자신이라, VM의 vLLM에 닿지 않습니다(connection refused).
그래서 vLLM을 Docker 다리 주소 `172.17.0.1`(VM이 컨테이너들과 이어지는 주소, 인터넷에서는 닿지 않음)에 열고,
`compose.yaml`의 `extra_hosts`가 컨테이너 안의 이름 `host.docker.internal`을 이 주소로 이어 줍니다.

설정 파일: `configs/01-baseline.toml`은 팀이 같이 쓰는 파일이라 직접 바꾸지 않습니다.
복사본(예: `configs/local.toml`)을 만들어 `[llm]`만 바꾸고, `.env`의 `RFP_CONFIG_FILE`이 그 파일을 가리키게 합니다.

```toml
[llm]
provider = "local"
model = "qwen3.5-9b"   # serve_llm.sh의 --served-model-name과 같아야 함
```

```bash
RFP_CONFIG_FILE=configs/local.toml
```

직접 만들 때는 아래와 같습니다. 로컬 서버는 key를 검사하지 않으므로 진짜 OpenAI key를 넣지 않습니다.

```python
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(base_url="http://172.17.0.1:8010/v1", api_key="EMPTY", model="qwen3.5-9b", temperature=0)
```

생각 모드를 요청 하나에서만 켜려면 `extra_body={"chat_template_kwargs": {"enable_thinking": True}}`를 넘깁니다.
켜면 생각 글은 응답의 `reasoning_content`로 따로 오고(`--reasoning-parser qwen3`), 답이 느려집니다.

**VM 밖(개인 PC)에서 부르려면** 포트를 인터넷에 열지 말고 SSH 터널을 씁니다.
SSH 터널은 내 PC의 포트를 SSH 연결을 통해 VM의 포트로 이어 주는 방법입니다.
VM의 SSH 계정이 있어야 하며, 터널을 연 동안 내 PC의 `http://127.0.0.1:8010/v1`이 VM 서버로 이어집니다.

```bash
ssh -N -L 8010:172.17.0.1:8010 <VM 사용자>@<VM 외부 IP>
```

## 6. 비용과 데이터

- OpenAI API를 쓰지 않으므로 팀 한도($20)는 줄지 않습니다.
- VM은 프로젝트 동안 24시간 켜 두는 조건이라 서버를 켜도 GCP 비용이 따로 늘지 않습니다. 모델과 패키지를 내려받을 때 네트워크 사용량이 생깁니다(약 20GB, 한 번. 임베딩 모델까지 받으면 약 2.3GB 추가).
- RFP 원문은 VM 안에서만 다룹니다. 서버가 Docker 다리 주소(172.17.0.1)에만 열려 있어 VM 밖으로 나가지 않습니다.
- Hugging Face 토큰은 필요 없습니다. 필요해지면 본인이 VM에서 직접 입력하고, 코드·문서·커밋에 넣지 않습니다.

## 7. 문제 해결

| 증상 | 원인과 해결 |
|---|---|
| "오류: 이 스크립트는 팀 GCP VM의 JupyterHub 터미널에서 실행해야 합니다" | 내 PC(Windows Git Bash, Mac)나 GPU가 없는 리눅스에서 실행함. JupyterHub의 **File → New → Terminal**에서 다시 실행 |
| Windows PowerShell에서 "Linux용 Windows 하위 시스템 설치된 배포가 없습니다" | 내 PC의 PowerShell에서 `bash`를 실행함(스크립트는 시작도 안 됨). WSL을 설치하지 말고 VM 터미널에서 실행 |
| `ImportError: cannot import name 'cli' from 'pip._internal...'` | `PYTHONPATH`가 공용 환경을 가리킴. `unset PYTHONPATH` 후 다시 실행 |
| `max_num_seqs (256) exceeds available Mamba cache blocks` | 동시 요청 수가 너무 큼. `serve_llm.sh`는 `--max-num-seqs 16`을 씁니다 |
| `CUDA out of memory` / 시작 실패 | 다른 프로그램이 GPU를 쓰는 중. `nvidia-smi`로 확인하고 팀과 시간을 맞추거나 `LLM_GPU_MEMORY`를 낮춤 |
| `FlashInfer kernels are disabled` 경고 | 무시해도 됩니다. 대신 Triton/FlashAttention 커널을 씁니다 |
| 점검에서 "서버에 연결할 수 없습니다" | 서버가 아직 켜지는 중이거나 꺼짐. `tmux ls`, `tail ~/llm-serving/llm.log` 확인 |
| 점검에서 "모델이 없습니다" | `--model`(또는 `[llm] model`)과 `--served-model-name`이 다름 |
| 점검이나 에이전트에서 HTTP 400 `"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set` | tool calling 옵션 없이 켠 서버(예전 `serve_llm.sh`). 서버를 끄고 최신 `serve_llm.sh`로 다시 켬 |
| 점검에서 "모델이 도구를 부르지 않았습니다" | `--tool-call-parser`가 모델의 도구 호출 형식과 다름. 모델을 바꿨으면 그 모델 카드의 vLLM 예시에 맞춤 |
| Docker Compose로 띄운 서버에서 모든 채팅이 connection refused로 실패 | `RFP_LOCAL_LLM_BASE_URL`이 `127.0.0.1`이나 `172.17.0.1`임. 컨테이너 안에서는 5장 표대로 `http://host.docker.internal:8010/v1`을 씀 |
| VM에서 직접 부를 때 `127.0.0.1:8010` connection refused | 서버는 172.17.0.1에 열려 있음. `http://172.17.0.1:8010/v1`을 씀 |
| 켤 때 "Docker 다리 주소(172.17.0.1)가 없습니다. Docker 연결이 끊겨 있습니다" | Docker가 꺼져 있거나 VM을 다시 켠 뒤 아직 켜지지 않음. Docker를 관리하는 팀원에게 알리고, Docker가 켜진 뒤 다시 실행 |
| 임베딩 서버를 켤 때 "임베딩 모델(...)이 없거나 받다가 멈췄습니다" | LLM만 설치했거나 다운로드가 끊긴 상태. `bash scripts/local_models/setup_vllm.sh`를 다시 실행하면 임베딩 모델만 더 받음 |
| 임베딩 점검에서 "벡터가 뜻을 담지 못합니다" | 접속은 되지만 벡터가 엉뚱함. `EMBEDDING_MODEL`을 바꿨는지, 최신 `serve_embedding.sh`로 켰는지 확인 |
| 로컬 임베딩으로 바꾼 뒤 오류는 없는데 검색 결과가 엉뚱함 | 8장의 "부르는 쪽이 지킬 것 2가지"를 확인. 점검(`check_embedding.py`)이 통과해도 부르는 코드가 규칙을 어기면 생김 |

## 8. 임베딩 서버

임베딩은 글을 숫자 목록(벡터)으로 바꾸는 일입니다. 뜻이 비슷한 글은 벡터도 가까워서, 질문과 가까운 문서 조각을 찾을 때 씁니다.
LLM 서버와 따로 켜고 끄며, 둘을 함께 켤 수 있습니다.

| 항목 | 값 | 이유 |
|---|---|---|
| 모델 | `telepix/PIXIE-Rune-v1.5` | 팀이 정한 로컬 임베딩 모델. Apache-2.0이고 Hugging Face 토큰이 필요 없습니다 |
| 주소 | `http://172.17.0.1:8011/v1` | LLM 서버와 같은 Docker 다리 주소이고 포트만 다릅니다(LLM 8010) |
| 모델 이름 | `pixie-rune-v1.5` | 요청의 `model`에 쓰는 이름 |
| 벡터 길이 | 1024 | `text-embedding-3-small`(1536)과 다릅니다. OpenAI로 만든 색인에는 쓸 수 없고 문서를 다시 색인해야 합니다 |
| 최대 길이 | 글 하나에 6,144 토큰 | 모델이 정한 값입니다. 넘으면 잘라 주지 않고 HTTP 400 오류를 돌려줍니다 |
| GPU 메모리 | 전체의 10% | LLM 서버(80%)와 함께 켜도 약 3GB가 남습니다 |

**2026-12-22 팀 VM에서 확인한 것**: 모델 다운로드 약 30초, 서버를 켜는 데 약 1분 30초. GPU 메모리는 약 1.7GB를 쓰고,
LLM 서버와 함께 켜면 23GB 중 약 19.5GB를 씁니다. 두 서버에 동시에 요청해도 `check_llm.py`와 `check_embedding.py`가 모두 통과했습니다.
지어낸 글 64개를 한 번에 보냈을 때 글 하나가 약 560토큰이면 0.7초, 약 4,200토큰이면 8.6초 걸렸습니다.
Docker Compose의 컨테이너 안에서 부르는 것은 아직 확인하지 않았습니다.

팀의 검색 코드(`src/embeddings/openai_embeddings.py`)는 설정 파일의 `[embedding]`을 `provider = "local"`, `model = "pixie-rune-v1.5"`로 바꾸고
`.env`의 `RFP_LOCAL_EMBEDDING_BASE_URL`에 주소를 넣으면 이 서버를 부릅니다. 기본 설정(`configs/01-baseline.toml`)은 OpenAI 임베딩을 씁니다.
다만 이 코드에는 아래 "부르는 쪽이 지킬 것"의 2번(질문 앞의 `query: `)이 아직 없습니다. PIXIE로 검색 성능을 비교하기 전에 추가해야 합니다.

### 켜기와 끄기 (`scripts/local_models/serve_embedding.sh`)

VM 터미널에서 실행합니다. 설치(2장)를 먼저 해 두어야 합니다. GPU를 같이 쓰므로 켜고 끌 때 팀 채팅에 알립니다.

```bash
cd team2-rfp-insight
tmux new -d -s embedding 'bash scripts/local_models/serve_embedding.sh > ~/llm-serving/embedding.log 2>&1'
tail -f ~/llm-serving/embedding.log    # "Application startup complete"가 나오면 준비 완료
```

끄기: `tmux kill-session -t embedding`. LLM 서버(`llm`)는 그대로 켜져 있습니다.
주소, 포트, GPU 비율은 `EMBEDDING_HOST`, `EMBEDDING_PORT`, `EMBEDDING_GPU_MEMORY`로 바꿉니다. `LLM_`으로 시작하는 값은 이 서버에 영향을 주지 않습니다.

### 점검 (`scripts/local_models/check_embedding.py`)

지어낸 문장 3개(질문, 관련 있는 문장, 관련 없는 문장)를 보내 벡터가 정상인지, 질문이 관련 있는 문장과 더 가까운지 봅니다.
RFP 원문은 보내지 않습니다.

```bash
# VM 터미널에서
python3 -I scripts/local_models/check_embedding.py

# Docker Compose의 api 컨테이너 안에서(Docker 권한이 있는 계정). 컨테이너에는 scripts/가 없어서 파일 내용을 넣어 실행한다
docker compose exec -T api python - --base-url http://host.docker.internal:8011/v1 < scripts/local_models/check_embedding.py
```

성공하면 이렇게 나옵니다.

```text
OK: pixie-rune-v1.5 응답 0.0초, 벡터 길이 1024
비슷한 문장 0.88 > 다른 문장 -0.02
```

### 부르는 쪽이 지킬 것 2가지

어기면 **오류 없이 검색 결과만 나빠지므로** 꼭 지켜야 합니다.

1. **글을 그대로 보냅니다: `check_embedding_ctx_length=False`.** `OpenAIEmbeddings`는 기본으로 글을 OpenAI 방식의 토큰 번호로 바꿔 보냅니다. PIXIE는 같은 번호를 다른 글자로 읽으므로, 전혀 다른 글의 벡터가 나옵니다.
2. **질문에만 앞에 `query: `를 붙입니다.** 모델의 설정 파일(`config_sentence_transformers.json`)에 정해진 규칙입니다. 문서에는 붙이지 않습니다.

```python
from langchain_openai import OpenAIEmbeddings


class PixieEmbeddings(OpenAIEmbeddings):
    """질문에만 "query: "를 붙인다. Chroma는 질문에 embed_query, 문서에 embed_documents를 부른다."""

    def embed_query(self, text, **kwargs):
        return super().embed_query("query: " + text, **kwargs)

    # 비동기 함수는 위의 embed_query를 거치지 않으므로 여기서도 붙인다
    async def aembed_query(self, text, **kwargs):
        return await super().aembed_query("query: " + text, **kwargs)


embeddings = PixieEmbeddings(
    base_url="http://172.17.0.1:8011/v1",  # Docker Compose의 컨테이너 안에서는 http://host.docker.internal:8011/v1
    api_key="EMPTY",                       # 로컬 서버는 key를 검사하지 않는다. 진짜 OpenAI key를 넣지 않는다
    model="pixie-rune-v1.5",
    check_embedding_ctx_length=False,      # 글을 토큰 번호로 바꾸지 않고 그대로 보낸다
)
```
