# 로컬 모델 스크립트가 "팀 GCP VM"에서 실행되는지 확인한다.
# setup_vllm.sh, serve_llm.sh가 맨 앞에서 불러 쓴다(source). 혼자 실행하는 파일이 아니다.
#
# 확인하는 것
#   1. 리눅스인가: 내 PC(Windows, Mac)에서 실행하면 Mac은 빈 폴더만 만들고 python3.12가 없다는
#      알기 어려운 오류로 멈춘다. 그 전에 무엇을 해야 하는지 한 줄로 알려 주고 멈춘다.
#   2. GPU 명령(nvidia-smi)이 있는가: GPU가 없는 리눅스에서는 vLLM 서버를 띄울 수 없다.
#
# 외부 명령은 uname 하나만 쓴다(테스트에서 가짜로 바꿔 확인한다).

require_team_vm() {
    local os_name
    os_name="$(uname -s)"

    if [ "$os_name" != "Linux" ]; then
        echo "오류: 이 스크립트는 팀 GCP VM의 JupyterHub 터미널에서 실행해야 합니다." >&2
        echo "  지금 컴퓨터는 $os_name 입니다(내 PC가 아니라 VM이어야 합니다)." >&2
        echo "  JupyterHub에 로그인 → File → New → Terminal을 연 뒤 다시 실행하세요. 사용법: docs/local-models.md" >&2
        exit 1
    fi

    if ! command -v nvidia-smi > /dev/null 2>&1; then
        echo "오류: 이 스크립트는 팀 GCP VM의 JupyterHub 터미널에서 실행해야 합니다." >&2
        echo "  리눅스이지만 GPU 명령(nvidia-smi)이 없습니다. GPU가 있는 팀 VM이 맞는지 확인하세요." >&2
        echo "  JupyterHub에 로그인 → File → New → Terminal을 연 뒤 다시 실행하세요. 사용법: docs/local-models.md" >&2
        exit 1
    fi
}
