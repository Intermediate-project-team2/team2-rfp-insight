"""HWP 직접 파싱: 노트북 01의 함수 정의를 그대로 가져와 실행한다 (코드를 복사해 고치지 않는다)."""
import ast
import json
import time

import olefile

from .measure import norm, once
from .paths import HWP_NOTEBOOK, nfc


def _is_setting(node):
    """대문자 상수 대입인지 (경로 찾기용 ROOT·RAW 는 제외)."""
    targets = [e for t in node.targets for e in (t.elts if isinstance(t, ast.Tuple) else [t])]
    if not all(isinstance(t, ast.Name) for t in targets):  # FILLS[:] = … 같은 실행문 제외
        return False
    names = [t.id for t in targets]
    return bool(names) and all(n.isupper() and n not in ("ROOT", "RAW", "SAVE") or n == "nfc" for n in names)


def load_parser(notebook=HWP_NOTEBOOK):
    """노트북 01에서 import·함수·클래스·상수만 실행해 이름 공간을 돌려준다."""
    cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
    space = {}
    for cell in cells:
        if cell["cell_type"] != "code":
            continue
        for node in ast.parse("".join(cell["source"])).body:
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef)) or (
                    isinstance(node, ast.Assign) and _is_setting(node)):
                exec(compile(ast.Module([node], []), str(notebook), "exec"), space)
    return space


def raw_tables(space, path):
    """파일의 표 기록 전부를 (격자, 병합 여부, 안쪽 표 여부)로. 일정표·도식 변환 전의 구조."""
    out = []
    space["FILLS"][:] = space["read_fills"](path)
    for section in space["read_sections"](path):
        for ctrl in space["find_tables"](space["build_tree"](space["iter_records"](section)), []):
            grid, cells, _ = space["table_grid"](ctrl)
            out.append({"grid": grid,
                        "merged": any(rs > 1 or cs > 1 for _, _, rs, cs, _ in cells),
                        "nested": bool(space["find_tables"](ctrl.children, []))})
    return out


def raw_text(space, path):
    """본문 구역의 모든 문단 기록 글 (파서의 선별을 거치기 전, 머리말 포함)."""
    out = []
    for section in space["read_sections"](path):
        for r in space["iter_records"](section):
            if r.tag == space["PARA_TEXT"]:
                out.append("".join(x for x in space["decode_text"](r.data) if x))
    return "\n".join(out)


def embedded_files(path):
    """HWP 안에 첨부된 그림 등 파일 수 (BinData)."""
    with olefile.OleFileIO(str(path)) as ole:
        return sum(s[0] == "BinData" for s in ole.listdir())


def dedup_inner(blocks):
    """안쪽 표를 바깥 칸에 한 줄로 펼칠 때 병합 값이 반복되지 않게 한 blocks_to_text."""
    return " ".join(v if k == "text" else " / ".join(once(v)) for k, v in blocks).strip()


def block_chars(blocks):
    """블록 전체의 글자 수 (바깥 표의 병합 반복은 제외)."""
    return sum(len(norm(x)) for k, v in blocks for x in (once(v) if k == "table" else [v]))


def parse_document(space, path):
    """HWP 한 건: 블록(글·표), 표 기록, 첨부 수, 걸린 시간. 목차는 PDF 쪽과 맞추려고 남긴다.

    시간은 노트북 01의 파서를 그대로 실행해 잰다. 비교에 쓰는 결과는 안쪽 표의 병합 값 반복을 없앤
    두 번째 실행에서 얻고, 두 결과의 글자 수 차이를 '안쪽표반복글자'로 남긴다.
    """
    t0 = time.perf_counter()
    as_is = space["parse_hwp"](path, remove_toc=False)
    seconds = time.perf_counter() - t0
    original = space["blocks_to_text"]
    space["blocks_to_text"] = dedup_inner
    try:
        blocks = space["parse_hwp"](path, remove_toc=False)
        tables = raw_tables(space, path)
    finally:
        space["blocks_to_text"] = original
    return {"blocks": blocks, "tables": tables, "files": embedded_files(path), "raw": raw_text(space, path), "seconds": seconds,
            "repeated": block_chars(as_is) - block_chars(blocks)}


def parse_all(paths):
    """{NFC 파일명(확장자 제외): 결과}. 실패한 문서는 오류 문구를 남기고 계속한다."""
    space = load_parser()
    results, errors = {}, {}
    for path in paths:
        try:
            results[nfc(path.stem)] = parse_document(space, path)
        except Exception as e:  # 한 문서의 실패가 전체를 멈추지 않게
            errors[nfc(path.stem)] = repr(e)
    return results, errors, space
