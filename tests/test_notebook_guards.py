"""실험 노트북 템플릿의 안전장치를 검사한다. 모델을 부르는 셀은 부르기 전에 assert로 막혀 있어야 한다.

노트북 전체 실행에는 청크 파일과 Chroma가 필요해 CI에서 돌리지 않는다. 여기서는 셀 코드만 가짜 값으로 실행한다.
"""

import ast
import asyncio
import inspect
import json
import sys
from types import SimpleNamespace

import pytest

from evaluation import runs
from scripts.clean_notebook import ROOT, TEMPLATE
from src.config import GenerationConfig

CELLS = {cell["id"]: "".join(cell["source"])
         for cell in json.loads((ROOT / TEMPLATE).read_text(encoding="utf-8"))["cells"]}
# 모델을 부르는 셀. 켜는 스위치는 3.1만 REAL이고 나머지는 RUN이다
MODEL_CELLS = {
    "exp-07": "REAL", "exp-13": "RUN", "exp-19": "RUN",
    "exp-22": "RUN", "exp-23": "RUN", "exp-29": "RUN", "exp-37": "RUN",
}
LOADED = ("configs/09-x.toml", "바꾼 점", "V0")


@pytest.fixture
def space(tmp_path, monkeypatch):
    """1장과 2장을 실행한 뒤의 상태. 모든 조건이 갖춰져 있고, cli는 실행하는 대신 기록만 한다."""
    for name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.delenv(name, raising=False)
    config = tmp_path / "09-x.toml"
    config.write_bytes(b"top_k = 4")
    structure = tmp_path / "structure_chunks.jsonl"
    structure.write_text("{}", encoding="utf-8")
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps([{"qid": f"V0-F-{i:02}"} for i in range(1, 6)]), encoding="utf-8")
    settings = SimpleNamespace(
        config_file=config, openai_api_key="test-key", local_embedding_base_url=None, local_llm_base_url=None,
        embedding=SimpleNamespace(provider="openai"), llm=SimpleNamespace(provider="openai"),
        generation=GenerationConfig(),
    )
    calls = []
    space = dict(
        json=json, os=__import__("os"), runs=runs, ROOT=tmp_path, settings=settings, SETTING_BYTES=b"top_k = 4",
        CONFIG=LOADED[0], CHANGED=LOADED[1], QUESTION_SET=LOADED[2], LOADED=LOADED, smoke_ok=LOADED,
        ALLOW_MODEL_CALLS=True, NAME="09-x", EXP=tmp_path / "runs/09-x", STRUCTURE=structure, QUESTIONS=questions,
        chroma_collections=dict, index_ready=lambda collections: True, latest_demo=lambda file, smoke=True: None,
        SYSTEM_PROMPT="프롬프트", CHROMA_HELP="공유 Chroma에 연결한다", cli=lambda *args: calls.append(args), calls=calls,
    )
    exec(CELLS["exp-35"], space)
    return space


def run_on(space, cell_id, **changes):
    """셀의 스위치를 켜고 실행한다."""
    switch = MODEL_CELLS[cell_id]
    code = CELLS[cell_id]
    assert f"{switch} = False" in code
    code = code.replace(f"{switch} = False", f"{switch} = True")
    for old, new in changes.items():
        code = code.replace(f"{old} = ", f"{old} = {new}  # ", 1)
    # 노트북처럼 셀에서 바로 await를 쓸 수 있게 한다
    result = eval(compile(code, cell_id, "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT), space)
    if inspect.iscoroutine(result):
        asyncio.run(result)


def write_answers(folder, count=5, error=None, answer="답변"):
    folder.mkdir(parents=True)
    rows = [{"qid": f"V0-F-{i:02}", "answer": answer, "error": error} for i in range(1, count + 1)]
    (folder / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def write_trial(space, folder, **options):
    """지금 설정으로 만든 5문항 확인 결과."""
    write_answers(folder, **options)
    baseline = space["baseline"]
    (folder / "setting.toml").write_bytes(space["SETTING_BYTES"])
    (folder / "prompt.txt").write_text(baseline.SYSTEM_PROMPT, encoding="utf-8")
    (folder / "run_info.json").write_text(json.dumps({
        "question_data": {"sha256": baseline.get_file_sha256(space["QUESTIONS"])},
        "chunk_data": {"sha256": baseline.get_file_sha256(space["STRUCTURE"])},
    }), encoding="utf-8")
    space["latest_demo"] = lambda file, smoke=True: None if smoke else folder


def test_every_switch_is_listed():
    found = {cell_id for cell_id, code in CELLS.items()
             if any(line.startswith(("RUN = ", "REAL = ")) for line in code.splitlines())}
    assert found == MODEL_CELLS.keys()


@pytest.mark.parametrize("cell_id", MODEL_CELLS)
def test_locked_cell_stops_before_any_command(space, cell_id):
    space["ALLOW_MODEL_CALLS"] = False
    with pytest.raises(AssertionError, match="잠겨"):
        run_on(space, cell_id)
    assert space["calls"] == []


@pytest.mark.parametrize("cell_id", ["exp-19", "exp-22", "exp-23", "exp-29", "exp-37"])
@pytest.mark.parametrize(("name", "value", "message"), [
    ("smoke_ok", None, "스모크"),
    ("LOADED", None, "다시 실행"),
    ("CHANGED", "다른 값", "다시 실행"),
    ("SETTING_BYTES", b"top_k = 9", "다시 실행"),
])
def test_stale_state_stops_full_runs(space, cell_id, name, value, message):
    space[name] = value
    with pytest.raises(AssertionError, match=message):
        run_on(space, cell_id)
    assert space["calls"] == []


def test_missing_key_and_index_stop(space):
    space["index_ready"] = lambda collections: False
    with pytest.raises(AssertionError, match="색인이 없습니다"):
        run_on(space, "exp-19")
    space["settings"].openai_api_key = None
    with pytest.raises(AssertionError, match="OPENAI_API_KEY"):
        run_on(space, "exp-19")
    assert space["calls"] == []


def test_only_api_smoke_runs_without_config(space):
    """CONFIG가 비어 있으면 4.2 API 스모크만 부를 수 있다."""
    space.update(CONFIG="", CHANGED="", LOADED=("", "", "V0"), smoke_ok=("", "", "V0"))
    for cell_id in MODEL_CELLS.keys() - {"exp-37"}:
        with pytest.raises(AssertionError, match="CONFIG와 CHANGED"):
            run_on(space, cell_id)
    assert space["calls"] == []
    space["check_model_call"]("API 스모크", "embedding", "llm", "judge", index=False, named=False)


def test_notebook_never_builds_a_paid_index_or_writes_to_the_shared_chroma():
    """색인 명령은 무료 스모크의 demo 색인만 만들고, 스모크 명령은 모두 이 PC의 Chroma를 쓴다."""
    builds = [line.strip() for code in CELLS.values() for line in code.splitlines() if "rag.build_index" in line]
    assert len(builds) == 2
    assert all(line.startswith('cli("src.pipelines.rag.build_index", env=smoke_env())') for line in builds)
    smoke = [line for line in CELLS["exp-15"].splitlines() if line.startswith("cli(")]
    assert len(smoke) == 3 and all(line.endswith("env=smoke_env())") for line in smoke)
    assert not any("index_documents" in code for code in CELLS.values())


def test_full_generation_needs_a_trial(space):
    with pytest.raises(AssertionError, match="5문항 확인이 없습니다"):
        run_on(space, "exp-23")
    assert space["calls"] == []


@pytest.mark.parametrize("options", [{"error": "TimeoutError"}, {"answer": " "}, {"count": 3}])
def test_bad_trial_stops_full_generation(space, tmp_path, options):
    write_trial(space, tmp_path / "trial", **options)
    with pytest.raises(AssertionError):
        run_on(space, "exp-23")
    assert space["calls"] == []


@pytest.mark.parametrize("file", ["setting.toml", "prompt.txt"])
def test_trial_of_other_setting_or_prompt_stops_full_generation(space, tmp_path, file):
    write_trial(space, tmp_path / "trial")
    (tmp_path / "trial" / file).write_text("예전 내용", encoding="utf-8")
    with pytest.raises(AssertionError, match="바뀌었습니다"):
        run_on(space, "exp-23")
    assert space["calls"] == []


def test_good_trial_allows_full_generation(space, tmp_path):
    write_trial(space, tmp_path / "trial")
    run_on(space, "exp-23")
    assert [call[0] for call in space["calls"]] == ["evaluation.generation.baseline"]


def test_trial_check_uses_the_enabled_techniques(space, tmp_path):
    write_trial(space, tmp_path / "trial")   # prompt.txt에 SYSTEM_PROMPT만 있다
    space["settings"].generation = GenerationConfig(history=True)
    with pytest.raises(AssertionError, match="바뀌었습니다"):
        run_on(space, "exp-23")
    assert space["calls"] == []

    baseline = space["baseline"]
    prompt = baseline.prompt_record(baseline.SYSTEM_PROMPT, space["settings"].generation)
    (tmp_path / "trial/prompt.txt").write_text(prompt, encoding="utf-8")
    run_on(space, "exp-23")
    assert len(space["calls"]) == 1


def test_trial_check_reads_edited_technique_files(space, tmp_path, monkeypatch):
    """노트북을 연 뒤에 기법 파일을 고쳐도, 커널에 남은 옛 코드가 아니라 지금 파일과 비교해야 한다."""
    write_trial(space, tmp_path / "trial")
    baseline = space["baseline"]
    space["settings"].generation = GenerationConfig(history=True)
    prompt = baseline.prompt_record(baseline.SYSTEM_PROMPT, space["settings"].generation)
    (tmp_path / "trial/prompt.txt").write_text(prompt, encoding="utf-8")   # 지금 파일로 만든 5문항

    # 커널에 옛 코드가 남은 상태를 흉내 낸다
    compose = sys.modules["evaluation.generation.techniques.compose"]
    monkeypatch.setattr(compose, "prompt_record", lambda base, options: "옛 지시문")
    run_on(space, "exp-23")
    assert len(space["calls"]) == 1


@pytest.mark.parametrize(("options", "changes", "message"), [
    ({"count": 3}, {}, "5문항 중 3개"),
    ({"error": "TimeoutError"}, {}, "오류가 난 답변"),
    ({}, {"BUDGET": 50}, "BUDGET"),
    ({}, {"BUDGET": 0}, "BUDGET"),
])
def test_scoring_stops(space, options, changes, message):
    write_answers(space["EXP"] / "generation", **options)
    with pytest.raises(AssertionError, match=message):
        run_on(space, "exp-29", **changes)
    assert space["calls"] == []


def test_scoring_runs_when_ready(space):
    write_answers(space["EXP"] / "generation")
    run_on(space, "exp-29")
    assert [call[:2] for call in space["calls"]] == [("evaluation.generation", "score")]
