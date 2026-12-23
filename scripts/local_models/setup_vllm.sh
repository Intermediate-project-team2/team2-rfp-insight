#!/usr/bin/env bash
# 팀 GCP VM에서 로컬 모델 서버(vLLM)를 쓸 준비를 한다. LLM과 임베딩 모델을 함께 준비한다. 사용법은 docs/local-models.md.
#
# 하는 일
#   1. 개인 가상환경(~/llm-serving/.venv)을 만들고 vLLM을 설치한다.
#   2. Hugging Face에서 모델 파일 2개(LLM, 임베딩)를 내려받아 ~/.cache/huggingface에 둔다.
#
# sudo가 필요 없다. 팀이 같이 쓰는 /opt/jhub-venv에는 아무것도 설치하지 않는다.
# 다시 실행해도 된다(이미 설치·다운로드된 것은 건너뛴다). LLM만 받아 둔 사람은 다시 실행하면 임베딩 모델만 더 받는다.
#
# 내려받는 양: vLLM과 PyTorch·CUDA 라이브러리 수 GB, LLM 약 14GB, 임베딩 모델 약 2.3GB.
set -euo pipefail

# 팀 VM이 아니면(내 PC의 Windows·Mac 등) 아무것도 만들지 않고 안내만 하고 멈춘다
SCRIPT_DIR="${BASH_SOURCE[0]%/*}"                          # 이 파일이 있는 폴더
[ "$SCRIPT_DIR" = "${BASH_SOURCE[0]}" ] && SCRIPT_DIR="."   # 폴더 없이 파일 이름만으로 실행한 경우
source "$SCRIPT_DIR/require_vm.sh"
require_team_vm

# JupyterHub 터미널은 PYTHONPATH에 공용 환경(/opt/jhub-venv)의 패키지 경로를 넣어 둔다.
# 그대로 두면 개인 가상환경의 pip가 공용 패키지를 먼저 읽어서 설치가 깨지므로 지운다.
unset PYTHONPATH
# 내려받기 사용 통계를 Hugging Face로 보내지 않는다
export HF_HUB_DISABLE_TELEMETRY=1

# 바꾸고 싶으면 실행할 때 앞에 적는다. 예: LLM_MODEL=다른/모델 bash setup_vllm.sh
VLLM_VERSION="${VLLM_VERSION:-0.35.0}"                     # 팀 VM에서 확인한 버전으로 고정
LLM_MODEL="${LLM_MODEL:-RedHatAI/Qwen3.5-9B-FP8-dynamic}"  # Qwen3.5-9B를 FP8로 줄인 공개 모델
EMBEDDING_MODEL="${EMBEDDING_MODEL:-telepix/PIXIE-Rune-v1.5}"  # 팀이 정한 로컬 임베딩 모델. serve_embedding.sh와 같아야 한다
SERVING_DIR="${SERVING_DIR:-$HOME/llm-serving}"

mkdir -p "$SERVING_DIR"
cd "$SERVING_DIR"

# 1. 개인 가상환경. 시스템 Python(/usr/bin/python3.12)으로 만든다.
#    터미널의 python3는 공용 환경(/opt/jhub-venv)을 가리키므로 쓰지 않는다.
if [ ! -x .venv/bin/python ]; then
    /usr/bin/python3.12 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install "vllm==${VLLM_VERSION}"

# 2. 모델 파일을 하나씩 내려받는다. 둘 다 공개 모델이라 Hugging Face 토큰이 필요 없다.
#    이미 받은 파일은 다시 받지 않는다.
.venv/bin/python - "$LLM_MODEL" "$EMBEDDING_MODEL" <<'PY'
import sys

from huggingface_hub import snapshot_download

for name in sys.argv[1:]:
    print("모델 파일 위치:", snapshot_download(name))
PY

echo "준비 끝. 서버 켜기:"
echo "  LLM     bash scripts/local_models/serve_llm.sh"
echo "  임베딩  bash scripts/local_models/serve_embedding.sh"
