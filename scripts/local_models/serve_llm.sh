#!/usr/bin/env bash
# 로컬 LLM 서버(vLLM)를 켠다. 먼저 setup_vllm.sh를 한 번 실행해 두어야 한다. 사용법은 docs/local-models.md.
#
# 터미널을 닫아도 서버가 계속 돌게 하려면 tmux 안에서 실행한다.
#   tmux new -d -s llm 'bash scripts/local_models/serve_llm.sh > ~/llm-serving/llm.log 2>&1'
#
# 서버는 OpenAI와 같은 요청 형식(OpenAI 호환 API)으로 답한다.
#   주소: http://172.17.0.1:8010/v1   모델 이름: qwen3.5-9b
# 172.17.0.1은 Docker 다리 주소(VM이 Docker 컨테이너들과 이어지는 주소)다. VM에서 직접 실행하는 코드·노트북과
# Docker Compose로 띄운 팀 서버(컨테이너 안에서는 http://host.docker.internal:8010/v1)가 모두 닿고,
# 인터넷이나 다른 VM에서는 닿지 않는다. 서버를 한 번 켜 두면 모두가 같이 쓴다(docs/local-models.md).
set -euo pipefail

# 팀 VM이 아니면(내 PC의 Windows·Mac 등) 안내만 하고 멈춘다(setup_vllm.sh와 같음)
SCRIPT_DIR="${BASH_SOURCE[0]%/*}"
[ "$SCRIPT_DIR" = "${BASH_SOURCE[0]}" ] && SCRIPT_DIR="."
source "$SCRIPT_DIR/require_vm.sh"
require_team_vm

# JupyterHub 터미널이 넣어 둔 공용 환경 경로를 지운다(setup_vllm.sh와 같은 이유)
unset PYTHONPATH
export HF_HUB_DISABLE_TELEMETRY=1
# 이미 받은 모델 파일만 쓴다. 켤 때마다 Hugging Face에 묻지 않는다
export HF_HUB_OFFLINE=1

# 바꾸고 싶으면 실행할 때 앞에 적는다. 예: LLM_PORT=8020 bash serve_llm.sh
LLM_MODEL="${LLM_MODEL:-RedHatAI/Qwen3.5-9B-FP8-dynamic}"
LLM_SERVED_NAME="${LLM_SERVED_NAME:-qwen3.5-9b}"   # 팀 설정 [llm] model에 이 이름을 적는다
LLM_PORT="${LLM_PORT:-8010}"                       # 8000은 JupyterHub, 8001은 JupyterHub 내부에서 쓴다
# 서버를 열 주소. 기본 172.17.0.1(Docker 다리)은 VM 안과 VM의 컨테이너에서만 닿는다
LLM_HOST="${LLM_HOST-172.17.0.1}"
case "$LLM_HOST" in
    ""|0.0.0.0|::|"*")
        # 모든 주소로 열면 VM 방화벽 설정에 따라 인터넷에서 닿을 수 있다. key 없이 쓰는 서버라 누구나 GPU를 쓰게 된다
        echo "오류: LLM_HOST='$LLM_HOST'는 모든 주소로 서버를 엽니다. 기본값(172.17.0.1)을 쓰세요." >&2
        exit 1
        ;;
esac
# 그 주소가 지금 이 VM에 있는지 확인한다. 172.17.0.1은 Docker가 켜져 있어야 생기는 주소라서,
# Docker가 꺼져 있으면 vLLM이 모델을 다 읽은 뒤 알아보기 어려운 오류로 멈춘다. 그 전에 알린다
VM_ADDRESSES="$(ip -4 -o addr show 2>/dev/null || true)"
if [[ "$VM_ADDRESSES" != *"inet $LLM_HOST/"* ]]; then
    if [ "$LLM_HOST" = "172.17.0.1" ]; then
        echo "오류: 이 VM에 Docker 다리 주소(172.17.0.1)가 없습니다. Docker 연결이 끊겨 있습니다." >&2
    else
        echo "오류: 이 VM에 LLM_HOST 주소($LLM_HOST)가 없습니다." >&2
    fi
    exit 1
fi
# GPU(L4 24GB) 메모리 중 이 서버가 쓸 비율. 나머지는 임베딩 서버와 다른 작업 몫으로 남긴다
LLM_GPU_MEMORY="${LLM_GPU_MEMORY:-0.80}"
# 한 번에 다룰 수 있는 토큰 수(질문 + 자료 + 답). 길수록 GPU 메모리를 더 쓴다
LLM_MAX_LEN="${LLM_MAX_LEN:-32768}"
# 동시에 처리하는 요청 수. 기본값(256)이면 L4에서 "Mamba cache blocks" 부족으로 시작에 실패한다.
# 팀이 같이 써도 동시 요청은 많지 않으므로 16이면 충분하다
LLM_MAX_SEQS="${LLM_MAX_SEQS:-16}"
SERVING_DIR="${SERVING_DIR:-$HOME/llm-serving}"

exec "$SERVING_DIR/.venv/bin/vllm" serve "$LLM_MODEL" \
    --host "$LLM_HOST" \
    --port "$LLM_PORT" \
    --served-model-name "$LLM_SERVED_NAME" \
    --gpu-memory-utilization "$LLM_GPU_MEMORY" \
    --max-model-len "$LLM_MAX_LEN" \
    --max-num-seqs "$LLM_MAX_SEQS" \
    --limit-mm-per-prompt '{"image": 0, "video": 0}' \
    --reasoning-parser qwen3 \
    --default-chat-template-kwargs '{"enable_thinking": false}' \
    --enable-auto-tool-choice \
    --tool-call-parser qwen3_coder
# --limit-mm-per-prompt: Qwen3.5는 이미지·영상도 받는 모델이지만 우리는 글만 쓴다. 0으로 막아 그 몫의 메모리를 아낀다
# --reasoning-parser: 모델이 "생각" 글을 쓰면 답과 따로 나눠 준다
# --default-chat-template-kwargs: Qwen3.5는 기본으로 답 전에 생각 글을 길게 쓰므로 기본값을 끈다.
#   요청마다 chat_template_kwargs로 다시 켤 수 있다
# --enable-auto-tool-choice, --tool-call-parser: 도구 호출(tool calling)을 켠다. 팀 에이전트는 모든 요청에
#   도구 목록을 붙이는데(src/agents/nodes.py의 bind_tools), 이 옵션이 없으면 vLLM이 그 요청을 HTTP 400으로 거부한다.
#   qwen3_coder는 Qwen3.5 모델 카드의 vLLM 예시에 적힌 파서(모델이 쓴 도구 호출 글을 OpenAI 형식으로 바꿔 줌)
