"""configs/의 설정 파일 읽기 (docs/ARCHITECTURE.md 4절)."""

import pytest

from src.config import PROJECT_ROOT, ConfigurationError, load_settings


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for name in ("RFP_DATA_DIR", "RFP_LOG_LEVEL", "RFP_CONFIG_FILE", "RFP_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


LLM_SECTION = '[llm]\nprovider = "openai"\nmodel = "test-model"\ntimeout_seconds = 1\nmax_retries = 0\n'


def env_file_with(tmp_path, contents: str = ""):
    env_file = tmp_path / ".env"
    env_file.write_text(contents, encoding="utf-8")
    return env_file


def config_file_with(tmp_path, contents: str):
    config_file = tmp_path / "test.toml"
    config_file.write_text(contents, encoding="utf-8")
    return config_file


def test_baseline_is_read_when_no_file_is_selected(tmp_path):
    settings = load_settings(env_file_with(tmp_path))
    assert settings.config_file == PROJECT_ROOT / "configs" / "baseline.toml"
    assert settings.retrieval.top_k == 4


def test_env_file_selects_config_file(tmp_path):
    config_file = config_file_with(tmp_path, "[retrieval]\ntop_k = 8\n" + LLM_SECTION)
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))
    assert settings.config_file == config_file
    assert settings.retrieval.top_k == 8


def test_environment_variable_overrides_env_file_selection(tmp_path, monkeypatch):
    selected = config_file_with(tmp_path, "[retrieval]\ntop_k = 2\n" + LLM_SECTION)
    monkeypatch.setenv("RFP_CONFIG_FILE", str(selected))
    settings = load_settings(env_file_with(tmp_path, "RFP_CONFIG_FILE=configs/baseline.toml\n"))
    assert settings.retrieval.top_k == 2


def test_missing_config_file_is_rejected(tmp_path):
    env_file = env_file_with(tmp_path, f"RFP_CONFIG_FILE={tmp_path / 'missing.toml'}\n")
    with pytest.raises(ConfigurationError, match="설정 파일이 없습니다"):
        load_settings(env_file)


def test_broken_toml_is_rejected(tmp_path):
    config_file = config_file_with(tmp_path, "[retrieval\ntop_k = 4\n")
    with pytest.raises(ConfigurationError, match="TOML"):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))


@pytest.mark.parametrize(
    ("contents", "location"),
    [
        ("[retrieval]\ntop_k = 0\n", "retrieval.top_k"),
        ("[retrieval]\ntop_k = 21\n", "retrieval.top_k"),
        ('[retrieval]\ntop_k = "4"\n', "retrieval.top_k"),
        ("[retrieval]\ntop_k = 4.0\n", "retrieval.top_k"),
        ("[retrieval]\ntop_k = true\n", "retrieval.top_k"),
        ("[retrieval]\ntopk = 4\n", "retrieval.topk"),
        ("[retreival]\ntop_k = 4\n", "retreival"),
        ("", "retrieval"),
    ],
)
def test_wrong_value_or_unknown_key_is_rejected(tmp_path, contents, location):
    config_file = config_file_with(tmp_path, contents)
    with pytest.raises(ConfigurationError, match=location):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))

@pytest.mark.parametrize(
    ("original", "replacement", "location"),
    [
        ('provider = "openai"', 'provider = "invalid"', "llm.provider"),
        ('model = "test-model"', 'model = ""', "llm.model"),
        ('model = "test-model"', 'model = "   "', "llm.model"),
        ("timeout_seconds = 1", "timeout_seconds = 0", "llm.timeout_seconds"),
        ("max_retries = 0", "max_retries = -1", "llm.max_retries"),
    ],
)
def test_invalid_llm_config_is_rejected(
    tmp_path, original, replacement, location
):
    llm_section = LLM_SECTION.replace(original, replacement)

    config_file = config_file_with(
        tmp_path,
        "[retrieval]\ntop_k = 4\n" + llm_section,
    )

    with pytest.raises(ConfigurationError, match=location):
        load_settings(
            env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n")
        )


def test_llm_model_whitespace_is_stripped(tmp_path):
    llm_section = LLM_SECTION.replace(
        'model = "test-model"',
        'model = " test-model "',
    )

    config_file = config_file_with(
        tmp_path,
        "[retrieval]\ntop_k = 4\n" + llm_section,
    )

    settings = load_settings(
        env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n")
    )

    assert settings.llm.model == "test-model"