"""커밋하는 노트북에 남으면 안 되는 출력이 없는지 검사한다. 규칙은 scripts/clean_notebook.py에 있다.

작업 중인 파일이 아니라 Git에 올린(git add) 내용을 읽는다. 그래서 노트북을 실행해 보는 동안에는 실패하지 않고,
git add 뒤에 실행하면 커밋하기 전에 확인할 수 있다.
"""

import json
import subprocess

import pytest

from scripts.clean_notebook import CODE_HASH, EXEMPT, KEEP_CELLS, ROOT, TEMPLATE, clean, find_problems, main

TABLE = {"output_type": "execute_result", "data": {"text/plain": ["0.5"]}, "metadata": {}, "execution_count": 1}
ERROR = {"output_type": "error", "ename": "ValueError", "evalue": "x", "traceback": ["/Users/me/x.py"]}
WARNING = {"output_type": "stream", "name": "stderr", "text": ["/Users/me/x.py: warning"]}


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def _template() -> dict:
    return json.loads((ROOT / TEMPLATE).read_text(encoding="utf-8"))


def _executed() -> dict:
    """템플릿을 복사해 모든 코드 셀을 실행한 것처럼 만든 노트북."""
    notebook = _template()
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            cell["outputs"] = [dict(TABLE)]
            cell["execution_count"] = 1
            cell["source"] = "".join(cell["source"]).replace("RUN = False", "RUN = True").splitlines(keepends=True)
    return notebook


def _cell(notebook: dict, cell_id: str) -> dict:
    return next(cell for cell in notebook["cells"] if cell["id"] == cell_id)


def test_keep_cells_exist_in_template():
    assert KEEP_CELLS.keys() <= {cell["id"] for cell in _template()["cells"]}


def test_clean_keeps_only_number_cells_and_turns_run_off():
    notebook = _executed()
    assert find_problems(notebook)
    clean(notebook, _template())
    assert {cell["id"] for cell in notebook["cells"] if cell.get("outputs")} == KEEP_CELLS.keys()
    assert not any("RUN = True" in "".join(cell["source"]) for cell in notebook["cells"])
    assert find_problems(notebook) == []
    assert clean(notebook, _template()) == []


@pytest.mark.parametrize(("output", "kept"), [
    (ERROR, []),   # 명령이 실패하면 일반 출력에도 경로가 든 오류 추적이 찍히므로 셀 전체를 지운다
    (WARNING, [TABLE]),
])
def test_error_and_warning_are_removed_from_number_cells(output, kept):
    notebook = _template()
    _cell(notebook, "exp-32")["outputs"] = [TABLE, output]
    assert find_problems(notebook)
    clean(notebook, _template())
    assert _cell(notebook, "exp-32")["outputs"] == kept
    assert find_problems(notebook) == []


def test_number_cell_that_was_not_cleaned_is_found():
    notebook = _template()
    _cell(notebook, "exp-32")["outputs"] = [TABLE]
    assert find_problems(notebook)


def test_number_cell_edited_after_clean_is_found():
    notebook = _executed()
    clean(notebook, _template())
    _cell(notebook, "exp-32")["source"].append("\nprint(question)")
    assert find_problems(notebook)
    clean(notebook, _template())
    cell = _cell(notebook, "exp-32")
    assert cell["outputs"] == [] and CODE_HASH not in cell["metadata"]


def test_cleaned_output_survives_template_change():
    notebook = _executed()
    clean(notebook, _template())
    newer = _template()
    _cell(newer, "exp-32")["source"].append("\n# 나중에 고친 템플릿")
    assert clean(notebook, newer) == []
    assert _cell(notebook, "exp-32")["outputs"] == [TABLE]


def test_model_call_lock_is_turned_off():
    notebook = _template()
    cell = _cell(notebook, "exp-02")
    cell["source"] = "".join(cell["source"]).replace("ALLOW_MODEL_CALLS = False", "ALLOW_MODEL_CALLS = True")
    assert find_problems(notebook)
    clean(notebook, _template())
    assert "ALLOW_MODEL_CALLS = False" in "".join(cell["source"])


def test_output_of_edited_number_cell_is_removed():
    notebook = _executed()
    _cell(notebook, "exp-20")["source"].append("\nprint(question)")
    clean(notebook, _template())
    assert _cell(notebook, "exp-20")["outputs"] == []


def test_template_keeps_no_output():
    notebook = _template()
    _cell(notebook, "exp-32")["outputs"] = [TABLE]
    assert find_problems(notebook, is_template=True)
    clean(notebook, None)
    assert find_problems(notebook, is_template=True) == []


def test_exempt_notebook_is_not_touched():
    path = ROOT / next(iter(EXEMPT))
    before = path.read_bytes()
    with pytest.raises(SystemExit):
        main([str(path)])
    assert path.read_bytes() == before


def test_v1_trim_notebook_is_saved_without_rfp_text():
    """SHOW_TEXT 를 켜고 실행하면 출력에 RFP 본문이 들어간다. 정리 규칙을 쓰지 않는 노트북이라 여기서 따로 막는다."""
    path = "notebooks/v1_trim_changes.ipynb"
    saved = _git("ls-files", "--", path) and _git("show", f":{path}") or (ROOT / path).read_bytes()   # 아직 Git 에 올리지 않았으면 파일을 읽는다
    cells = [cell for cell in json.loads(saved)["cells"] if cell["cell_type"] == "code"]
    assert sum("SHOW_TEXT = False" in "".join(cell["source"]) for cell in cells) == 1
    assert not [cell["id"] for cell in cells if 'class=\\"rfp-text' in json.dumps(cell["outputs"])]


def test_committed_notebooks_are_clean():
    # -z: 한글 파일 이름을 바꾸지 않고 그대로 받는다
    paths = [p for p in _git("ls-files", "-z", "--", "*.ipynb").decode("utf-8").split("\0") if p]
    found = [f"{path} {problem}" for path in paths if path not in EXEMPT
             for problem in find_problems(json.loads(_git("show", f":{path}")), path == TEMPLATE)]
    assert not found, ("노트북을 정리하고 다시 git add 하세요: python scripts/clean_notebook.py {노트북}\n"
                       + "\n".join(found))
