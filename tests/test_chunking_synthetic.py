"""청킹 코드와 실행기의 합성 데이터 테스트. 실제 RFP 원문은 쓰지 않고 같은 구조의 가짜 입력만 쓴다."""
import csv
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "chunking"))

import check_chunks as CC  # noqa: E402
import chunk_baseline as CB  # noqa: E402
import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402

INFO = {"doc_id": "T001", "org": "시험기관", "biz": "시험사업", "doc": "t.pdf", "file_name": "t.pdf",
        "duplicate_doc_ids": [], "duplicate_file_names": []}


def pages_of(*texts):
    return {i + 1: {"doc": "t.pdf", "page": i + 1, "text": t, "tables": []} for i, t in enumerate(texts)}


@pytest.fixture
def rules():
    """검수 판정이 없는 빈 규칙. 판정 기록(rules.log)은 테스트마다 새로 쌓인다."""
    return CS.Rules()


def table_units(pages, rules=None):
    return [u for u in CS.collect(pages, "T001", rules) if u["type"] == "table"]


HEAD = "| 품목명 | 규격값 | 비고사항 |"


# ---------- 표 경계: 머리 행 되풀이 ----------

def test_header_repeat_table_is_split_by_policy(rules):
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    assert len(table_units(pages, rules)) == 2
    assert rules.log[0]["decision"] == "split" and rules.log[0]["auto_reason"] == "머리 행 되풀이"


def test_same_header_different_table_gets_same_decision_as_continuation(rules):
    cont = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    other = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 전혀 | 다른 | 내용 |")
    table_units(cont, rules)
    first = rules.log[-1]["decision"]
    table_units(other, rules)
    assert rules.log[-1]["decision"] == first == "split"        # 머리 행만으로는 이어짐·새 표를 가르지 않고 같은 정책을 쓴다


def test_row_continuation_without_header_repeat_joins(rules):
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", "| 가2 | 나2 | 다2 |\n| 가3 | 나3 | 다3 |")
    units = table_units(pages, rules)
    assert len(units) == 1 and len(units[0]["rows"]) == 4
    assert rules.log[0]["decision"] == "join"


@pytest.mark.parametrize("label", ["사업개요", "SFR-001"])
def test_unit_note_line_is_not_taken_as_header_row(label):
    """표 위 안내 줄(단위·부가세)이 있어도 다음 쪽의 다른 표를 붙이지 않는다."""
    second = "SFR-005" if label == "SFR-001" else label
    body = (f"| {label} | 내용 가 |", f"| {second} | 내용 나 |")
    for note in ("", "(단위: 원)\n"):
        assert len(table_units(pages_of(note + body[0], body[1]))) == 2


def test_column_count_change_splits(rules):
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", "| 가2 | 나2 |")
    assert len(table_units(pages, rules)) == 2 and rules.log[0]["reason"] == "칸 수 다름"


def test_same_pattern_in_two_documents_is_decided_alike():
    """R092형 불일치(같은 모양인데 한쪽만 이어짐)가 없어야 한다."""
    decisions = []
    for _ in range(2):
        rules = CS.Rules()
        table_units(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |"), rules)
        decisions.append(rules.log[0]["decision"])
    assert decisions == ["split", "split"]


def test_override_applies_only_when_input_hash_matches():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    tbl = CS.collect(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |"), "T001")[0]

    def reviewed(digest):
        return CS.Rules(overrides={("T001", 2): {"doc_id": "T001", "next_page": "2", "decision": "join", "input_sha256": digest, "reason": "시험"}})

    same = reviewed(CS.boundary_hash(pages, tbl, HEAD))
    assert len(table_units(pages, same)) == 1 and same.log[0]["source"] == "검수"
    changed = reviewed("0" * 16)
    assert len(table_units(pages, changed)) == 2 and changed.log[0]["source"].startswith("재검수 필요")


def test_importing_the_chunker_reads_no_file_and_keeps_no_shared_state():
    assert not hasattr(CS, "OVERRIDES") and not hasattr(CS, "BOUNDARY_LOG")
    first, second = CS.Rules(), CS.Rules()
    table_units(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", "| 가2 | 나2 | 다2 |"), first)
    assert len(first.log) == 1 and second.log == [] and second.overrides == {}      # 판정 기록은 넘긴 규칙에만 쌓인다


def test_check_counts_table_units_with_the_rules_given_to_chunking():
    """검사가 청킹과 다른 판정으로 표 단위를 세면, 이어 붙인 표가 '여러 청크로 나뉜 것'으로 잘못 세어진다."""
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    tbl = CS.collect(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |"), "T001")[0]
    row = {"doc_id": "T001", "next_page": "2", "decision": "join", "input_sha256": CS.boundary_hash(pages, tbl, HEAD), "reason": "시험"}
    joined = CS.Rules(overrides={("T001", 2): row})
    chunks = CS.chunk_doc(INFO, pages, rules=joined)
    limit = CC.methods()["구조 기반"][1]
    assert CC.check([(INFO, pages)], chunks, limit, joined)["표 단위(이은 표 전체)"] == 1
    assert CC.check([(INFO, pages)], chunks, limit)["표 단위(이은 표 전체)"] == 2          # 판정 없이 세면 두 표로 본다


def test_load_rules_reads_the_given_file_or_fails_when_required(tmp_path, monkeypatch):
    f = tmp_path / "x.csv"
    f.write_text("doc_id,next_page,decision,input_sha256,reason\nT001,2,join,abc,시험\n", encoding="utf-8")
    rules = CS.load_rules(f)
    assert rules.file == f.resolve() and rules.overrides[("T001", 2)]["decision"] == "join" and rules.log == []
    monkeypatch.setattr(CS, "OVERRIDE_FILE", tmp_path / "없는위치" / "boundary_overrides.csv")
    assert CS.load_rules(require_overrides=False).overrides == {}
    with pytest.raises(FileNotFoundError):
        CS.load_rules()


# ---------- 판정 파일 위치 ----------

def _write(path: Path, body: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_override_file_explicit_path_is_used_and_missing_path_fails(tmp_path):
    f = tmp_path / "x.csv"
    _write(f, "a")
    assert CS.find_override_file(f) == f.resolve()
    with pytest.raises(FileNotFoundError):
        CS.find_override_file(tmp_path / "없음.csv")


def test_override_file_default_is_repo_docs_only(tmp_path):
    _write(tmp_path / "data" / "processed" / "boundary_overrides.csv", "x")
    assert CS.find_override_file() == CS.OVERRIDE_FILE
    assert CS.OVERRIDE_FILE.parts[-3:] == ("docs", "chunking", "boundary_overrides.csv")


def test_main_requires_override_file(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "OVERRIDE_FILE", tmp_path / "없는위치" / "boundary_overrides.csv")
    with pytest.raises(FileNotFoundError):
        CS.main(tmp_path)


# ---------- 짧은 꼬리 조각 재균형 ----------

def test_long_table_split_keeps_header_and_balances_tail():
    rows = [f"| 항목{i:02d} | " + "값" * 70 + " | 비고 |" for i in range(1, 12)]
    pages = pages_of(HEAD + "\n" + "\n".join(rows))
    chunks = CS.chunk_doc(INFO, pages, mx=420)
    tables = [c for c in chunks if c["chunk_type"] == "table"]
    assert len(tables) >= 3 and all(c["parent_id"] == tables[0]["parent_id"] for c in tables)
    assert all(HEAD in c["text"] for c in tables)                       # 조각마다 머리 행 반복
    sizes = [len(c["text"]) for c in tables]
    assert min(sizes) >= max(sizes) * 0.5                               # 짧은 꼬리 조각이 남지 않음
    assert all(c["n_chars"] <= 420 for c in tables)
    body = "\n".join(c["text"] for c in tables)
    assert all(f"항목{i:02d}" in body for i in range(1, 12))             # 행 누락 없음


def test_oversized_single_row_is_cut_not_dropped():
    long_row = "| 긴항목 | " + "가나다라마바사아자차" * 60 + " | 끝 |"
    chunks = CS.chunk_doc(INFO, pages_of(HEAD + "\n| 앞1 | 앞2 | 앞3 |\n" + long_row), mx=400)
    body = "".join(c["text"] for c in chunks)
    assert all(body.count(ch) == 60 for ch in "가나다라마바아자차")        # 긴 행의 글자가 하나도 빠지지 않고 겹치지도 않음(머리 글에는 없는 글자)
    assert len([c for c in chunks if "긴항목" in c["text"]]) >= 2
    assert all(c["n_chars"] <= 400 for c in chunks)


# ---------- 쪽을 넘는 요구사항 표 ----------

def requirement_units(pages):
    return [u for u in CS.collect(pages, "T001") if u["type"] == "requirement"]


def pages_in(unit):
    return [row[0] for row in unit["rows"]]


# ---------- 나눌 때 되풀이할 행, 조각을 묶는 부모 ID ----------

def test_repeated_rows_are_header_for_table_and_code_and_name_for_requirement():
    assert CS.repeated_rows({}, {"type": "table", "rows": [], "lead": False}) == [0]
    assert CS.repeated_rows({}, {"type": "table", "rows": [], "lead": True}) == [0, 1]        # 표 위 안내 줄과 머리 행
    lines = ["| 요구사항 분류 | 기능 |", "| 요구사항 고유번호 | SFR-001 |", "| 요구사항 명칭 | 검색 |", "| 상세 설명 | 내용 |"]
    rows, at = [], 0
    for line in lines:
        rows.append((1, at, at + len(line), []))
        at += len(line) + 1
    assert CS.repeated_rows(pages_of("\n".join(lines)), {"type": "requirement", "rows": rows}) == [1, 2]


def test_parent_id_numbers_repeated_requirements_and_split_units():
    number = Counter()
    req = {"type": "requirement", "codes": ["SFR-001"]}
    assert CS.parent_of(INFO, req, 1, number) == "T001:SFR-001"
    assert CS.parent_of(INFO, req, 1, number) == "T001:SFR-001~2"                   # 같은 번호가 또 나온 요구사항
    assert CS.parent_of(INFO, {"type": "table", "codes": []}, 1, number) is None     # 나뉘지 않은 표
    assert CS.parent_of(INFO, {"type": "table", "codes": []}, 3, number) == "T001:표0001"
    assert CS.parent_of(INFO, {"type": "section", "codes": []}, 2, number) == "T001:본문0001"


def test_rows_before_next_requirement_stay_with_previous_one():
    pages = pages_of("| 요구사항 고유번호 | SFR-001 |\n| 정의 | 가 |",
                     "| 세부내용 | 나 |\n| 요구사항 고유번호 | SFR-002 |\n| 정의 | 다 |")
    first, second = requirement_units(pages)
    assert first["codes"] == ["SFR-001"] and pages_in(first) == [1, 1, 2]
    assert second["codes"] == ["SFR-002"] and pages_in(second) == [2, 2]


def test_merged_cells_do_not_break_requirement_continuation():
    pages = pages_of("| 요구사항 고유번호 | SFR-001 |\n| 정의 | 가 |", "| | | 나 |")
    (only,) = requirement_units(pages)
    assert pages_in(only) == [1, 1, 2]


# ---------- 청크 파일 줄바꿈 ----------

def test_chunk_file_uses_same_line_ending_on_every_os(tmp_path):
    C.write(tmp_path / "a.jsonl", [{"n_chars": 1, "text": "가"}])
    assert (tmp_path / "a.jsonl").read_bytes().endswith(b"}\r\n")


# ---------- 읽는 폴더와 쓰는 폴더 (버전) ----------

def _data_folder(root: Path, final: str = C.P.FINAL) -> None:
    """문서 한 개(T001, 한 쪽)짜리 데이터 폴더. final = 최종본과 메타데이터를 둘 폴더."""
    _write(root / final / C.P.FINAL_METADATA, "doc_id,file_name,agency,project_name,duplicate_file_names\nT001,t.pdf,시험기관,시험사업,\n")
    _write(root / final / C.P.FINAL_PAGES, json.dumps({"doc_id": "T001", "doc": "t.pdf", "page": 1, "text": "1. 개요\n본문입니다.", "tables": []},
                                    ensure_ascii=False) + "\n")


def test_chunking_reads_and_writes_the_default_folders(tmp_path, monkeypatch):
    _data_folder(tmp_path)
    assert CB.main(tmp_path) == tmp_path / "data" / "processed" / "baseline_1000_200.jsonl"
    assert CS.main(tmp_path, require_overrides=False) == tmp_path / "data" / "processed" / "structure_chunks.jsonl"
    assert (tmp_path / "data" / "processed" / "chunk_table_boundary_log.csv").exists()
    assert CC.main(tmp_path)["구조 기반"]["누락 글자"] == 0
    assert (tmp_path / "data" / "processed" / "chunk_check.json").exists()


def test_chunking_reads_a_parse_version_and_writes_a_chunk_version_folder(tmp_path):
    _data_folder(tmp_path, "data/parsed/p2")                # 기준 최종본도 기준 메타데이터도 없다
    out = tmp_path / "data" / "processed" / "chunks" / "p2-structure-v3"
    where = {"parse_version": "p2", "chunk_version": "structure-v3"}
    assert CB.main(tmp_path, **where) == out / "baseline_1000_200.jsonl"
    assert CS.main(tmp_path, require_overrides=False, **where) == out / "structure_chunks.jsonl"
    assert CC.main(tmp_path, **where)["기준(1000/200)"]["청크"] == 1
    assert sorted(f.name for f in out.iterdir()) == [
        "baseline_1000_200.jsonl", "chunk_check.json", "chunk_table_boundary_log.csv", "structure_chunks.jsonl", "version.json"]
    assert not (tmp_path / "data" / "processed" / "structure_chunks.jsonl").exists()


def test_chunking_scripts_do_not_overwrite_an_existing_chunk_version(tmp_path):
    """실행기를 거치지 않고 스크립트를 직접 불러도, 이미 만든 버전은 바뀌지 않는다."""
    _data_folder(tmp_path)
    made = {CB: CB.main(tmp_path, chunk_version="structure-v3"),            # 같은 버전 폴더에 두 스크립트가 차례로 쓴다
            CS: CS.main(tmp_path, require_overrides=False, chunk_version="structure-v3")}
    for script, sizes in ((CB, ()), (CS, (600, 600))):                        # 기준선 청크는 길이가 파일 이름에 들어 있어 같은 길이로 다시 부른다
        before = made[script].read_bytes()
        with pytest.raises(SystemExit) as e:
            script.main(tmp_path, *sizes, chunk_version="structure-v3")
        assert "덮어쓰지 않는다" in str(e.value.code) and made[script].read_bytes() == before
    CS.main(tmp_path, require_overrides=False)
    CS.main(tmp_path, require_overrides=False)                              # 기준 자리는 다시 만들 수 있다


def test_check_uses_the_lengths_given_to_chunking(tmp_path):
    text = {"chunk_type": "text"}
    assert CC.methods()["구조 기반"][1](text) == CS.MAX and CC.methods()["구조 기반"][1]({"chunk_type": "requirement"}) == CS.MAX_REQ
    assert CC.methods(1500, 2400)["구조 기반"][1](text) == 1500 and CC.methods(1500, 2400)["구조 기반"][1]({"chunk_type": "requirement"}) == 2400
    _write(tmp_path / C.P.METADATA_98, "doc_id,file_name,agency,project_name,duplicate_file_names\nT001,t.pdf,시험기관,시험사업,\n")
    _write(tmp_path / C.INPUT, json.dumps({"doc_id": "T001", "doc": "t.pdf", "page": 1, "text": "1. 개요\n" + "가나다라 " * 280, "tables": []},
                                           ensure_ascii=False) + "\n")
    CB.main(tmp_path, chunk_version="long")
    path = CS.main(tmp_path, 1500, require_overrides=False, chunk_version="long")
    assert max(c["n_chars"] for c in C.read_jsonl(path)) > CS.MAX            # 기본 상한보다 긴, 정상인 청크
    assert CC.main(tmp_path, chunk_version="long", mx=1500)["구조 기반"]["길이 상한 초과"] == 0
    with pytest.raises(SystemExit, match="max: 만들 때 1500, 지금 1000"):      # 길이를 넘기지 않으면 정상 청크를 오류로 세기 전에 멈춘다
        CC.main(tmp_path, chunk_version="long")


# ---------- 출처 기록 (version.json) ----------

def _record(path: Path) -> dict:
    return json.loads((path.parent / "version.json").read_text(encoding="utf-8"))


def test_record_tells_apart_two_versions_that_share_a_folder_name(tmp_path):
    """--parse-version p2 --chunk-version structure-v3 과 --chunk-version p2-structure-v3 은 같은 폴더에 쓴다."""
    made = {}
    for name, final, where in (("a", "data/parsed/p2", {"parse_version": "p2", "chunk_version": "structure-v3"}),
                               ("b", C.P.FINAL, {"chunk_version": "p2-structure-v3"})):
        _data_folder(tmp_path / name, final)
        path = CS.main(tmp_path / name, require_overrides=False, **where)
        made[name] = path.relative_to(tmp_path / name), _record(path)["parse_version"], _record(path)["chunk_version"]
    assert made["a"][0] == made["b"][0]
    assert made["a"][1:] == ("p2", "structure-v3") and made["b"][1:] == (None, "p2-structure-v3")


def test_record_has_the_lengths_inputs_and_output_of_the_chunks(tmp_path):
    _data_folder(tmp_path)
    path = CS.main(tmp_path, 600, 900)
    made = _record(path)
    assert (made["method"], made["max"], made["max_req"]) == ("structure_v2", 600, 900)
    assert made["inputs"] == {C.PAGES: C.file_sha256(tmp_path / C.INPUT), C.METADATA: C.metadata_digest(tmp_path / C.META),
                              C.OVERRIDES: C.text_sha256(CS.OVERRIDE_FILE)}
    assert made["output"] == {C.CHUNKS: {"sha256": C.file_sha256(path), "chunks": len(C.read_jsonl(path))}}
    before = (path.parent / "version.json").read_bytes()
    CS.main(tmp_path, 600, 900)
    assert (path.parent / "version.json").read_bytes() == before             # 다시 만들면 기록도 같다


def test_check_stops_when_the_parsed_pages_changed_after_chunking(tmp_path):
    """버전 없이 다시 파싱하면 기준 최종본이 바뀐다. 그 전에 만든 청크를 새 최종본과 대조하지 않는다."""
    _data_folder(tmp_path)
    CB.main(tmp_path, chunk_version="structure-v3")
    CS.main(tmp_path, chunk_version="structure-v3")
    pages = tmp_path / C.INPUT
    before = pages.read_text(encoding="utf-8")
    pages.write_text(before.replace("본문입니다", "본문이다"), encoding="utf-8")
    with pytest.raises(SystemExit, match=C.PAGES):
        CC.main(tmp_path, chunk_version="structure-v3")
    pages.write_text(before, encoding="utf-8")
    assert CC.main(tmp_path, chunk_version="structure-v3")["구조 기반"]["누락 글자"] == 0


def test_check_still_reads_a_folder_made_before_the_record_existed(tmp_path):
    _data_folder(tmp_path)
    CB.main(tmp_path)
    (CS.main(tmp_path).parent / "version.json").unlink()
    assert CC.main(tmp_path)["구조 기반"]["누락 글자"] == 0


@pytest.mark.parametrize("failure", ["git 이 없음", "저장소가 아님"])
def test_chunking_works_without_git_and_leaves_the_commit_empty(tmp_path, monkeypatch, failure):
    def no_git(*args, **kwargs):
        if failure == "git 이 없음":
            raise FileNotFoundError("git")
        return C.subprocess.CompletedProcess(args, 128, stdout="", stderr="fatal: not a git repository")

    _data_folder(tmp_path)
    monkeypatch.setattr(C.subprocess, "run", no_git)
    made = _record(CS.main(tmp_path))
    assert made["commit"] is None and made["uncommitted_changes"] is None


def test_version_names_decide_the_folders():
    P = C.P
    assert (P.final_dir(), P.chunk_dir()) == ("data/parsed/final", "data/processed")              # 기준 자리
    assert P.final_dir("p2") == "data/parsed/p2"
    assert P.chunk_dir(None, "structure-v3") == "data/processed/chunks/structure-v3"              # 기준 파싱본의 청크
    assert P.chunk_dir("p2", "structure-v3") == "data/processed/chunks/p2-structure-v3"           # 이름에 파싱 버전을 남긴다


@pytest.mark.parametrize("parse_version, chunk_version, word", [
    ("p2", None, "기준 청크"),                 # 기준이 아닌 파싱본의 청크는 기준 자리에 쓰지 못한다
    ("final", "structure-v3", "기준 파싱본"),   # 기준 폴더 이름은 버전 이름으로 못 쓴다
    ("P2", "structure-v3", "영문 소문자"),
    (None, "../밖", "영문 소문자"),             # 폴더 밖으로 나가는 이름
    (None, "a/b", "영문 소문자"),
])
def test_bad_version_names_are_refused(parse_version, chunk_version, word):
    with pytest.raises(ValueError, match=word):
        C.P.chunk_dir(parse_version, chunk_version)


# ---------- 실행기 ----------

def _runner():
    spec = importlib.util.spec_from_file_location("run_pipeline_under_test", ROOT / "src" / "pipelines" / "run_pipeline.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("argv, word", [([], "rfp_parsed_final.jsonl"), (["--reparse"], "originals")])
def test_runner_stops_when_input_is_missing(tmp_path, argv, word):
    with pytest.raises(SystemExit) as e:
        _runner().main(["--root", str(tmp_path), *argv])
    assert word in str(e.value.code)


def test_runner_passes_final_folder_and_ocr_threshold_to_the_scripts(tmp_path, monkeypatch):
    R = _runner()
    called = []
    monkeypatch.setattr(R, "run", lambda root, script, *a: called.append((script.stem, a)))
    monkeypatch.setattr(R.shutil, "copy2", lambda *a: None)
    _raw_folders(tmp_path, R, monkeypatch)
    R.parse(tmp_path, "lib", tmp_path / "trial", 20)
    args = dict(called)
    assert args["build_tables_html"] == (1, 1) and args["make_doc_ids"] == ("--check",)      # 번호표의 끝 번호까지. 번호는 매기지 않고 대조만
    assert args["ocr_empty_pages"] == ("lib", 20)
    assert args["build_final"] == (tmp_path / "trial",)
    assert args["build_metadata"] == args["apply_team_decisions"] == (tmp_path / "trial",)   # 그 최종본의 메타데이터를 같은 폴더에. 기준 메타데이터는 덮어쓰지 않는다
    called.clear()
    R.parse(tmp_path, "lib")
    args = dict(called)
    assert args["ocr_empty_pages"] == ("lib",) and args["build_final"] == args["build_metadata"] == args["apply_team_decisions"] == ()


def test_runner_needs_more_than_a_parse_version(tmp_path):
    with pytest.raises(SystemExit) as e:
        _runner().main(["--root", str(tmp_path), "--parse-version", "p2"])
    assert "--chunk-version" in str(e.value.code) and "--reparse" in str(e.value.code)


def test_runner_refuses_bad_version_names(tmp_path):
    with pytest.raises(SystemExit) as e:
        _runner().main(["--root", str(tmp_path), "--chunk-version", "../밖"])
    assert "영문 소문자" in str(e.value.code)


def test_runner_does_not_write_into_an_existing_version_folder(tmp_path):
    _data_folder(tmp_path)
    _write(tmp_path / "data" / "processed" / "chunks" / "structure-v3" / "structure_chunks.jsonl", "{}\n")
    with pytest.raises(SystemExit) as e:
        _runner().main(["--root", str(tmp_path), "--chunk-version", "structure-v3"])
    assert "이미 있는 버전 폴더" in str(e.value.code) and "structure-v3" in str(e.value.code)


def _raw_folders(root: Path, R, monkeypatch) -> None:
    """다시 파싱할 수 있는 입력: 문서 하나(원본·PDF)와 그 문서가 적힌 번호표."""
    import make_doc_ids as M
    for name, doc in ((R.P.PDF, "a.pdf"), (R.P.ORIGINALS, "a.hwp")):
        _write(root / name / doc, doc)
    _write(root / R.P.DOCUMENT_LIST, "x")
    M.save_rows(root / R.P.DOC_IDS, [{"doc_id": "001", "doc": "a", "original_file": "a.hwp", "original_sha256": M.sha(root / R.P.ORIGINALS / "a.hwp")}])
    monkeypatch.setattr(R.P, "DOC_IDS_SHA256", M.sha(root / R.P.DOC_IDS))


@pytest.mark.parametrize("broken, said", [
    (lambda root, P: (root / P.PDF / "a.pdf").rename(root / P.PDF / ".gitkeep"), "PDF 없음: 001 a"),       # 저장소에 올라 있는 빈 폴더와 같은 모습
    (lambda root, P: _write(root / P.ORIGINALS / "a.hwp", "다른 내용"), "원본 내용이 번호표와 다름: 001 a"),
    (lambda root, P: (root / P.DOC_IDS).unlink(), "문서 번호표가 없음"),
    (lambda root, P: _write(root / P.DOC_IDS, "doc_id,doc,original_file,original_sha256\n"), "팀이 정한 것과 다름"),
])
def test_runner_does_not_reparse_when_the_inputs_do_not_match_the_number_table(tmp_path, monkeypatch, broken, said):
    R = _runner()
    _raw_folders(tmp_path, R, monkeypatch)
    broken(tmp_path, R.P)
    _write(tmp_path / R.P.PAGES, "기존 결과\n")
    monkeypatch.setattr(R, "parse", lambda *a: pytest.fail("입력이 맞지 않는데 파싱을 시작했다"))
    with pytest.raises(SystemExit) as e:
        R.main(["--root", str(tmp_path), "--reparse", "--ocr-lib", "lib"])
    assert said in str(e.value.code)
    assert (tmp_path / R.P.PAGES).read_text(encoding="utf-8") == "기존 결과\n"


def test_runner_parses_only_when_a_parse_version_has_no_chunk_version(tmp_path, monkeypatch):
    R = _runner()
    _raw_folders(tmp_path, R, monkeypatch)
    parsed, chunked = [], []
    monkeypatch.setattr(R, "parse", lambda root, lib, final, min_chars: parsed.append(final))
    monkeypatch.setattr(R, "chunk", lambda *a: chunked.append(a))
    R.main(["--root", str(tmp_path), "--reparse", "--ocr-lib", "lib", "--parse-version", "p2"])
    assert parsed == [tmp_path.resolve() / "data" / "parsed" / "p2"] and chunked == []
    R.main(["--root", str(tmp_path), "--reparse", "--ocr-lib", "lib", "--parse-version", "p2", "--chunk-version", "structure-v3"])
    assert chunked == [(tmp_path.resolve(), "p2", "structure-v3", None)]


def test_runner_needs_the_metadata_of_the_parse_version_it_chunks(tmp_path, monkeypatch):
    R = _runner()
    monkeypatch.setattr(R, "chunk", lambda *a: pytest.fail("메타데이터가 없는데 청킹을 시작했다"))
    _data_folder(tmp_path)                                 # 기준 폴더에는 다 있다
    _write(tmp_path / "data/parsed/p2" / R.P.FINAL_PAGES, "{}\n")
    with pytest.raises(SystemExit) as e:
        R.main(["--root", str(tmp_path), "--parse-version", "p2", "--chunk-version", "structure-v3"])
    assert "data/parsed/p2/metadata_98.csv" in str(e.value.code)


def test_runner_warns_when_reparsing_without_the_files_that_fill_the_metadata(tmp_path, monkeypatch, capsys):
    R = _runner()
    _raw_folders(tmp_path, R, monkeypatch)
    monkeypatch.setattr(R, "parse", lambda *a: None)
    argv = ["--root", str(tmp_path), "--reparse", "--ocr-lib", "lib", "--parse-version", "p2"]
    _write(tmp_path / R.P.KEYWORDS, "x")
    R.main(argv)
    said = capsys.readouterr().out
    assert "경고" in said and R.P.G2B_VALUES in said and R.P.CORRECTIONS in said and R.P.KEYWORDS not in said
    for name in (R.P.G2B_VALUES, R.P.CORRECTIONS):
        _write(tmp_path / name, "x")
    R.main(argv)
    assert "경고" not in capsys.readouterr().out


def test_runner_passes_chunk_lengths_to_the_script_that_makes_and_the_one_that_checks(tmp_path, monkeypatch):
    R = _runner()
    called = []
    monkeypatch.setattr(R, "run", lambda root, script, *a: called.append((script.stem, a)))
    with pytest.raises(FileNotFoundError):
        R.chunk(tmp_path, None, "long", [1500, 2400])
    where = ("--chunk-version", "long")
    assert called == [("chunk_baseline", where), ("chunk_structure", (1500, 2400, *where)), ("check_chunks", (1500, 2400, *where))]
    for argv in (["--chunk-max", "1500"], ["--chunk-max", "1", "2", "3", "--chunk-version", "long"]):   # 기준 청크는 기본 길이로만
        with pytest.raises(SystemExit) as e:
            R.main(["--root", str(tmp_path), *argv])
        assert "--chunk-version" in str(e.value.code)


def test_runner_passes_version_names_to_the_chunking_scripts(tmp_path, monkeypatch):
    R = _runner()
    called = []
    monkeypatch.setattr(R, "run", lambda root, script, *a: called.append((script.stem, a)))
    with pytest.raises(FileNotFoundError):                # 청크 파일이 없으니 해시를 찍다 멈춘다
        R.chunk(tmp_path, "p2", "structure-v3")
    assert called == [(s, ("--parse-version", "p2", "--chunk-version", "structure-v3"))
                      for s in ("chunk_baseline", "chunk_structure", "check_chunks")]
    called.clear()
    with pytest.raises(FileNotFoundError):
        R.chunk(tmp_path)
    assert [a for _, a in called] == [(), (), ()]         # 버전을 주지 않으면 기준 폴더를 읽고 쓴다
    assert R.P is C.P                                      # 실행기와 청킹이 같은 경로 파일(data_paths)을 읽는다
    assert C.P.BASELINE_CHUNKS == f"baseline_{CB.SIZE}_{CB.OVERLAP}.jsonl"    # 이름의 숫자는 기준선 청킹의 길이 값


def test_runner_calls_only_existing_scripts_and_stops_at_first_failure(tmp_path, monkeypatch):
    R = _runner()
    called = []
    monkeypatch.setattr(R, "run", lambda root, script, *a: called.append(script))
    monkeypatch.setattr(R.shutil, "copy2", lambda *a: None)
    _raw_folders(tmp_path, R, monkeypatch)
    R.parse(tmp_path, "lib")
    with pytest.raises(FileNotFoundError):                # 청크 파일이 없으니 해시를 찍다 멈춘다
        R.chunk(tmp_path)
    assert called and all(s.is_file() for s in called)
    monkeypatch.undo()
    with pytest.raises(SystemExit) as e:
        R.run(tmp_path, ROOT / "src" / "pipelines" / "없는_스크립트.py")
    assert e.value.code == 1
