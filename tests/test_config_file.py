"""configs/의 설정 파일 읽기 (docs/ARCHITECTURE.md 4절)."""

import pytest

from src.config import PROJECT_ROOT, ConfigurationError, load_settings


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for name in ("RFP_DATA_DIR", "RFP_LOG_LEVEL", "RFP_CONFIG_FILE", "RFP_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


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
    config_file = config_file_with(tmp_path,
        '[retrieval]\ntop_k = 8\nmetadata_similarity_threshold = 0.8\n'
        '[embedding]\nmodel = "test-model"\n'
        '[vectorstore]\ncollection_name = "rfp-test"\n'
    )
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))
    assert settings.config_file == config_file
    assert settings.retrieval.top_k == 8
    assert settings.embedding.model == "test-model"
    assert settings.retrieval.metadata_similarity_threshold == 0.8


def test_environment_variable_overrides_env_file_selection(tmp_path, monkeypatch):
    selected = config_file_with(tmp_path,
        '[retrieval]\ntop_k = 2\nmetadata_similarity_threshold = 0.8\n'
        '[embedding]\nmodel = "test-model"\n'
        '[vectorstore]\ncollection_name = "rfp-test"\n'
    )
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


@pytest.mark.parametrize("threshold", ["-0.1", "1.1", "true", '"0.5"'])
def test_invalid_metadata_threshold(tmp_path, threshold):
    path = config_file_with(tmp_path, (
        f'[retrieval]\ntop_k = 4\nmetadata_similarity_threshold = {threshold}\n'
        '[embedding]\nmodel = "test-model"\n'
        '[vectorstore]\ncollection_name = "rfp-test"\n'
    ))
    with pytest.raises(ConfigurationError, match="retrieval.metadata_similarity_threshold"):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\n"))


@pytest.mark.parametrize("model", ["", 'model = "   "'])
def test_embedding_model_required(tmp_path, model):
    path = config_file_with(tmp_path, (
        '[retrieval]\ntop_k = 4\nmetadata_similarity_threshold = 0.7\n'
        f'[embedding]\n{model}\n'
    ))
    with pytest.raises(ConfigurationError, match="embedding.model"):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\n"))


def test_chroma_settings(tmp_path, monkeypatch):
    env = env_file_with(tmp_path, "RFP_CHROMA_HOST=chroma\nRFP_CHROMA_PORT=8100\n")
    monkeypatch.delenv("RFP_CHROMA_HOST", raising=False)
    monkeypatch.delenv("RFP_CHROMA_PORT", raising=False)
    settings = load_settings(env)
    assert (settings.chroma_host, settings.chroma_port) == ("chroma", 8100)
    assert settings.vectorstore.collection_name == "rfp-structure-v2"
    for invalid in ("0", "65536", "x"):
        monkeypatch.setenv("RFP_CHROMA_PORT", invalid)
        with pytest.raises(ConfigurationError, match="RFP_CHROMA_PORT"):
            load_settings(env)
