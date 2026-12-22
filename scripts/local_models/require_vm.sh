# 로컬 모델 스크립트들이 같이 쓰는 확인 함수. 다른 스크립트가 맨 앞에서 불러 쓴다(source).
# 혼자 실행하는 파일이 아니다. 문제가 있으면 안내를 출력하고 스크립트를 멈춘다(exit 1).
#
#   require_team_vm                    팀 GCP VM에서 실행하는지 확인한다(설치, 서버 켜기 모두)
#   require_vm_address 변수이름 주소   서버를 열어도 되는 주소인지 확인한다(서버 켜기)
#
# 외부 명령은 uname과 ip만 쓴다(테스트에서 가짜로 바꿔 확인한다).

# 확인하는 것
#   1. 리눅스인가: 내 PC(Windows, Mac)에서 실행하면 Mac은 빈 폴더만 만들고 python3.12가 없다는
#      알기 어려운 오류로 멈춘다. 그 전에 무엇을 해야 하는지 한 줄로 알려 주고 멈춘다.
#   2. GPU 명령(nvidia-smi)이 있는가: GPU가 없는 리눅스에서는 vLLM 서버를 띄울 수 없다.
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

# 쓰는 법: require_vm_address LLM_HOST "$LLM_HOST"
# 첫 번째 값은 안내에 적을 변수 이름이다. 어느 서버의 설정을 고쳐야 하는지 알려 준다.
require_vm_address() {
    local name="$1" host="$2" vm_addresses

    # 1. 모든 주소로 여는 값은 막는다
    case "$host" in
        ""|0.0.0.0|::|"*")
            # 모든 주소로 열면 VM 방화벽 설정에 따라 인터넷에서 닿을 수 있다. key 없이 쓰는 서버라 누구나 GPU를 쓰게 된다
            echo "오류: $name='$host'는 모든 주소로 서버를 엽니다. 기본값(172.17.0.1)을 쓰세요." >&2
            exit 1
            ;;
    esac

    # 2. 그 주소가 지금 이 VM에 있는지 확인한다. 172.17.0.1은 Docker가 켜져 있어야 생기는 주소라서,
    #    Docker가 꺼져 있으면 vLLM이 모델을 다 읽은 뒤 알아보기 어려운 오류로 멈춘다. 그 전에 알린다
    vm_addresses="$(ip -4 -o addr show 2>/dev/null || true)"
    if [[ "$vm_addresses" != *"inet $host/"* ]]; then
        if [ "$host" = "172.17.0.1" ]; then
            echo "오류: 이 VM에 Docker 다리 주소(172.17.0.1)가 없습니다. Docker 연결이 끊겨 있습니다." >&2
        else
            echo "오류: 이 VM에 $name 주소($host)가 없습니다." >&2
        fi
        exit 1
    fi
}
