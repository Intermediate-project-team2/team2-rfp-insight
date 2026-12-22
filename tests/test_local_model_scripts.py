"""로컬 모델 셸 스크립트(scripts/local_models/*.sh)의 "팀 VM에서만 실행" 확인 테스트.

실제로 vLLM을 설치하거나 모델을 내려받지 않는다.
- 컴퓨터 종류(uname)와 GPU 명령(nvidia-smi)은 bash 함수로 가짜를 만들어 바꾼다.
- PATH를 없는 폴더로 바꿔서, 확인이 빠지더라도 mkdir·pip 같은 실제 명령이 돌지 않게 한다.
"""

import os
from pathlib import Path
import re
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
    [("setup_vllm.sh", "mkdir -p"), ("serve_llm.sh", "exec "), ("serve_embedding.sh", "exec ")],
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


# --- 서버를 열 주소 확인: LLM 서버와 임베딩 서버가 같이 쓴다(require_vm.sh의 require_vm_address) ---

def fake_addresses(has_docker):
    """VM에 있는 주소를 보여 주는 가짜 ip 명령. has_docker이면 Docker 다리(docker0, 172.17.0.1)가 있다."""
    lines = ["1: lo    inet 127.0.0.1/8 scope host lo", "2: ens4    inet 10.128.0.37/32 scope global ens4"]
    if has_docker:
        lines.append("3: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0")
    body = "".join(f"echo '{line}'; " for line in lines)
    return f"ip() {{ {body}}}\n"


def run_address_check(host, has_docker=True):
    """require_vm_address를 임베딩 서버의 변수 이름으로 부른다. 통과하면 PASSED를 찍는다."""
    code = (
        f"PATH={NO_COMMANDS}\n"
        + fake_addresses(has_docker)
        + f'source "{GUARD.as_posix()}"\n'
        + f'require_vm_address EMBEDDING_HOST "{host}"\n'
        + "echo PASSED\n"
    )
    return run_bash(code)


def test_address_check_passes_silently():
    result = run_address_check("172.17.0.1")

    assert result.returncode == 0
    assert result.stdout.strip() == "PASSED"
    assert result.stderr == ""


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "*", ""])
def test_address_check_refuses_every_address(host):
    # 어느 서버의 설정을 고쳐야 하는지 알 수 있게, 넘겨받은 변수 이름을 안내에 적는다
    result = run_address_check(host)

    assert result.returncode == 1
    assert "PASSED" not in result.stdout
    assert "EMBEDDING_HOST" in result.stderr


def test_address_check_tells_docker_is_disconnected():
    result = run_address_check("172.17.0.1", has_docker=False)

    assert result.returncode == 1
    assert "PASSED" not in result.stdout
    assert "Docker" in result.stderr
    assert "127.0.0.1" not in result.stderr  # 다른 주소로 켜라고 안내하지 않는다


def test_address_check_refuses_an_address_the_vm_does_not_have():
    # 172.17.0.1의 앞부분인 172.17.0은 VM에 있는 주소가 아니다(글자 일부만 같은 것을 통과시키지 않는다)
    result = run_address_check("172.17.0")

    assert result.returncode == 1
    assert "PASSED" not in result.stdout
    assert "EMBEDDING_HOST" in result.stderr


# --- serve_llm.sh가 vllm에 넘기는 옵션 (PR #25 동욱 님 리뷰) ---

def make_model_folder(hub, files=("config.json", "model.safetensors")):
    """내려받은 임베딩 모델이 있는 것처럼 빈 파일을 만든다(Hugging Face가 모델을 두는 폴더 모양)."""
    snapshot = hub / "models--telepix--PIXIE-Rune-v1.5" / "snapshots" / "abc123"
    snapshot.mkdir(parents=True)
    for name in files:
        (snapshot / name).touch()


def run_serve(tmp_path, has_docker=True, script="serve_llm.sh", has_model=True, **env_vars):
    """가짜 팀 VM에서 서버 스크립트를 실행한다. vllm 자리에는 받은 옵션을 한 줄씩 찍는 가짜를 둔다.

    has_model이면 임베딩 모델을 받아 둔 것처럼 폴더를 만든다(serve_embedding.sh만 확인한다).
    """
    if has_model:
        make_model_folder(tmp_path / ".cache" / "huggingface" / "hub")
    serving_dir = tmp_path / "llm-serving"
    fake_vllm = serving_dir / ".venv" / "bin" / "vllm"
    fake_vllm.parent.mkdir(parents=True)
    fake_vllm.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n', encoding="utf-8", newline="\n")
    fake_vllm.chmod(0o755)
    # 이 컴퓨터에 Hugging Face 폴더 설정이 있으면 결과가 달라지므로 넘기지 않는다
    cache_settings = ("HF_HOME", "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "XDG_CACHE_HOME")
    clean = {name: value for name, value in os.environ.items() if name not in cache_settings}
    env = dict(clean, PATH=NO_COMMANDS, HOME=str(tmp_path), SERVING_DIR=serving_dir.as_posix(), **env_vars)
    code = (
        fake_computer("Linux", has_gpu=True)
        + fake_addresses(has_docker)
        + "export -f uname nvidia-smi ip\n"
        + f'"{Path(BASH).as_posix()}" "{(SCRIPTS / script).as_posix()}"\n'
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


# --- serve_embedding.sh: 임베딩 서버 ---

EMBEDDING = "serve_embedding.sh"


def test_embedding_server_options(tmp_path):
    result = run_serve(tmp_path, script=EMBEDDING)
    assert result.returncode == 0, result.stderr
    args = result.stdout.splitlines()

    assert args[:2] == ["serve", "telepix/PIXIE-Rune-v1.5"]
    expected = {
        "--runner": "pooling",  # 글을 쓰는 모델이 아니라 벡터를 만드는 모델로 켠다
        "--served-model-name": "pixie-rune-v1.5",
        "--host": "172.17.0.1",
        "--port": "8011",
        "--gpu-memory-utilization": "0.10",
    }
    assert {name: option_value(args, name) for name in expected} == expected
    # LLM 전용 옵션은 넘기지 않는다. 최대 길이는 모델 파일의 값(6,144토큰)을 쓴다
    assert not {"--enable-auto-tool-choice", "--reasoning-parser", "--max-model-len"} & set(args)


def test_embedding_server_ignores_llm_settings(tmp_path):
    # 터미널에 LLM용 값이 남아 있어도 임베딩 서버의 주소와 포트는 바뀌지 않는다
    result = run_serve(tmp_path, script=EMBEDDING, LLM_PORT="8020", LLM_HOST="127.0.0.1")
    assert result.returncode == 0, result.stderr
    args = result.stdout.splitlines()
    assert option_value(args, "--port") == "8011"
    assert option_value(args, "--host") == "172.17.0.1"


def test_both_servers_fit_together(tmp_path):
    # 두 서버를 함께 켤 수 있어야 한다: 포트가 다르고, GPU 몫을 더해도 여유가 남는다
    llm = run_serve(tmp_path / "llm")
    embedding = run_serve(tmp_path / "embedding", script=EMBEDDING)
    assert (llm.returncode, embedding.returncode) == (0, 0), llm.stderr + embedding.stderr
    both = [llm.stdout.splitlines(), embedding.stdout.splitlines()]
    assert option_value(both[0], "--port") != option_value(both[1], "--port")
    assert sum(float(option_value(args, "--gpu-memory-utilization")) for args in both) <= 0.95


def test_embedding_server_tells_when_model_is_missing(tmp_path):
    # LLM만 설치한 사람은 임베딩 모델이 없다. vLLM의 알아보기 어려운 오류 대신 할 일을 알린다
    result = run_serve(tmp_path, script=EMBEDDING, has_model=False)
    assert result.returncode == 1
    assert "telepix/PIXIE-Rune-v1.5" in result.stderr and "setup_vllm.sh" in result.stderr
    assert "--host" not in result.stdout  # vllm을 실행하지 않았다


@pytest.mark.parametrize(
    "files", [(), ("config.json",), ("config.json", "training_args.bin")], ids=["empty", "no-weights", "other-bin"]
)
def test_embedding_server_tells_when_download_was_interrupted(tmp_path, files):
    # 받다가 끊기면 폴더와 작은 파일만 남는다. 가장 큰 가중치 파일까지 있어야 받은 것으로 본다.
    # PIXIE에는 가중치가 아닌 작은 .bin 파일(training_args.bin)도 있으므로 이것에 속지 않아야 한다
    make_model_folder(tmp_path / ".cache" / "huggingface" / "hub", files)
    result = run_serve(tmp_path, script=EMBEDDING, has_model=False)
    assert result.returncode == 1
    assert "setup_vllm.sh" in result.stderr
    assert "--host" not in result.stdout  # vllm을 실행하지 않았다


@pytest.mark.parametrize(
    ("setting", "hub"),
    [("HF_HOME", "hub"), ("HF_HUB_CACHE", "."), ("HUGGINGFACE_HUB_CACHE", "."), ("XDG_CACHE_HOME", "huggingface/hub")],
)
def test_embedding_server_finds_model_in_another_folder(tmp_path, setting, hub):
    # 모델 폴더를 옮겨 쓰는 사람도 "모델이 없다"는 안내를 받지 않는다. huggingface_hub가 보는 설정 4가지를 모두 따른다
    other = tmp_path / "other-disk"
    make_model_folder(other / hub)
    result = run_serve(tmp_path, script=EMBEDDING, has_model=False, **{setting: other.as_posix()})
    assert result.returncode == 0, result.stderr


def test_embedding_server_can_use_a_model_in_my_folder(tmp_path):
    # 모델 이름 대신 폴더 경로를 주면 Hugging Face 폴더를 확인하지 않는다.
    # MSYS2_ENV_CONV_EXCL: Windows의 Git Bash는 /로 시작하는 값을 C:/Program Files/Git/...으로 바꾼다.
    # 테스트에서만 그 변환을 끈다(리눅스에서는 아무 일도 하지 않는다)
    result = run_serve(tmp_path, script=EMBEDDING, has_model=False, EMBEDDING_MODEL="/models/my-model",
                       MSYS2_ENV_CONV_EXCL="EMBEDDING_MODEL")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[:2] == ["serve", "/models/my-model"]


def test_embedding_server_refuses_to_open_on_every_address(tmp_path):
    result = run_serve(tmp_path, script=EMBEDDING, EMBEDDING_HOST="0.0.0.0")
    assert result.returncode == 1
    assert "EMBEDDING_HOST" in result.stderr and "--host" not in result.stdout


def test_embedding_server_stops_when_docker_is_disconnected(tmp_path):
    result = run_serve(tmp_path, script=EMBEDDING, has_docker=False)
    assert result.returncode == 1
    assert "Docker" in result.stderr and "--host" not in result.stdout


# --- setup_vllm.sh: 설치와 모델 내려받기 ---


def run_setup(tmp_path):
    """가짜 팀 VM에서 setup_vllm.sh를 끝까지 실행한다. 아무것도 설치하거나 내려받지 않는다.

    - 가상환경의 python: pip 명령은 실행하지 않고 받은 값만 찍는다. 모델을 받는 코드만 진짜 Python으로 돌린다.
    - huggingface_hub: 모델 이름을 찍기만 하는 가짜. 스크립트가 옮겨 간 폴더에 있어서 진짜보다 먼저 불린다.
    """
    serving_dir = tmp_path / "llm-serving"
    fake_python = serving_dir / ".venv" / "bin" / "python"
    fake_python.parent.mkdir(parents=True)
    fake_python.write_text(
        "#!/bin/bash\n"
        f'if [ "$1" = "-" ]; then exec "{Path(sys.executable).as_posix()}" "$@"; fi\n'
        'echo "$*"\n',
        encoding="utf-8", newline="\n",
    )
    fake_python.chmod(0o755)
    (serving_dir / "huggingface_hub.py").write_text(
        'def snapshot_download(name):\n    print("DOWNLOAD", name)\n    return "/fake/" + name\n', encoding="utf-8"
    )
    # 이 컴퓨터에 다른 모델 이름이 설정되어 있어도 기본값을 시험한다
    clean = {name: value for name, value in os.environ.items() if name not in ("LLM_MODEL", "EMBEDDING_MODEL")}
    env = dict(clean, PATH=NO_COMMANDS, HOME=str(tmp_path), SERVING_DIR=serving_dir.as_posix(), PYTHONUTF8="1")
    code = (
        fake_computer("Linux", has_gpu=True)
        + "mkdir() { :; }\n"
        + "export -f uname nvidia-smi mkdir\n"
        + f'"{Path(BASH).as_posix()}" "{(SCRIPTS / "setup_vllm.sh").as_posix()}"\n'
    )
    return run_bash(code, env=env)


def test_setup_downloads_both_models(tmp_path):
    result = run_setup(tmp_path)
    assert result.returncode == 0, result.stderr

    assert "vllm==0.35.0" in result.stdout
    downloads = [line.split()[1] for line in result.stdout.splitlines() if line.startswith("DOWNLOAD")]
    assert downloads == ["RedHatAI/Qwen3.5-9B-FP8-dynamic", "telepix/PIXIE-Rune-v1.5"]


def test_setup_and_serve_use_the_same_embedding_model():
    # 받은 모델과 켜는 모델이 다르면, 설치를 끝냈는데도 "모델이 없다"는 안내가 나온다
    names = [
        re.findall(r'^EMBEDDING_MODEL="\$\{EMBEDDING_MODEL:-(.+?)\}"', (SCRIPTS / script).read_text(encoding="utf-8"), re.M)
        for script in ("setup_vllm.sh", "serve_embedding.sh")
    ]
    assert names[0] == names[1] == ["telepix/PIXIE-Rune-v1.5"]
