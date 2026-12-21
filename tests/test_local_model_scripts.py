"""로컬 모델 셸 스크립트(scripts/local_models/*.sh)의 "팀 VM에서만 실행" 확인 테스트.

실제로 vLLM을 설치하거나 모델을 내려받지 않는다.
- 컴퓨터 종류(uname)와 GPU 명령(nvidia-smi)은 bash 함수로 가짜를 만들어 바꾼다.
- PATH를 없는 폴더로 바꿔서, 확인이 빠지더라도 mkdir·pip 같은 실제 명령이 돌지 않게 한다.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts" / "local_models"
GUARD = SCRIPTS / "require_vm.sh"
NO_COMMANDS = "/no-such-dir"  # 여기에는 아무 명령도 없다


def find_bash():
    """bash 실행 파일을 찾는다. Windows에서는 Git에 들어 있는 Git Bash를 쓴다.

    Windows의 bash.exe(System32)는 WSL을 부르는 프로그램이라 WSL이 없으면 돌지 않는다.
    """
    if sys.platform == "win32":
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        git_bash = program_files / "Git" / "bin" / "bash.exe"
        return str(git_bash) if git_bash.exists() else None
    return shutil.which("bash")


BASH = find_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="bash가 없어 셸 스크립트를 실행할 수 없다")


def fake_computer(os_name, has_gpu):
    """가짜 uname과 (has_gpu이면) 가짜 nvidia-smi를 만드는 bash 코드."""
    code = f"uname() {{ echo {os_name}; }}\n"
    if has_gpu:
        code += "nvidia-smi() { :; }\n"
    return code


def run_bash(code, env=None):
    return subprocess.run(
        [BASH, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=30,
    )


def run_guard(os_name, has_gpu):
    """require_vm.sh를 불러 require_team_vm을 실행한다. 통과하면 PASSED를 찍는다."""
    code = (
        f"PATH={NO_COMMANDS}\n"
        + fake_computer(os_name, has_gpu)
        + f'source "{GUARD.as_posix()}"\n'
        + "require_team_vm\n"
        + "echo PASSED\n"
    )
    return run_bash(code)


def test_mac_is_refused_with_a_hint():
    result = run_guard("Darwin", has_gpu=False)

    assert result.returncode == 1
    assert "PASSED" not in result.stdout
    assert "팀 GCP VM" in result.stderr
    assert "Darwin" in result.stderr
    assert "File → New → Terminal" in result.stderr


def test_linux_without_gpu_is_refused():
    result = run_guard("Linux", has_gpu=False)

    assert result.returncode == 1
    assert "PASSED" not in result.stdout
    assert "nvidia-smi" in result.stderr


def test_team_vm_passes_silently():
    result = run_guard("Linux", has_gpu=True)

    assert result.returncode == 0
    assert result.stdout.strip() == "PASSED"
    assert result.stderr == ""


@pytest.mark.parametrize(
    ("script", "first_action"),
    [("setup_vllm.sh", "mkdir -p"), ("serve_llm.sh", "exec ")],
)
def test_scripts_check_the_vm_before_doing_anything(script, first_action):
    lines = (SCRIPTS / script).read_text(encoding="utf-8").splitlines()
    code = [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]

    guard_at = code.index("require_team_vm")
    action_at = next(i for i, line in enumerate(code) if line.startswith(first_action))
    assert any("require_vm.sh" in line for line in code[:guard_at])
    assert guard_at < action_at


def test_setup_on_a_laptop_stops_before_making_folders(tmp_path):
    serving_dir = tmp_path / "llm-serving"
    env = dict(os.environ, PATH=NO_COMMANDS, HOME=str(tmp_path), SERVING_DIR=str(serving_dir))
    code = (
        fake_computer("Darwin", has_gpu=False)
        + "export -f uname\n"
        + f'bash "{(SCRIPTS / "setup_vllm.sh").as_posix()}"\n'
    )
    # 위의 bash는 PATH가 비어 있어도 찾을 수 있게 절대 경로로 바꾼다
    code = code.replace('bash "', f'"{Path(BASH).as_posix()}" "', 1)

    result = run_bash(code, env=env)

    assert result.returncode == 1
    assert "팀 GCP VM" in result.stderr
    assert not serving_dir.exists()


# --- serve_llm.sh가 vllm에 넘기는 옵션 (PR #25 동욱 님 리뷰) ---

def fake_addresses(has_docker):
    """VM에 있는 주소를 보여 주는 가짜 ip 명령. has_docker이면 Docker 다리(docker0, 172.17.0.1)가 있다."""
    lines = ["1: lo    inet 127.0.0.1/8 scope host lo", "2: ens4    inet 10.128.0.37/32 scope global ens4"]
    if has_docker:
        lines.append("3: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0")
    body = "".join(f"echo '{line}'; " for line in lines)
    return f"ip() {{ {body}}}\n"


def run_serve(tmp_path, has_docker=True, **env_vars):
    """가짜 팀 VM에서 serve_llm.sh를 실행한다. vllm 자리에는 받은 옵션을 한 줄씩 찍는 가짜를 둔다."""
    serving_dir = tmp_path / "llm-serving"
    fake_vllm = serving_dir / ".venv" / "bin" / "vllm"
    fake_vllm.parent.mkdir(parents=True)
    fake_vllm.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n', encoding="utf-8", newline="\n")
    fake_vllm.chmod(0o755)
    env = dict(os.environ, PATH=NO_COMMANDS, HOME=str(tmp_path), SERVING_DIR=serving_dir.as_posix(), **env_vars)
    code = (
        fake_computer("Linux", has_gpu=True)
        + fake_addresses(has_docker)
        + "export -f uname nvidia-smi ip\n"
        + f'"{Path(BASH).as_posix()}" "{(SCRIPTS / "serve_llm.sh").as_posix()}"\n'
    )
    return run_bash(code, env=env)


def option_value(args, name):
    return args[args.index(name) + 1]


def test_serve_turns_on_tool_calling(tmp_path):
    # 팀 에이전트는 모든 요청에 도구 목록을 붙인다. 이 두 옵션이 없으면 vLLM이 요청을 400으로 거부한다
    result = run_serve(tmp_path)
    assert result.returncode == 0, result.stderr
    args = result.stdout.splitlines()
    assert "--enable-auto-tool-choice" in args
    assert option_value(args, "--tool-call-parser") == "qwen3_coder"  # Qwen3.5 모델 카드의 vLLM 예시


def test_serve_listens_on_docker_bridge_by_default(tmp_path):
    # 기본은 Docker 다리 주소(PR #25 raewoo0908 님 리뷰). Docker Compose의 컨테이너와
    # VM에서 직접 실행하는 코드·노트북이 모두 닿으므로, 용도에 따라 주소를 바꿔 다시 켤 필요가 없다
    result = run_serve(tmp_path)
    assert result.returncode == 0, result.stderr
    assert option_value(result.stdout.splitlines(), "--host") == "172.17.0.1"


def test_serve_host_can_still_be_chosen(tmp_path):
    # LLM_HOST로 다른 주소를 고를 수 있다. 127.0.0.1은 Docker가 없어도 늘 있다
    args = run_serve(tmp_path, has_docker=False, LLM_HOST="127.0.0.1").stdout.splitlines()
    assert option_value(args, "--host") == "127.0.0.1"


def test_serve_stops_when_docker_is_disconnected(tmp_path):
    # 172.17.0.1은 Docker가 만드는 주소다. Docker가 꺼져 있으면 이 주소가 없어 vLLM이 알아보기 어려운 오류로 멈추므로,
    # 켜기 전에 확인해서 "Docker 연결이 끊겨 있다"고만 알린다(다른 주소로 켜라고 안내하지 않는다)
    result = run_serve(tmp_path, has_docker=False)
    assert result.returncode == 1
    assert "Docker" in result.stderr and "172.17.0.1" in result.stderr
    assert "127.0.0.1" not in result.stderr
    assert "--host" not in result.stdout  # vllm을 실행하지 않았다


@pytest.mark.parametrize("host", ["0.0.0.0", "::", ""])
def test_serve_refuses_to_open_on_every_address(tmp_path, host):
    # 모든 주소로 열면 VM 방화벽 설정에 따라 인터넷에서 닿을 수 있다. key 없이 쓰는 서버이므로 막는다
    result = run_serve(tmp_path, LLM_HOST=host)
    assert result.returncode == 1
    assert "LLM_HOST" in result.stderr and "--host" not in result.stdout
