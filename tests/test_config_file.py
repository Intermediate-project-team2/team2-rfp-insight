"""configs/의 설정 파일 읽기 (docs/ARCHITECTURE.md 4절)."""

import pytest

from src.config import PROJECT_ROOT, ConfigurationError, GenerationConfig, load_settings, require_parent_chunk_file


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    names = ("RFP_DATA_DIR", "RFP_LOG_LEVEL", "RFP_CONFIG_FILE", "RFP_DATABASE_URL", "OPENAI_API_KEY", "RFP_LOCAL_LLM_BASE_URL",
             "RFP_LOCAL_EMBEDDING_BASE_URL",
             "RFP_CHROMA_HOST", "RFP_CHROMA_PORT", "RFP_MAX_QUESTION_LENGTH")
    for name in names:
        monkeypatch.delenv(name, raising=False)


LLM_SECTION = '[llm]\nprovider = "openai"\nmodel = "test-model"\ntimeout_seconds = 1\nmax_retries = 0\n'
SEARCH_SECTION = "[document_search]\nmin_name_similarity = 0.5\n"


CHUNK_PATH = "processed/chunks/test-v1/chunks.jsonl"


def valid_config(*, top_k=4, threshold="0.8", embedding='provider = "openai"\nmodel = "test-model"',
                 llm=LLM_SECTION, search=SEARCH_SECTION, chunk_path=f'path = "{CHUNK_PATH}"'):
    return (
        f"[retrieval]\ntop_k = {top_k}\nmetadata_similarity_threshold = {threshold}\n"
        f"[embedding]\n{embedding}\n"
        f'[chunking]\nmethod = "structure_v2"\n{chunk_path}\n'
        '[vectorstore]\ncollection_name = "rfp-test"\n'
        + llm + search
    )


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
    assert settings.config_file == PROJECT_ROOT / "configs" / "01-baseline.toml"
    assert settings.retrieval.top_k == 4


def test_env_file_selects_config_file(tmp_path):
    config_file = config_file_with(tmp_path, valid_config(top_k=8))
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))
    assert settings.config_file == config_file
    assert settings.retrieval.top_k == 8
    assert settings.embedding.model == "test-model"
    assert settings.retrieval.metadata_similarity_threshold == 0.8


def test_environment_variable_overrides_env_file_selection(tmp_path, monkeypatch):
    selected = config_file_with(tmp_path, valid_config(top_k=2))
    monkeypatch.setenv("RFP_CONFIG_FILE", str(selected))
    settings = load_settings(env_file_with(tmp_path, "RFP_CONFIG_FILE=configs/01-baseline.toml\n"))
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
    path = config_file_with(tmp_path, valid_config(threshold=threshold))
    with pytest.raises(ConfigurationError, match="retrieval.metadata_similarity_threshold"):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\n"))


@pytest.mark.parametrize("model", ["", 'model = "   "'])
def test_embedding_model_required(tmp_path, model):
    path = config_file_with(tmp_path, valid_config(embedding=f'provider = "openai"\n{model}'))
    with pytest.raises(ConfigurationError, match="embedding.model"):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\n"))


@pytest.mark.parametrize("provider", ["", 'provider = "demo"', 'provider = "OpenAI"'])
def test_embedding_provider_is_openai_or_local(tmp_path, provider):
    path = config_file_with(tmp_path, valid_config(embedding=f'{provider}\nmodel = "test-model"'))
    with pytest.raises(ConfigurationError, match="embedding.provider"):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\n"))


def test_embedding_section_is_read(tmp_path):
    path = config_file_with(tmp_path, valid_config(embedding='provider = "local"\nmodel = "test-local-model"'))
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\n"))
    assert (settings.embedding.provider, settings.embedding.model) == ("local", "test-local-model")


def test_baseline_embeds_with_openai(tmp_path):
    assert load_settings(env_file_with(tmp_path)).embedding.provider == "openai"


def test_chunk_file_is_read_under_the_data_dir(tmp_path):
    path = config_file_with(tmp_path, valid_config())
    data_dir = tmp_path / "data"
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\nRFP_DATA_DIR={data_dir}\n"))
    assert settings.chunking.path == CHUNK_PATH
    assert settings.chunk_file == data_dir / CHUNK_PATH


def test_baseline_reads_the_structure_v2_chunk_file(tmp_path):
    # 01-baseline은 이 파일을 processed/ 바로 아래에 두고 실행했다. 파일을 옮긴 뒤에도 같은 파일을 가리킨다.
    settings = load_settings(env_file_with(tmp_path, "RFP_CONFIG_FILE=configs/01-baseline.toml\n"))
    assert settings.chunking.path == "processed/chunks/structure-v2/structure_chunks.jsonl"


@pytest.mark.parametrize("line", [
    "",                                         # 항목이 없음
    'path = ""',
    'path = "   "',
    "path = 3",
    'path = "/processed/chunks/a.jsonl"',       # 절대경로: RFP_DATA_DIR이 무시된다
    "path = 'C:/data/a.jsonl'",
    'path = "../a.jsonl"',                      # RFP_DATA_DIR 밖
    'path = "processed/../../a.jsonl"',
    "path = 'processed\\chunks\\a.jsonl'",      # Windows에서만 읽히는 구분자
])
def test_wrong_chunk_path_is_rejected(tmp_path, line):
    path = config_file_with(tmp_path, valid_config(chunk_path=line))
    with pytest.raises(ConfigurationError, match="chunking.path") as error:
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={path}\n"))
    assert "a.jsonl" not in str(error.value)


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


def test_llm_section_is_read(tmp_path):
    config_file = config_file_with(tmp_path, valid_config(top_k=4))
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))
    assert settings.llm.provider == "openai"
    assert settings.llm.model == "test-model"
    assert settings.llm.timeout_seconds == 1
    assert settings.llm.max_retries == 0


@pytest.mark.parametrize(
    ("line", "location"),
    [
        ('provider = "anthropic"', "llm.provider"),
        ('model = ""', "llm.model"),
        ('model = "   "', "llm.model"),
        ("timeout_seconds = 0", "llm.timeout_seconds"),
        ("max_retries = -1", "llm.max_retries"),
        ("temprature = 0", "llm.temprature"),
    ],
)
def test_wrong_llm_value_is_rejected(tmp_path, line, location):
    key = line.split(" = ")[0]
    kept = "".join(row + "\n" for row in LLM_SECTION.splitlines() if not row.startswith(key))
    config_file = config_file_with(tmp_path, valid_config(llm=kept + line + "\n"))
    with pytest.raises(ConfigurationError, match=location):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))


def test_llm_credentials_are_read_from_env_file_and_hidden(tmp_path):
    env_file = env_file_with(
        tmp_path,
        "OPENAI_API_KEY=example-key\nRFP_LOCAL_LLM_BASE_URL=http://localhost:8000/v1\n"
        "RFP_LOCAL_EMBEDDING_BASE_URL=http://localhost:8001/v1\n",
    )
    settings = load_settings(env_file)
    assert settings.openai_api_key == "example-key"
    assert settings.local_llm_base_url == "http://localhost:8000/v1"
    assert settings.local_embedding_base_url == "http://localhost:8001/v1"
    assert "example-key" not in repr(settings)


def test_environment_variable_overrides_api_key_in_env_file(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "from-environment")
    settings = load_settings(env_file_with(tmp_path, "OPENAI_API_KEY=from-file\n"))
    assert settings.openai_api_key == "from-environment"


def test_empty_llm_credentials_are_none(tmp_path):
    settings = load_settings(env_file_with(tmp_path, "OPENAI_API_KEY=\nRFP_LOCAL_EMBEDDING_BASE_URL=\n"))
    assert settings.openai_api_key is None
    assert settings.local_llm_base_url is None
    assert settings.local_embedding_base_url is None


def test_document_search_section_is_read(tmp_path):
    config_file = config_file_with(tmp_path, valid_config(top_k=4))
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))
    assert settings.document_search.min_name_similarity == 0.5


@pytest.mark.parametrize("value", ["-0.1", "1.1", '"0.5"', "true"])
def test_wrong_name_similarity_is_rejected(tmp_path, value):
    section = f"[document_search]\nmin_name_similarity = {value}\n"
    config_file = config_file_with(tmp_path, valid_config(search=section))
    with pytest.raises(ConfigurationError, match="document_search.min_name_similarity"):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))


def test_llm_model_whitespace_is_stripped(tmp_path):
    llm_section = LLM_SECTION.replace(
        'model = "test-model"',
        'model = " test-model "',
    )

    config_file = config_file_with(
        tmp_path,
        valid_config(llm=llm_section),
    )

    settings = load_settings(
        env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n")
    )

    assert settings.llm.model == "test-model"


def test_generation_section_is_optional(tmp_path):
    # 01-baseline.toml에는 [generation]이 없다. 결과가 나온 설정 파일은 고칠 수 없으므로 없어도 읽혀야 한다
    settings = load_settings(env_file_with(tmp_path))
    assert settings.generation == GenerationConfig()
    assert not any(settings.generation.model_dump().values())


def test_generation_switch_is_read(tmp_path):
    config_file = config_file_with(tmp_path, valid_config() + "[generation]\nhistory = true\n")
    settings = load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))
    assert settings.generation.history is True


@pytest.mark.parametrize(("line", "location"), [
    ("histroy = true", "generation.histroy"),   # 오타를 넘기면 기법이 꺼진 채로 실험하게 된다
    ("history = 1", "generation.history"),
    ('history = "true"', "generation.history"),
])
def test_wrong_generation_value_is_rejected(tmp_path, line, location):
    config_file = config_file_with(tmp_path, valid_config() + f"[generation]\n{line}\n")
    with pytest.raises(ConfigurationError, match=location):
        load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\n"))


PARENT_PATH = "processed/chunks/test-parent-v1/chunks.jsonl"


def parent_child_section(parent_path=f'"{PARENT_PATH}"', candidate_k="20"):
    return f"[parent_child]\nparent_path = {parent_path}\ncandidate_k = {candidate_k}\n"


def load_with(tmp_path, contents: str):
    config_file = config_file_with(tmp_path, contents)
    return load_settings(env_file_with(tmp_path, f"RFP_CONFIG_FILE={config_file}\nRFP_DATA_DIR={tmp_path}\n"))


def test_parent_child_section_is_optional(tmp_path):
    # 결과가 나온 설정 파일은 고칠 수 없으므로 없어도 읽혀야 한다. 없으면 찾은 청크를 그대로 돌려주는 검색을 쓴다
    settings = load_with(tmp_path, valid_config())
    assert settings.parent_child is None
    assert settings.parent_chunk_file is None


def test_parent_child_section_is_read(tmp_path):
    settings = load_with(tmp_path, valid_config() + parent_child_section())
    assert settings.parent_child.candidate_k == 20
    assert settings.parent_chunk_file == tmp_path / PARENT_PATH
    # child 청크 파일은 그대로 [chunking] path다
    assert settings.chunk_file == tmp_path / CHUNK_PATH


@pytest.mark.parametrize(("section", "location"), [
    (parent_child_section(candidate_k="0"), "parent_child.candidate_k"),
    (parent_child_section(candidate_k="101"), "parent_child.candidate_k"),
    (parent_child_section(candidate_k='"20"'), "parent_child.candidate_k"),
    (parent_child_section(parent_path='""'), "parent_child.parent_path"),
    (parent_child_section(parent_path='"/etc/chunks.jsonl"'), "parent_child.parent_path"),
    (parent_child_section(parent_path='"../chunks.jsonl"'), "parent_child.parent_path"),
    (parent_child_section() + "child_k = 4\n", "parent_child.child_k"),
    (f'[parent_child]\nparent_path = "{PARENT_PATH}"\n', "parent_child.candidate_k"),
])
def test_wrong_parent_child_value_is_rejected(tmp_path, section, location):
    with pytest.raises(ConfigurationError, match=location):
        load_with(tmp_path, valid_config() + section)


def test_fewer_child_candidates_than_top_k_are_rejected(tmp_path):
    # child 하나가 parent 하나가 되므로, 후보가 top_k보다 적으면 parent를 top_k개 채울 수 없다
    with pytest.raises(ConfigurationError, match="candidate_k"):
        load_with(tmp_path, valid_config(top_k=5) + parent_child_section(candidate_k="4"))
    assert load_with(tmp_path, valid_config(top_k=5) + parent_child_section(candidate_k="5")).parent_child.candidate_k == 5


def test_missing_parent_chunk_file_is_reported(tmp_path):
    settings = load_with(tmp_path, valid_config() + parent_child_section())
    with pytest.raises(ConfigurationError, match="parent 청크 파일이 없습니다") as error:
        require_parent_chunk_file(settings)
    assert str(tmp_path / PARENT_PATH) in str(error.value) and "[parent_child]" in str(error.value)

    settings.parent_chunk_file.parent.mkdir(parents=True)
    settings.parent_chunk_file.write_text("{}", encoding="utf-8")
    assert require_parent_chunk_file(settings) == tmp_path / PARENT_PATH


def test_reranking_is_optional_and_requires_parent_child(tmp_path):
    assert load_with(tmp_path, valid_config()).reranking is None
    with pytest.raises(ConfigurationError, match="parent_child"):
        load_with(tmp_path, valid_config() + "[reranking]\ntarget = 'parent'\n")
    settings = load_with(tmp_path, valid_config() + parent_child_section(candidate_k="40") + "[reranking]\n")
    assert settings.reranking.precision == "float16"
    assert settings.reranking.local_files_only is True


@pytest.mark.parametrize("line", [
    "target = 'child'", "device = 'gpu'", "precision = 'auto'", "max_length = 9000",
    "max_length = 8191", "batch_size = 0", "batch_size = true", "revision = 'main'",
    "local_files_only = 'true'", "metadata = true",
])
def test_invalid_reranking_policy_is_rejected(tmp_path, line):
    with pytest.raises(ConfigurationError, match="reranking"):
        load_with(tmp_path, valid_config() + parent_child_section() + "[reranking]\n" + line + "\n")


def hybrid_section(method="vector_first", n_bm25="4", n_parents=None):
    return (f"[hybrid]\nmethod = \"{method}\"\n" + (f"n_bm25 = {n_bm25}\n" if n_bm25 is not None else "")
            + (f"n_parents = {n_parents}\n" if n_parents is not None else ""))


def test_hybrid_section_is_optional_and_read(tmp_path):
    assert load_with(tmp_path, valid_config()).hybrid is None
    settings = load_with(tmp_path, valid_config(top_k=8) + parent_child_section() + hybrid_section())
    assert (settings.hybrid.method, settings.hybrid.n_bm25) == ("vector_first", 4)
    # rrf는 몫을 나누지 않으므로 n_bm25를 적지 않는다
    assert load_with(tmp_path, valid_config(top_k=8) + parent_child_section() + hybrid_section("rrf", None)).hybrid.n_bm25 is None


def test_hybrid_needs_parent_child(tmp_path):
    with pytest.raises(ConfigurationError, match="parent_child"):
        load_with(tmp_path, valid_config(top_k=8) + hybrid_section())


def test_top_k_must_be_more_than_the_bm25_share(tmp_path):
    """top_k는 두 검색을 합친 수다. 61~63번 설정의 top_k = 4를 그대로 옮기면 벡터 검색의 몫이 0이 된다."""
    with pytest.raises(ConfigurationError, match="top_k"):
        load_with(tmp_path, valid_config(top_k=4) + parent_child_section() + hybrid_section())


@pytest.mark.parametrize(("method", "n_bm25"), [
    ("rrf", "4"), ("vector_first", None), ("bm25_first", None), ("bm25", "4"),
    ("vector_first", "0"), ("vector_first", "4.0"), ("vector_first", '"4"'),
])
def test_invalid_hybrid_section_is_rejected(tmp_path, method, n_bm25):
    with pytest.raises(ConfigurationError, match="hybrid"):
        load_with(tmp_path, valid_config(top_k=8) + parent_child_section() + hybrid_section(method, n_bm25))


def with_reranking(tmp_path, top_k=4, **hybrid):
    return load_with(tmp_path, valid_config(top_k=top_k) + parent_child_section(candidate_k="40")
                     + hybrid_section(**hybrid) + "[reranking]\n")


def test_hybrid_with_reranking_needs_the_number_of_parents_for_the_cross_encoder(tmp_path):
    """[reranking]과 함께 쓰면 top_k는 CE 뒤에 남길 수이고, 두 검색을 합친 수는 n_parents다."""
    settings = with_reranking(tmp_path, n_parents="8")
    assert (settings.retrieval.top_k, settings.hybrid.n_bm25, settings.hybrid.n_parents) == (4, 4, 8)
    # 두 검색이 찾은 parent 전체를 넘기는 설정(69번): 벡터 검색 40 + BM25 40
    assert with_reranking(tmp_path, n_bm25="40", n_parents="80").hybrid.n_parents == 80
    assert with_reranking(tmp_path, method="rrf", n_bm25=None, n_parents="8").hybrid.n_parents == 8

    with pytest.raises(ConfigurationError, match="n_parents가 필요"):
        with_reranking(tmp_path)


@pytest.mark.parametrize(("hybrid", "message"), [
    (dict(n_parents="3"), "top_k 이상"),                 # CE에 3개를 넘기고 4개를 돌려줄 수 없다
    (dict(n_parents="4"), "n_bm25보다 커야"),            # 벡터 검색의 몫이 0이다
    (dict(n_parents="0"), "hybrid"), (dict(n_parents="8.0"), "hybrid"),
])
def test_wrong_number_of_parents_for_the_cross_encoder_is_rejected(tmp_path, hybrid, message):
    with pytest.raises(ConfigurationError, match=message):
        with_reranking(tmp_path, **hybrid)


def test_number_of_parents_is_written_only_with_reranking(tmp_path):
    """[reranking]이 없으면 top_k가 합친 수라서, n_parents까지 적으면 어느 값이 맞는지 알 수 없다."""
    with pytest.raises(ConfigurationError, match="reranking과 함께"):
        load_with(tmp_path, valid_config(top_k=8) + parent_child_section() + hybrid_section(n_parents="8"))
