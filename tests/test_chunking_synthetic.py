"""청킹 코드와 실행기의 합성 데이터 테스트. 실제 RFP 원문은 쓰지 않고 같은 구조의 가짜 입력만 쓴다."""
import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "chunking"))

import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402

INFO = {"doc_id": "T001", "org": "시험기관", "biz": "시험사업", "doc": "t.pdf", "file_name": "t.pdf",
        "duplicate_doc_ids": [], "duplicate_file_names": []}


def pages_of(*texts):
    return {i + 1: {"doc": "t.pdf", "page": i + 1, "text": t, "tables": []} for i, t in enumerate(texts)}


def no_overrides(overrides=None):
    """검수 판정이 없는(또는 준 것만 있는) 규칙. 판정 기록(log)은 이 객체에 쌓인다."""
    return CS.Rules(overrides=overrides or {}, not_titles=CS.load_not_titles())


def table_units(pages, rules=None):
    return [u for u in CS.collect(pages, "T001", rules or no_overrides()) if u["type"] == "table"]


HEAD = "| 품목명 | 규격값 | 비고사항 |"


# ---------- 표 경계: 머리 행 되풀이 ----------

def test_header_repeat_table_is_split_by_policy():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    rules = no_overrides()
    assert len(table_units(pages, rules)) == 2
    assert rules.log[0]["decision"] == "split" and rules.log[0]["auto_reason"] == "머리 행 되풀이"


def test_same_header_different_table_gets_same_decision_as_continuation():
    cont = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    other = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 전혀 | 다른 | 내용 |")
    rules = no_overrides()
    table_units(cont, rules)
    first = rules.log[-1]["decision"]
    table_units(other, rules)
    assert rules.log[-1]["decision"] == first == "split"        # 머리 행만으로는 이어짐·새 표를 가르지 않고 같은 정책을 쓴다


def test_row_continuation_without_header_repeat_joins():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", "| 가2 | 나2 | 다2 |\n| 가3 | 나3 | 다3 |")
    rules = no_overrides()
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


def test_column_count_change_splits():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", "| 가2 | 나2 |")
    rules = no_overrides()
    assert len(table_units(pages, rules)) == 2 and rules.log[0]["reason"] == "칸 수 다름"


def test_same_pattern_in_two_documents_is_decided_alike():
    """R092형 불일치(같은 모양인데 한쪽만 이어짐)가 없어야 한다."""
    decisions = []
    for _ in range(2):
        rules = no_overrides()
        table_units(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |"), rules)
        decisions.append(rules.log[0]["decision"])
    assert decisions == ["split", "split"]


def test_override_applies_only_when_input_hash_matches():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    tbl = CS.collect(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |"), "T001")[0]
    digest = CS.boundary_hash(pages, tbl, HEAD)
    rules = no_overrides({("T001", 2): {"doc_id": "T001", "next_page": "2", "decision": "join", "input_sha256": digest, "reason": "시험"}})
    assert len(table_units(pages, rules)) == 1 and rules.log[0]["source"] == "검수"
    rules = no_overrides({("T001", 2): {"doc_id": "T001", "next_page": "2", "decision": "join", "input_sha256": "0" * 16, "reason": "시험"}})
    assert len(table_units(pages, rules)) == 2 and rules.log[0]["source"].startswith("재검수 필요")


def test_check_counts_table_units_with_the_rules_used_for_chunking():
    """검사는 넘겨받은 판정(청킹에 쓴 것)으로 표 단위를 센다. 판정이 다르면 표 단위 수도 달라진다."""
    import check_chunks as CK
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    tbl = CS.collect(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |"), "T001")[0]
    join = {("T001", 2): {"doc_id": "T001", "next_page": "2", "decision": "join", "input_sha256": CS.boundary_hash(pages, tbl, HEAD), "reason": "시험"}}
    for overrides, units in ((join, 1), ({}, 2)):
        chunks = CS.chunk_doc(INFO, pages, rules=no_overrides(overrides))
        assert CK.check([(INFO, pages)], chunks, CS.limit_of, no_overrides(overrides))["표 단위(이은 표 전체)"] == units


def test_length_limit_per_chunk_kind():
    assert CS.limit_of({"chunk_type": "requirement"}) == CS.MAX_REQ == 1800
    assert CS.limit_of({"chunk_type": "table", "long_row": True}) == 1500
    assert CS.limit_of({"chunk_type": "section"}) == CS.MAX == 1000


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


# ---------- 실행기 ----------

def _runner():
    spec = importlib.util.spec_from_file_location("run_pipeline_under_test", ROOT / "src" / "pipelines" / "run_pipeline.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("argv, word", [([], "rfp_parsed_final.jsonl"), (["--reparse"], "원본")])
def test_runner_stops_when_input_is_missing(tmp_path, argv, word):
    with pytest.raises(SystemExit) as e:
        _runner().main(["--root", str(tmp_path), *argv])
    assert word in str(e.value.code)


def test_runner_calls_only_existing_scripts_and_stops_at_first_failure(tmp_path, monkeypatch):
    R = _runner()
    called = []
    monkeypatch.setattr(R, "run", lambda root, script, *a: called.append(script))
    monkeypatch.setattr(R.shutil, "copy2", lambda *a: None)
    R.parse(tmp_path, "lib")
    with pytest.raises(FileNotFoundError):                # 청크 파일이 없으니 해시를 찍다 멈춘다
        R.chunk(tmp_path)
    assert called and all(s.is_file() for s in called)
    monkeypatch.undo()
    with pytest.raises(SystemExit) as e:
        R.run(tmp_path, ROOT / "src" / "pipelines" / "없는_스크립트.py")
    assert e.value.code == 1


# ---------- 제목 인식: 서식 경계·빈칸 줄·문장 줄·소제목 ----------

def test_form_mark_starts_new_chunk_and_names_it():
    pages = pages_of("[별지 제1호 서식]\n\n" + "가나다라 " * 60 + "\n\n[별지 제2호 서식]\n\n" + "마바사아 " * 60)
    chunks = CS.chunk_doc(INFO, pages)
    assert [c["heading_path"][-1] for c in chunks] == ["[별지 제1호 서식]", "[별지 제2호 서식]"]


@pytest.mark.parametrize("line", ["1. 사업명 :", "2. 계약금액 : 일금 원정", "3. 본인은 알게 된 내용이 비밀임을 인정한다."])
def test_blank_field_and_sentence_lines_are_not_titles(line):
    pages = pages_of("1. 사업 개요\n\n" + "가나다라 " * 60 + "\n\n" + line + "\n\n" + "마바사아 " * 60)
    assert all(line not in c["heading_path"] for c in CS.chunk_doc(INFO, pages))


def test_different_subsections_are_not_merged():
    pages = pages_of("Ⅰ. 사업 개요\n\n1. 사업 개요\n\n" + "가나다라 " * 60 + "\n\n2. 추진 배경\n\n" + "마바사아 " * 60)
    titles = [c["heading_path"][-1] for c in CS.chunk_doc(INFO, pages)]
    assert "1. 사업 개요" in titles and "2. 추진 배경" in titles


@pytest.mark.parametrize("line", ["2. 사업명은 연도순으로 기재", "2. 특이사항은 ‘추가제안’이라 표기", "2. 증빙서류는 별도 제출",
                                  "2. 상위 1개만 작성", "2. 모든 책임을 감수하겠음.", "2. 비영리법인일 것",
                                  "2. 참여 기간(M/M)를 명시", "2. 금액은 아래 표에 기재함 (부가세 포함)"])
def test_instruction_lines_are_not_titles(line):
    pages = pages_of("1. 사업 개요\n\n" + "가나다라 " * 60 + "\n\n" + line + "\n\n" + "마바사아 " * 60)
    assert all(line not in c["heading_path"] for c in CS.chunk_doc(INFO, pages))


@pytest.mark.parametrize("line", ["2. 입찰서류 및 제안서 제출", "2. 품질문서의 작성 및 제출", "2. 계약상대자의 책임", "2. 정량적 제안서 작성지침(별도 제출)"])
def test_noun_headings_stay_titles(line):
    pages = pages_of("1. 사업 개요\n\n" + "가나다라 " * 60 + "\n\n" + line + "\n\n" + "마바사아 " * 60)
    assert any(line in c["heading_path"] for c in CS.chunk_doc(INFO, pages))


def test_numbered_title_without_top_heading_is_not_kept_as_parent():
    pages = pages_of("1. 사업 개요\n\n" + "가나다라 " * 60 + "\n\n2. 추진 배경\n\n" + "마바사아 " * 60)
    paths = [c["heading_path"] for c in CS.chunk_doc(INFO, pages)]
    assert paths[-1] == ["2. 추진 배경"]


def test_number_line_inside_form_keeps_form_name():
    pages = pages_of("[별지 제1호 서식]\n\n" + "가나다라 " * 60 + "\n\n1. 계약 내용\n\n" + "마바사아 " * 60)
    assert CS.chunk_doc(INFO, pages)[-1]["heading_path"] == ["[별지 제1호 서식]", "1. 계약 내용"]


@pytest.mark.parametrize("line,expected", [("(별지 제2호 서식)", True), ("(서식 17, 서식 18)", False),
                                           ("[붙임 6] 양식을 제출할 수 있다.", False), ("[별표 1] 개요 ······ 4", False)])
def test_form_line_shapes(line, expected):
    assert CS.is_form_line(line) is expected


def test_dotted_body_number_leaves_form():
    pages = pages_of("[별첨] 작성양식\n\n" + "가나다라 " * 60 + "\n\n3.2 기능 요구사항\n\n" + "마바사아 " * 60)
    assert CS.chunk_doc(INFO, pages)[-1]["heading_path"] == ["3.2 기능 요구사항"]


def test_numbered_list_items_and_clauses_are_not_titles():
    pages = pages_of("1. 사업 개요\n\n" + "가나다라 " * 60 + "\n\n9. 내부 자료\n\n10. 그 밖의 자료\n\n11. 공개가 불가한 자료\n\n" + "마바사아 " * 60
                     + "\n\n3. 전원이 동의하는 경우\n\n" + "자차카타 " * 60)
    titles = {t for c in CS.chunk_doc(INFO, pages) for t in c["heading_path"]}
    assert titles == {"1. 사업 개요"}


def test_contents_page_is_marked():
    toc = "목 차\n\n" + "\n".join(f"{n}. 항목 {n} {n * 3}" for n in range(1, 10))
    pages = pages_of(toc, "1. 사업 개요\n\n" + "가나다라 " * 60, *["마바사아 " * 60] * 10)
    assert CS.chunk_doc(INFO, pages)[0]["heading_path"] == ["목차"]


def test_embedding_text_cleanup():
    import embedding_input as E
    rows = [{"chunk_id": "a", "text": "| 구분 | 구분 | 값<br>단위 |", "heading_path": []},
            {"chunk_id": "b", "text": "목차", "heading_path": ["목차"]}]
    assert [r["text"] for r in E.to_records(rows, clean=True, skip_toc=True)] == ["| 구분 | 구분 | 값 ↵ 단위 |"]
    assert [r["text"] for r in E.to_records(rows)] == [r["text"] for r in rows]


def test_failed_write_keeps_previous_file(tmp_path, monkeypatch):
    target = tmp_path / "a.jsonl"
    target.write_text("이전", encoding="utf-8")

    def stop(*a):
        raise OSError("중단")
    monkeypatch.setattr(CS.C.os, "replace", stop)
    with pytest.raises(OSError):
        CS.C.replace_file(target, "새 내용")
    assert target.read_text(encoding="utf-8") == "이전" and not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("fail", ["step", "check"])
def test_pipeline_failure_restores_outputs(tmp_path, monkeypatch, fail):
    from src.pipelines import run_pipeline as R
    out = tmp_path / "data" / "processed"
    out.mkdir(parents=True)
    (out / "structure_chunks.jsonl").write_text("이전", encoding="utf-8")

    def fake(root, script, *a):
        (out / "structure_chunks.jsonl").write_text("새", encoding="utf-8")
        (out / "chunk_check.json").write_text('{"구조": {"누락 글자": 1}}', encoding="utf-8")
        if fail == "step":
            raise SystemExit(1)
    monkeypatch.setattr(R, "run", fake)
    with pytest.raises(SystemExit):
        R.chunk(tmp_path)
    assert (out / "structure_chunks.jsonl").read_text(encoding="utf-8") == "이전"
    assert not (out / "chunk_check.json").exists()


def test_next_run_restores_after_power_off(tmp_path):
    from src.pipelines import run_pipeline as R
    (tmp_path / R.BACKUP).mkdir()
    (tmp_path / R.BACKUP / "structure_chunks.jsonl").write_bytes("이전".encode())
    (tmp_path / "structure_chunks.jsonl").write_bytes("새".encode())
    (tmp_path / "run_log.json").write_bytes(b"{}")          # 이전에는 없던 파일
    assert R.recover(tmp_path) is False                     # 표시가 없으면 손대지 않는다
    (tmp_path / R.MARK).write_bytes(b"")
    assert R.recover(tmp_path) is True
    assert (tmp_path / "structure_chunks.jsonl").read_bytes() == "이전".encode()
    assert not (tmp_path / "run_log.json").exists() and not (tmp_path / R.MARK).exists()


def test_outline_numbers_are_not_chapters():
    tops = [(0, 1, "a"), (5000, 2, "b"), (9000, 3, "c"), (12000, 1, "x"), (12100, 2, "y"), (20000, 4, "d")]
    assert CS.outline_lines(tops, 30000) == {"x", "y"}
    assert CS.outline_lines([(0, 3, "toc"), (10, 1, "a"), (5000, 2, "b")], 9000) == {"toc"}
    assert CS.outline_lines([], 0) == set()
    listed = [(0, 1, "a"), (5000, 2, "b"), (9000, 3, "c"), (12000, 1, "x"), (12050, 3, "y"), (12100, 4, "z")]
    assert CS.outline_lines(listed, 30000) == {"x", "y", "z"}      # 뒤 번호가 더 커도 목차 묶음은 버린다


def test_equal_cells_are_kept():
    from src.chunking import embedding_input as E
    assert E.clean_text("| 인원 | 10 | 10 |") == "| 인원 | 10 | 10 |"
    rec = E.to_records([{"chunk_id": "a", "text": "h\n| 1 | 1 |<br>", "heading_path": ["목차"]}], skip_empty=False)
    assert len(rec) == 1 and "<br>" in str(rec[0])          # 기본 동작은 원문 그대로, 목차도 남김


def test_reader_refuses_unfinished_output(tmp_path):
    from src.chunking import embedding_input as E
    (tmp_path / "a.jsonl").write_text("{}\n", encoding="utf-8")
    (tmp_path / ".in_progress").write_bytes(b"")
    with pytest.raises(ValueError):
        E.read_structure(tmp_path / "a.jsonl")


def test_gate_needs_every_check(tmp_path):
    from src.pipelines import run_pipeline as R
    (tmp_path / "c.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        R.gate(tmp_path / "c.json")


def test_restarted_chapter_series_is_kept():
    tops = [(0, 1, "a"), (20000, 2, "b"), (40000, 3, "c"), (60000, 1, "d"), (80000, 2, "e"), (100000, 3, "f")]
    assert CS.outline_lines(tops, 120000) == set()


def test_recursive_cut_keeps_source_positions():
    text = ("가나 다라 마바사\n" * 40) + "<br>".join(["아자차카"] * 30)
    spans = CS.C.cut_span(text, 0, len(text), 100, recursive=True)
    assert all(b - a <= 100 for a, b in spans) and len(spans) > 1
    assert "".join("".join(text[a:b].split()) for a, b in spans) == "".join(text.split())


def test_recover_without_backup_keeps_files(tmp_path):
    from src.pipelines import run_pipeline as R
    (tmp_path / "structure_chunks.jsonl").write_text("이전", encoding="utf-8")
    (tmp_path / ".in_progress").write_bytes(b"")
    with pytest.raises(RuntimeError):
        R.recover(tmp_path)
    assert (tmp_path / "structure_chunks.jsonl").exists()


def test_gate_needs_counts_and_read_chunks_is_guarded(tmp_path):
    from src.chunking import embedding_input as E
    from src.pipelines import run_pipeline as R
    zero = {n: {k: 0 for k in R.MUST_BE_ZERO} for n in R.METHOD_NAMES}
    (tmp_path / "c.json").write_text(json.dumps(zero), encoding="utf-8")
    with pytest.raises(SystemExit):
        R.gate(tmp_path / "c.json")
    (tmp_path / "a.jsonl").write_text("{}\n", encoding="utf-8")
    (tmp_path / ".in_progress").write_bytes(b"")
    with pytest.raises(ValueError):
        E.read_chunks(tmp_path / "a.jsonl")


def test_single_ellipsis_needs_toc_heading():
    body = "\n".join(f"제출 서류 {i}부 … {i}" for i in range(1, 6))
    assert not CS.is_toc(2, body, 20)
    assert CS.is_toc(2, "목 차\n" + body, 20)


def test_tidy_text_keeps_header_and_table():
    from src.chunking import embedding_input as E

    text = "[R001 | 기관 | 사업 | -]\n**개요**\n" + "-" * 10 + "\n시스템 구축 및\n운영\n| 가 | 나 |"
    assert E.tidy_text(text) == "[R001 | 기관 | 사업 | -]\n개요\n\n시스템 구축 및 운영\n| 가 | 나 |"


# ---------- 요구사항에 딸린 표·글, 제목 줄 ----------

def req_table(code, body):
    return f"| 요구사항 고유번호 | {code} |\n| 요구사항 명칭 | 시험 {code} |\n| 세부내용 | {body} |"


def chunks_of(pages):
    return CS.chunk_doc(INFO, pages)


def test_inner_table_goes_to_the_requirement_that_contains_it():
    inner = "| 장비 | 수량 |\n| 시험서버 | 9 |"
    pages = pages_of(req_table("AAA-01", CS.NESTED) + "\n\n" + inner + "\n\n" + req_table("BBB-01", "다른 내용"))
    pages[1]["tables"] = [{"table_id": "a", "bbox": [0, 0, 100, 100], "html": "요구사항 고유번호 AAA-01 요구사항 명칭 시험 AAA-01"},
                          {"table_id": "b", "bbox": [20, 40, 90, 80], "html": "장비 수량 시험서버 9"},
                          {"table_id": "c", "bbox": [0, 120, 100, 200], "html": "BBB-01 시험 BBB-01 다른 내용"}]
    for c in chunks_of(pages):
        assert ("시험서버" in c["text"]) == (c["req_codes"] == ["AAA-01"])


def test_table_below_requirement_is_not_taken_as_inner():
    pages = pages_of(req_table("AAA-01", CS.NESTED) + "\n\n| 장비 | 수량 |\n| 시험서버 | 9 |")
    pages[1]["tables"] = [{"table_id": "a", "bbox": [0, 0, 100, 100], "html": "요구사항 고유번호 AAA-01 요구사항 명칭 시험 AAA-01"},
                          {"table_id": "b", "bbox": [0, 120, 100, 180], "html": "장비 수량 시험서버 9"}]
    assert [u["of"] for u in table_units(pages)] == [None]


def test_cell_text_on_next_page_keeps_requirement_code():
    pages = pages_of(req_table("AAA-01", "○ 앞 내용"), "○ 이어진 내용을 제공하여야 함\n- 세부 기능을 제공하여야 함\n\n" + req_table("AAA-02", "새 내용"))
    assert all(c["req_codes"] == ["AAA-01"] for c in chunks_of(pages) if "이어진 내용" in c["text"])


def test_new_heading_on_next_page_is_not_cell_text():
    pages = pages_of(req_table("AAA-01", "○ 앞 내용"), "○ 성능 요구사항\n- 성능 설명\n\n일반 본문이다.")
    assert all(u["of"] is None for u in CS.collect(pages, "T001"))


def test_code_written_in_class_row_is_read():
    one = "| 요구사항 고유번호 | 데이터 요구사항 |\n| 요구사항 분류 | {0} |\n| 요구사항 명칭 | 시험 {0} |"
    got = chunks_of(pages_of(one.format("DAR-003") + "\n\n" + one.format("DAR-004")))
    assert [c["req_codes"] for c in got] == [["DAR-003"], ["DAR-004"]]
    assert all(c["text"].count("요구사항 고유번호") == 1 for c in got)


def test_title_line_moves_with_the_table_below():
    pages = pages_of("설명 문장 " * 160 + "\n\n5) 사업지원 요구사항\n\n| 순번 | 명칭 |\n| 1 | 품질보증 |" + "\n| 2 | 시험 운영과 교육 훈련 계획 |" * 12)
    assert [("5) 사업지원" in c["text"], "품질보증" in c["text"]) for c in chunks_of(pages)] == [(False, False), (True, True)]


def test_letter_title_closes_number_title_below_it():
    pages = pages_of("Ⅱ. 제안요청\n\n다. 세부 요구사항\n\n11. 테스트 요구사항\n\n시험 내용이다.\n\n라. 산출물 제출 시기\n\n제출 내용이다.")
    paths = [u["path"] for u in CS.collect(pages, "T001")]
    assert paths[-1] == ["Ⅱ. 제안요청", "라. 산출물 제출 시기"]


def test_merged_sections_name_every_title():
    assert CS.merge_path(["장", "3. 가"], ["장", "4. 나"]) == ["장", "3. 가 · 4. 나"]
    assert CS.merge_path(["장", " · ".join(f"{i}. 긴 제목 이름입니다" for i in range(1, 5))], ["장", "5. 긴 제목 이름입니다"]) == ["장"]
