#!/usr/bin/env bash
# 로컬 임베딩 서버(vLLM)를 켠다. 먼저 setup_vllm.sh를 한 번 실행해 두어야 한다. 사용법은 docs/local-models.md.
# 임베딩은 글을 숫자 목록(벡터)으로 바꾸는 일이다. 질문과 뜻이 가까운 문서 조각을 찾을 때 쓴다.
#
# 터미널을 닫아도 서버가 계속 돌게 하려면 tmux 안에서 실행한다.
#   tmux new -d -s embedding 'bash scripts/local_models/serve_embedding.sh > ~/llm-serving/embedding.log 2>&1'
#
# 서버는 OpenAI와 같은 요청 형식(OpenAI 호환 API)으로 답한다. LLM 서버(serve_llm.sh)와 따로 켜고 끈다.
#   주소: http://172.17.0.1:8011/v1   모델 이름: pixie-rune-v1.5
#   Docker Compose로 띄운 팀 서버(컨테이너) 안에서는 http://host.docker.internal:8011/v1
#
# 부르는 쪽이 지킬 것 2가지. 어기면 오류 없이 검색 결과만 나빠진다(이유는 docs/local-models.md).
#   1. 글을 그대로 보낸다. OpenAIEmbeddings에는 check_embedding_ctx_length=False를 준다.
#   2. 질문에만 앞에 "query: "를 붙인다. 문서에는 붙이지 않는다.
set -euo pipefail

# 팀 VM이 아니면(내 PC의 Windows·Mac 등) 안내만 하고 멈춘다(serve_llm.sh와 같음)
SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[ "$SCRIPT_DIR" = "${BASH_SOURCE[0]}" ] && SCRIPT_DIR="."
source "$SCRIPT_DIR/require_vm.sh"
require_team_vm

# JupyterHub 터미널이 넣어 둔 공용 환경 경로를 지운다(setup_vllm.sh와 같은 이유)
unset PYTHONPATH
export HF_HUB_DISABLE_TELEMETRY=1
# 이미 받은 모델 파일만 쓴다. 켤 때마다 Hugging Face에 묻지 않는다
export HF_HUB_OFFLINE=1

# 바꾸고 싶으면 실행할 때 앞에 적는다. 예: EMBEDDING_PORT=8021 bash serve_embedding.sh
EMBEDDING_MODEL="${EMBEDDING_MODEL:-telepix/PIXIE-Rune-v1.5}"          # 팀이 정한 로컬 임베딩 모델
EMBEDDING_SERVED_NAME="${EMBEDDING_SERVED_NAME:-pixie-rune-v1.5}"      # 요청의 model에 적는 이름
EMBEDDING_PORT="${EMBEDDING_PORT:-8011}"                               # LLM 서버는 8010
# 서버를 열 주소. 기본 172.17.0.1(Docker 다리)은 VM 안과 VM의 컨테이너에서만 닿는다
EMBEDDING_HOST="${EMBEDDING_HOST-172.17.0.1}"
# 모든 주소로 여는 값(0.0.0.0 등)이거나 이 VM에 없는 주소면(예: Docker가 꺼짐) 안내하고 멈춘다(require_vm.sh)
require_vm_address EMBEDDING_HOST "$EMBEDDING_HOST"
# GPU(L4 24GB) 메모리 중 이 서버가 쓸 비율. LLM 서버가 0.80을 쓰므로 둘을 더해도 여유가 남게 한다
EMBEDDING_GPU_MEMORY="${EMBEDDING_GPU_MEMORY:-0.10}"
SERVING_DIR="${SERVING_DIR:-$HOME/llm-serving}"

# 모델을 끝까지 받았는지 본다. 받다가 끊기면 폴더와 작은 파일만 남으므로, 폴더가 있는지만 보지 않고
# 설정 파일(config.json)과 가장 큰 가중치 파일(*.safetensors 또는 pytorch_model*.bin)이 함께 있는지 확인한다.
# .bin을 모두 가중치로 보면 안 된다. PIXIE에는 학습 설정을 담은 작은 training_args.bin도 있다
has_model_files() {
    local folder weights
    for folder in "$1"/*/; do                      # snapshots 안의 버전별 폴더
        [ -e "${folder}config.json" ] || continue
        for weights in "$folder"*.safetensors "$folder"pytorch_model*.bin; do
            [ -e "$weights" ] && return 0
        done
    done
    return 1
}

# LLM만 설치한 사람은 임베딩 모델이 없다. 그대로 켜면 vLLM이 알아보기 어려운 오류로 멈추므로 먼저 알린다.
# EMBEDDING_MODEL이 폴더 경로(/로 시작)면 확인하지 않는다
if [[ "$EMBEDDING_MODEL" != /* ]]; then
    # Hugging Face가 모델을 두는 폴더. huggingface_hub와 같은 순서로 설정을 본다
    HF_HOME_DIR="${HF_HOME:-${XDG_CACHE_HOME:-$HOME/.cache}/huggingface}"
    HF_HUB_DIR="${HF_HUB_CACHE:-${HUGGINGFACE_HUB_CACHE:-$HF_HOME_DIR/hub}}"
    # 모델 이름의 /는 폴더 이름에서 --로 바뀐다
    if ! has_model_files "$HF_HUB_DIR/models--${EMBEDDING_MODEL//\//--}/snapshots"; then
        echo "오류: 임베딩 모델($EMBEDDING_MODEL)이 없거나 받다가 멈췄습니다(찾은 곳: $HF_HUB_DIR)." >&2
        echo "  먼저 실행하세요: bash scripts/local_models/setup_vllm.sh (이미 받은 파일은 다시 받지 않습니다)" >&2
        exit 1
    fi
fi

exec "$SERVING_DIR/.venv/bin/vllm" serve "$EMBEDDING_MODEL" \
    --runner pooling \
    --host "$EMBEDDING_HOST" \
    --port "$EMBEDDING_PORT" \
    --served-model-name "$EMBEDDING_SERVED_NAME" \
    --gpu-memory-utilization "$EMBEDDING_GPU_MEMORY"
# --runner pooling: 글을 이어 쓰는 모델이 아니라 벡터를 만드는 모델로 켠다
# 벡터를 만드는 방식(첫 토큰 사용, 길이를 1로 맞추기)과 최대 길이(6,144토큰)는 vLLM이 모델 파일에서 읽으므로 적지 않는다
