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
    for name in ("RFP_DATA_DIR", "RFP_LOG_LEVEL", "RFP_CONFIG_FILE"):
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
