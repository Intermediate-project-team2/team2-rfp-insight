"""Check isolation, configuration precedence, and safe CLI failures."""

import os
import socket
import subprocess
import sys

import pytest

from src.__main__ import main
from src.config import ConfigurationError, load_settings


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for name in ("RFP_DATA_DIR", "RFP_LOG_LEVEL", "RFP_CONFIG_FILE", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_environment_overrides_file_without_mutation(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("RFP_DATA_DIR=data\nRFP_LOG_LEVEL=DEBUG\n", encoding="utf-8")
    monkeypatch.setenv("RFP_LOG_LEVEL", "WARNING")
    before = dict(os.environ)
    settings = load_settings(env_file)
    assert settings.log_level == "WARNING"
    assert settings.data_dir.is_absolute()
    assert dict(os.environ) == before


@pytest.mark.parametrize("contents", ["RFP_LOG_LEVEL=", "RFP_DATA_DIR=", "RFP_LOG_LEVEL=invalid"])
def test_invalid_configuration_is_rejected(tmp_path, contents):
    env_file = tmp_path / ".env"
    env_file.write_text(contents, encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_settings(env_file)


def test_cli_does_not_print_supplied_values(tmp_path, capsys):
    env_file = tmp_path / ".env"
    secret = "example-secret-value"
    env_file.write_text(f"RFP_LOG_LEVEL={secret}\n", encoding="utf-8")
    assert main(["check", "--env-file", str(env_file)]) == 1
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    assert "FAIL" in output.err


def test_missing_explicit_env_file_fails(tmp_path, capsys):
    assert main(["check", "--env-file", str(tmp_path / "missing.env")]) == 1
    assert "FAIL" in capsys.readouterr().err


def test_wrong_config_file_fails_without_printing_it(tmp_path, capsys):
    config_file = tmp_path / "wrong.toml"
    config_file.write_text("[retrieval]\ntop_k = 0\n", encoding="utf-8")
    env_file = tmp_path / ".env"
    env_file.write_text(f"RFP_CONFIG_FILE={config_file}\n", encoding="utf-8")
    assert main(["check", "--env-file", str(env_file)]) == 1
    output = capsys.readouterr()
    assert "FAIL" in output.err
    assert str(tmp_path) not in output.out + output.err


def test_missing_data_directory_fails(tmp_path, capsys):
    env_file = tmp_path / ".env"
    env_file.write_text(f"RFP_DATA_DIR={tmp_path / 'missing'}\n", encoding="utf-8")
    assert main(["check", "--env-file", str(env_file)]) == 1
    assert "FAIL" in capsys.readouterr().err


def test_module_entrypoint(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(f"RFP_DATA_DIR={tmp_path}\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "src", "check", "--env-file", str(env_file)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout


def test_check_needs_no_network(tmp_path, monkeypatch, capsys):
    def deny_network(*args, **kwargs):
        raise AssertionError("환경 점검은 네트워크를 사용하지 않아야 합니다.")

    monkeypatch.setattr(socket, "socket", deny_network)
    env_file = tmp_path / ".env"
    env_file.write_text(f"RFP_DATA_DIR={tmp_path}\n", encoding="utf-8")
    assert main(["check", "--env-file", str(env_file)]) == 0
    assert "OK" in capsys.readouterr().out


def test_embeddings_preserve_environment_and_settings(tmp_path, monkeypatch):
    from src.embeddings.openai_embeddings import create_embeddings

    # 인자 없이 load_dotenv()를 호출하면 이 임시 파일을 읽도록 격리한다.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dotenv.main.find_dotenv", lambda: str(tmp_path / ".env"))
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    monkeypatch.delenv("RFP_SESSION_SECRET", raising=False)
    (tmp_path / ".env").write_text(
        "RFP_LOG_LEVEL=DEBUG\nLANGSMITH_TRACING=true\nRFP_SESSION_SECRET=test-only\n"
    )
    selected = tmp_path / "selected.env"
    selected.write_text("RFP_LOG_LEVEL=ERROR\nOPENAI_API_KEY=test-file-key\n")
    settings = load_settings(selected)
    assert settings.openai_api_key == "test-file-key"
    assert "test-file-key" not in repr(settings)
    before = dict(os.environ)
    create_embeddings(settings.embedding, settings.openai_api_key, settings.local_embedding_base_url)
    assert not any(before.get(k) != os.environ.get(k) for k in before.keys() | os.environ.keys())
    assert load_settings(selected).log_level == settings.log_level == "ERROR"
    monkeypatch.setenv("OPENAI_API_KEY", "test-process-key")
    assert load_settings(selected).openai_api_key == "test-process-key"
