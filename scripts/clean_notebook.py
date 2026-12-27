"""실험 노트북을 커밋할 수 있게 정리한다. 숫자만 나오는 셀의 출력은 남기고 나머지 출력은 지운다.

실행: 노트북을 저장한 뒤 저장소 루트에서
    python scripts/clean_notebook.py notebooks/02-top-k-9.ipynb

- 남기는 출력: KEEP_CELLS의 셀(설정 표, 검색 점수, 채점 요약, 실험 비교). 셀 코드가 템플릿과 다르면
  무엇을 출력하는지 알 수 없으므로 지운다.
- 지우는 출력: 그 밖의 모든 셀, 경고(stderr), 오류가 난 셀 전체. RFP 내용이나 개인 PC의 경로가 남을 수 있다.
- 출력을 남긴 셀에는 코드의 해시(CODE_HASH)를 적는다. 정리한 뒤 셀 코드를 고치면 해시가 달라져 검사에서 걸린다.
  템플릿을 나중에 고쳐도, 전에 정리한 노트북은 해시로 확인하므로 출력이 그대로 남는다.
- ALLOW_MODEL_CALLS, RUN, REAL의 True를 False로 되돌린다. 결과 폴더가 없는 사람이 전체 실행을 해도 모델을 부르지 않게 한다.

tests/test_notebook_outputs.py가 같은 규칙(find_problems)으로 커밋한 노트북을 검사한다.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = "notebooks/experiment_template.ipynb"
# 출력을 남기는 템플릿 셀의 ID. 노트북을 복사해도 ID는 그대로다. RFP 내용과 PC 경로를 출력하지 않는 셀만 넣는다
KEEP_CELLS = {
    "exp-03": "1장 설정 표",
    "exp-20": "6장 검색 점수",
    "exp-30": "8장 채점 요약",
    "exp-32": "9장 검색 비교",
    "exp-38": "9장 근거 Recall 비교",
    "exp-33": "9장 생성 비교",
}
# 이 규칙을 쓰지 않는 노트북. 건수·해시·통계, 서식 이름만 출력하고 RFP 본문이 없는지 리뷰에서 확인한 것만 넣는다
EXEMPT = {"notebooks/pipeline/pipeline_end_to_end.ipynb", "notebooks/parsing_v2_evidence.ipynb", "notebooks/rhwp_pdf_loss.ipynb"}
SWITCH_ON = re.compile(r"^((?:ALLOW_MODEL_CALLS|RUN|REAL)\s*=\s*)True\b", re.MULTILINE)
CODE_HASH = "clean_code_sha256"   # 셀 metadata의 key. 출력을 남길 때의 셀 코드


def _source(cell: dict) -> str:
    return "".join(cell["source"])   # 줄 목록이거나 글자 하나다


def _code_hash(cell: dict) -> str:
    return hashlib.sha256(_source(cell).encode("utf-8")).hexdigest()


def _safe_outputs(cell: dict) -> list[dict]:
    """경고에는 파일 경로가 나오므로 뺀다. 오류가 난 셀은 일반 출력에도 오류 추적이 찍히므로 모두 뺀다."""
    if any(output["output_type"] == "error" for output in cell["outputs"]):
        return []
    return [output for output in cell["outputs"] if output.get("name") != "stderr"]


def find_problems(notebook: dict, is_template: bool = False) -> list[str]:
    """커밋하면 안 되는 것. 몇 번째 셀(1부터, 마크다운 셀 포함)인지만 알리고 출력 내용은 넣지 않는다."""
    problems = []
    for number, cell in enumerate(notebook["cells"], start=1):
        if cell["cell_type"] != "code":
            continue
        keep = not is_template and cell.get("id") in KEEP_CELLS
        if cell["outputs"] and not (keep and _safe_outputs(cell) == cell["outputs"]):
            problems.append(f"{number}번째 셀: 지워야 하는 출력")
        elif cell["outputs"] and cell["metadata"].get(CODE_HASH) != _code_hash(cell):
            problems.append(f"{number}번째 셀: 정리하지 않았거나, 정리한 뒤 코드를 고친 셀의 출력")
        if SWITCH_ON.search(_source(cell)):
            problems.append(f"{number}번째 셀: ALLOW_MODEL_CALLS, RUN 또는 REAL이 True")
    return problems


def clean(notebook: dict, template: dict | None) -> list[str]:
    """notebook을 바로 고치고, 바꾼 내용을 돌려준다. template이 None이면(템플릿 자신) 모든 출력을 지운다."""
    originals = {cell.get("id"): _source(cell) for cell in template["cells"]} if template else {}
    changes = []
    for number, cell in enumerate(notebook["cells"], start=1):
        if cell["cell_type"] != "code":
            continue
        cell_id = cell.get("id")
        code_hash = _code_hash(cell)
        same = template is not None and cell_id in KEEP_CELLS and (
            originals.get(cell_id) == _source(cell) or cell["metadata"].get(CODE_HASH) == code_hash)
        kept = _safe_outputs(cell) if same else []
        if len(kept) < len(cell["outputs"]):
            edited = template is not None and cell_id in KEEP_CELLS and not same
            changes.append(f"{number}번째 셀: 출력 지움" + (" (셀 코드가 템플릿과 다름)" if edited else ""))
        cell["outputs"] = kept
        if kept:
            if cell["metadata"].get(CODE_HASH) != code_hash:
                cell["metadata"][CODE_HASH] = code_hash
                changes.append(f"{number}번째 셀: 출력을 남기고 코드 해시를 적음")
        else:
            cell["execution_count"] = None
            cell["metadata"].pop(CODE_HASH, None)
        source, count = SWITCH_ON.subn(r"\1False", _source(cell))
        if count:
            cell["source"] = source.splitlines(keepends=True)
            changes.append(f"{number}번째 셀: 스위치(ALLOW_MODEL_CALLS, RUN, REAL)를 False로 바꿈")
    return changes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="실험 노트북을 커밋할 수 있게 정리한다")
    parser.add_argument("notebooks", type=Path, nargs="+", help="정리할 노트북. 예: notebooks/02-top-k-9.ipynb")
    args = parser.parse_args(argv)

    template_path = ROOT / TEMPLATE
    for path in args.notebooks:
        if not path.is_file():
            parser.error(f"노트북이 없습니다: {path}")
        if path.resolve() in {ROOT / name for name in EXEMPT}:
            parser.error(f"출력을 남기기로 한 노트북이라 정리하지 않습니다: {path}")
    template = json.loads(template_path.read_text(encoding="utf-8"))
    for path in args.notebooks:
        notebook = json.loads(path.read_text(encoding="utf-8"))
        changes = clean(notebook, None if path.resolve() == template_path else template)
        if changes:
            # Jupyter와 VS Code가 저장하는 모양(들여쓰기 1칸, 마지막 줄바꿈)과 같게 쓴다
            path.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"{path}: " + ("정리함" if changes else "바꿀 것 없음"))
        for change in changes:
            print(f"  {change}")
        kept = [KEEP_CELLS[c["id"]] for c in notebook["cells"] if c.get("outputs")]
        print("  남긴 출력: " + (", ".join(kept) or "없음"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
