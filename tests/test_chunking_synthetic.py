"""청킹·검증 코드의 합성 데이터 테스트. 실제 RFP 원문은 쓰지 않고 같은 구조의 가짜 입력만 쓴다."""
import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "chunking"))
sys.path.insert(0, str(ROOT / "src" / "pipeline"))

import chunk_structure as CS  # noqa: E402
import embedding_input as EI  # noqa: E402
import final_validation as FV  # noqa: E402
import make_boundary_overrides as MB  # noqa: E402,F401
import review_table_boundaries as RB  # noqa: E402

INFO = {"doc_id": "T001", "org": "시험기관", "biz": "시험사업", "doc": "t.pdf", "file_name": "t.pdf",
        "duplicate_doc_ids": [], "duplicate_file_names": []}


def pages_of(*texts):
    return {i + 1: {"doc": "t.pdf", "page": i + 1, "text": t, "tables": []} for i, t in enumerate(texts)}


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.setattr(CS, "OVERRIDES", {})
    CS.BOUNDARY_LOG.clear()
    yield
    CS.BOUNDARY_LOG.clear()


def table_units(pages):
    return [u for u in CS.collect(pages, "T001") if u["type"] == "table"]


HEAD = "| 품목명 | 규격값 | 비고사항 |"


# ---------- 표 경계: 머리 행 되풀이 ----------

def test_header_repeat_table_is_split_by_policy():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    assert len(table_units(pages)) == 2
    assert CS.BOUNDARY_LOG[0]["decision"] == "split" and CS.BOUNDARY_LOG[0]["auto_reason"] == "머리 행 되풀이"


def test_same_header_different_table_gets_same_decision_as_continuation():
    cont = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    other = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 전혀 | 다른 | 내용 |")
    table_units(cont)
    first = CS.BOUNDARY_LOG[-1]["decision"]
    table_units(other)
    assert CS.BOUNDARY_LOG[-1]["decision"] == first == "split"        # 머리 행만으로는 이어짐·새 표를 가르지 않고 같은 정책을 쓴다


def test_row_continuation_without_header_repeat_joins():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", "| 가2 | 나2 | 다2 |\n| 가3 | 나3 | 다3 |")
    units = table_units(pages)
    assert len(units) == 1 and len(units[0]["rows"]) == 4
    assert CS.BOUNDARY_LOG[0]["decision"] == "join"


def test_column_count_change_splits():
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", "| 가2 | 나2 |")
    assert len(table_units(pages)) == 2 and CS.BOUNDARY_LOG[0]["reason"] == "칸 수 다름"


def test_same_pattern_in_two_documents_is_decided_alike():
    """R092형 불일치(같은 모양인데 한쪽만 이어짐)가 없어야 한다."""
    decisions = []
    for _ in range(2):
        CS.BOUNDARY_LOG.clear()
        table_units(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |"))
        decisions.append(CS.BOUNDARY_LOG[0]["decision"])
    assert decisions == ["split", "split"]


def test_override_applies_only_when_input_hash_matches(monkeypatch):
    pages = pages_of(HEAD + "\n| 가1 | 나1 | 다1 |", HEAD + "\n| 가2 | 나2 | 다2 |")
    tbl = CS.collect(pages_of(HEAD + "\n| 가1 | 나1 | 다1 |"), "T001")[0]
    digest = CS.boundary_hash(pages, tbl, HEAD)
    monkeypatch.setattr(CS, "OVERRIDES", {("T001", 2): {"doc_id": "T001", "next_page": "2", "decision": "join", "input_sha256": digest, "reason": "시험"}})
    assert len(table_units(pages)) == 1 and CS.BOUNDARY_LOG[0]["source"] == "검수"
    CS.BOUNDARY_LOG.clear()
    monkeypatch.setattr(CS, "OVERRIDES", {("T001", 2): {"doc_id": "T001", "next_page": "2", "decision": "join", "input_sha256": "0" * 16, "reason": "시험"}})
    assert len(table_units(pages)) == 2 and CS.BOUNDARY_LOG[0]["source"].startswith("재검수 필요")


# ---------- 판정 파일 위치 ----------

def _write(path: Path, body: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_override_file_missing_explicit_path_fails(tmp_path, monkeypatch):
    monkeypatch.delenv("RFP_OVERRIDE_FILE", raising=False)
    with pytest.raises(FileNotFoundError):
        CS.find_override_file(tmp_path, tmp_path / "없음.csv")


def test_override_file_env_path_is_used_and_missing_env_path_fails(tmp_path, monkeypatch):
    f = tmp_path / "x.csv"
    _write(f, "a")
    monkeypatch.setenv("RFP_OVERRIDE_FILE", str(f))
    assert CS.find_override_file(tmp_path) == f.resolve()
    monkeypatch.setenv("RFP_OVERRIDE_FILE", str(tmp_path / "없음.csv"))
    with pytest.raises(FileNotFoundError):
        CS.find_override_file(tmp_path)


def test_override_file_conflict_stops_and_identical_copies_pass(tmp_path, monkeypatch):
    monkeypatch.delenv("RFP_OVERRIDE_FILE", raising=False)
    a, b = tmp_path / "chunks" / "boundary_overrides.csv", tmp_path / "docs" / "chunking" / "boundary_overrides.csv"
    _write(a, "x")
    _write(b, "x")
    assert CS.find_override_file(tmp_path) is not None
    _write(b, "y")
    with pytest.raises(ValueError):
        CS.find_override_file(tmp_path)


def test_main_requires_override_file(tmp_path, monkeypatch):
    monkeypatch.delenv("RFP_OVERRIDE_FILE", raising=False)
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


# ---------- 임베딩 입력 변경 분류 ----------

def rec(cid, text, **meta):
    return {"id": cid, "text": text, "metadata": {"doc_id": "D", **meta}}


def test_id_only_vs_body_change_vs_meta_only():
    before = [rec("D#0", "가"), rec("D#1", "나"), rec("D#2", "다", pages=[1]), rec("D#3", "라")]
    after = [rec("D#0", "가"), rec("D#1", "새 본문"), rec("D#2", "다", pages=[2]), rec("D#4", "나")]
    r = FV.classify_embedding_changes(before, after)
    assert r["labels"] == {"D#0": "unchanged", "D#1": "body_changed", "D#2": "meta_only", "D#4": "id_only"}
    assert r["counts"] == {"unchanged": 1, "meta_only": 1, "id_only": 1, "body_changed": 1, "added": 0}
    assert r["deleted"] == 1 and r["new_unique_embeddings"] == 1        # 새로 임베딩할 본문은 '새 본문' 하나, 'D#4'는 옛 벡터 재사용


def test_embedding_change_counts_added_deleted_and_unique_duplicates():
    r = FV.classify_embedding_changes([rec("D#0", "가")], [rec("D#0", "가"), rec("D#1", "같은 새 본문"), rec("D#2", "같은 새 본문")])
    assert r["counts"]["added"] == 2 and r["new_unique_embeddings"] == 1 and r["deleted"] == 0


@pytest.mark.parametrize("bad, exc", [([rec("", "가")], ValueError), ([rec("D#0", "가"), rec("D#0", "나")], ValueError),
                                      ([{"id": "D#0", "text": 3, "metadata": {}}], TypeError)])
def test_embedding_change_rejects_bad_records(bad, exc):
    with pytest.raises(exc):
        FV.classify_embedding_changes(bad, [])


def test_to_records_rejects_duplicate_and_empty_ids():
    with pytest.raises(ValueError):
        EI.to_records([{"chunk_id": "a", "text": "x"}, {"chunk_id": "a", "text": "y"}])
    with pytest.raises(ValueError):
        EI.to_records([{"chunk_id": " ", "text": "x"}])


# ---------- 표 경계 분류기(기록용) ----------

def ev(**kw):
    base = {"adjacent": True, "new_section": False, "continues": False, "new_table": False, "cols_prev": 3, "cols_next": 3, "align": 0.95, "header_repeat": False}
    return {**base, **kw}


@pytest.mark.parametrize("kw, cls", [
    ({"adjacent": False}, "SEPARATE"), ({"new_section": True}, "SEPARATE"),
    ({"continues": True, "new_table": True}, "REVIEW"), ({"cols_next": 4, "continues": True}, "REVIEW"),
    ({"cols_next": None, "continues": True}, "REVIEW"), ({"header_repeat": True}, "REVIEW"),
    ({"continues": True}, "MERGE"), ({"continues": True, "align": 0.5}, "REVIEW"), ({}, "REVIEW"),
])
def test_boundary_classifier_rules(kw, cls):
    out, reason = RB.classify_boundary(ev(**kw))
    assert out == cls and reason


def test_boundary_classifier_threshold_is_parameter_and_validated():
    assert RB.classify_boundary(ev(continues=True, align=0.85), 0.8)[0] == "MERGE"
    for bad in (-0.1, 1.5, True, "0.9"):
        with pytest.raises(ValueError):
            RB.classify_boundary(ev(), bad)
    with pytest.raises(ValueError):
        RB.classify_boundary(ev(align=2))


# ---------- 정제 중 본문 오삭제 ----------

def test_cleaning_audit_flags_deleted_body_lines(tmp_path):
    pre, final, rows = {}, {}, []
    for p in range(1, 11):
        pre[("문서", p)] = f"반복머리글\n본문 {p}번째 줄\n- {p} -"
        final[("문서", p)] = f"본문 {p}번째 줄"
    pre[("문서", 3)] = "반복머리글\n본문 3번째 줄\n사업비 5,000원을 지급한다\n중간 설명 문장\n- 3 -\n마지막"
    final[("문서", 3)] = "본문 3번째 줄\n마지막"

    def row(p, n, total, text):
        return {"문서": "문서", "쪽": p, "줄 번호": n, "쪽 전체 줄 수": total, "삭제한 줄": text}
    rows = [row(1, 1, 3, "반복머리글"), row(2, 3, 3, "- 2 -"), row(3, 3, 6, "사업비 5,000원을 지급한다"), row(3, 4, 6, "중간 설명 문장")]
    f = tmp_path / "del.csv"
    with open(f, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    out = FV.audit_deleted_lines(f, pre, final, lambda s: "".join(s.split()))
    assert out["classes"] == {"HEADER_FOOTER_CONFIRMED_BY_RULE": 1, "PAGE_NUMBER": 1, "HIGH_PRIORITY_REVIEW": 1, "MANUAL_REVIEW": 1}
    assert {r["line_no"] for r in out["review"]} == {3, 4}               # 금액 줄과 중간 문장은 사람이 봐야 할 목록에 남는다


# ---------- HWP·PDF 본문 차이 ----------

def _load_measure():
    path = ROOT / "dist" / "rfp_data_pipeline_submission" / "parsing" / "code" / "compare" / "measure.py"
    if not path.is_file():
        pytest.skip("비교 코드(measure.py)가 이 저장소에 없음")
    spec = importlib.util.spec_from_file_location("measure_synth", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_char_diff_ignores_whitespace_and_counts_pdf_only_text():
    M = _load_measure()
    assert M.char_diff("가 나\n다", "가나 다") == (0, 0)                 # 공백·줄바꿈 차이는 0
    assert M.char_diff("가나다 OCR추가 123", "가나다 123") == (M.char_diff("OCR추가", "")[0], 0)
    a, b = M.char_diff("가나다", "가나다 HWP전용")
    assert a == 0 and b == len(M.norm("HWP전용"))
    assert M.strip_figure_ocr("본문" + M.FIG_OCR + "그림글") == "본문"


# ---- run_pipeline 실행 목적(--mode)
def _run_pipeline(*args):
    import subprocess
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(ROOT / "src" / "pipeline" / "run_pipeline.py"), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def test_run_pipeline_mode_options_are_listed():
    r = _run_pipeline("--help")
    assert r.returncode == 0
    for word in ("--mode", "reproduce", "validate", "full", "--ocr-lib"):
        assert word in r.stdout


def test_run_pipeline_rejects_unknown_mode():
    r = _run_pipeline("--mode", "everything")
    assert r.returncode != 0


def test_run_pipeline_fails_with_nonzero_exit_when_required_input_is_missing(tmp_path):
    # 파싱 최종본이 없는 빈 데이터 폴더: 필수 단계가 실패하면 종료 코드가 0이 아니어야 한다
    r = _run_pipeline("--root", str(tmp_path), "--mode", "validate")
    assert r.returncode == 1
    assert list((tmp_path / "improvement" / "runs").glob("pipeline_run_*.json"))


def _run_records(root):
    runs = root / "improvement" / "runs"
    js = sorted(runs.glob("pipeline_run_*.json"))
    return js, sorted(runs.glob("pipeline_run_*.md"))


def test_run_pipeline_full_mode_requires_raw_folders(tmp_path):
    # T01: 원본 폴더가 없으면 Traceback·AttributeError 없이 종료 코드 1, 실패 단계가 기록(json·md)에 남는다
    r = _run_pipeline("--root", str(tmp_path), "--mode", "full")
    assert r.returncode == 1
    assert "Traceback" not in r.stdout + r.stderr and "AttributeError" not in r.stdout + r.stderr
    js, mds = _run_records(tmp_path)
    assert len(js) == 1 and len(mds) == 1
    rec = json.loads(js[0].read_text(encoding="utf-8"))
    assert rec["success"] is False and rec["mode"] == "full" and rec["failed_stage"].startswith("0 원본 입력 확인")
    assert rec["failed_cause_stage"] == "원본" and "폴더 없음" in rec["stages"][0]["result"]
    assert "full" in js[0].name and "full" in mds[0].name        # 파일 이름에 모드가 들어간다


def test_run_pipeline_full_mode_requires_pdf_and_hwp_files_not_just_folders(tmp_path):
    (tmp_path / "PDF").mkdir()
    (tmp_path / "원본").mkdir()
    r = _run_pipeline("--root", str(tmp_path), "--mode", "full")
    assert r.returncode == 1 and "Traceback" not in r.stderr
    rec = json.loads(_run_records(tmp_path)[0][0].read_text(encoding="utf-8"))
    assert "파일이 없음" in rec["stages"][0]["result"]
    (tmp_path / "PDF" / "a.pdf").write_bytes(b"%PDF")            # PDF 만 있고 HWP 가 없어도 실패
    r = _run_pipeline("--root", str(tmp_path), "--mode", "full")
    assert r.returncode == 1
    last = json.loads(_run_records(tmp_path)[0][-1].read_text(encoding="utf-8"))
    assert last["stages"][0]["input_counts"] == {"PDF 파일": 1, "HWP 파일": 0} and last["failed_stage"].startswith("0 ")


def test_run_pipeline_records_do_not_collide_between_runs(tmp_path):
    _run_pipeline("--root", str(tmp_path), "--mode", "validate")
    _run_pipeline("--root", str(tmp_path), "--mode", "validate")
    js, mds = _run_records(tmp_path)
    assert len(js) == 2 == len(mds) and len({x.name for x in js}) == 2


def _load_run_pipeline():
    spec = importlib.util.spec_from_file_location("run_pipeline_under_test", ROOT / "src" / "pipeline" / "run_pipeline.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)                  # main() 으로 감싸져 있어 import 만으로는 아무것도 실행되지 않는다
    return m


def test_run_pipeline_import_has_no_side_effects_and_full_forces_metadata_rebuild(tmp_path):
    RP = _load_run_pipeline()
    assert RP.records == [] and RP.ROOT is None
    for argv in (["--mode", "full"], ["--mode", "full", "--reparse"], ["--mode", "full", "--reparse", "ocr_dir"], ["--mode", "full", "--ocr-lib", "x"]):
        a = RP.parse_args(argv)
        assert a.rebuild_metadata is True and a.reparse is not None, argv
    assert RP.parse_args(["--mode", "full", "--reparse", "ocr_dir", "--ocr-lib", "x"]).reparse == "ocr_dir"
    assert RP.parse_args([]).rebuild_metadata is False


def test_run_pipeline_skip_chunking_also_skips_dependent_stages(tmp_path, monkeypatch):
    RP = _load_run_pipeline()
    final = tmp_path / "파싱_최종본"
    final.mkdir()
    (final / "rfp_parsed_final.jsonl").write_text('{"doc_id": "R001", "page": 1}\n', encoding="utf-8")
    monkeypatch.setattr(RP, "script_stage", lambda *a, **k: True)       # 하위 검증 스크립트는 이 시험의 대상이 아니다
    assert RP.main(["--root", str(tmp_path), "--mode", "reproduce", "--skip-chunking"]) == 0
    rec = json.loads(_run_records(tmp_path)[0][0].read_text(encoding="utf-8"))
    skipped = {s["stage"][:2]: s["status"] for s in rec["stages"] if s["status"] == "SKIPPED"}
    assert set(skipped) == {"4 ", "4b", "5 ", "6 "}               # 청킹·임베딩 입력 검증·이상 추적·개선 이력이 모두 건너뜀으로 남는다
    assert rec["options"]["skip_chunking"] is True


def test_run_pipeline_stage_fails_when_exit_code_is_zero_but_output_is_missing_or_stale(tmp_path, monkeypatch):
    import os
    import time
    import types
    RP = _load_run_pipeline()
    out = tmp_path / "x.md"
    st = types.SimpleNamespace(outputs=[out], t=time.time())
    assert RP.need({}, 0, "", stage=st) is False                       # 종료 코드 0, 산출물 없음
    out.write_text("내용", encoding="utf-8")
    assert RP.need({}, 0, "", stage=st) is True
    os.utime(out, (st.t - 100, st.t - 100))
    rec = {}
    assert RP.need(rec, 0, "", stage=st) is False and "갱신되지 않음" in rec["result"]
    out.write_text("", encoding="utf-8")
    assert RP.need({}, 0, "", stage=st) is False                       # 빈 파일
    assert RP.need({}, 1, "", stage=types.SimpleNamespace(outputs=[], t=0)) is False


def test_run_pipeline_required_script_missing_fails_but_optional_is_recorded_as_skipped(tmp_path, monkeypatch):
    RP = _load_run_pipeline()
    monkeypatch.setattr(RP, "ROOT", tmp_path)
    monkeypatch.setattr(RP, "records", [])
    monkeypatch.setattr(RP, "failed", None)
    assert RP.script_stage("필수", "파싱", tmp_path / "none.py", [], [], "none") is False
    assert RP.records[-1]["status"] == "FAIL" and "필수 스크립트 없음" in RP.records[-1]["result"]
    assert RP.script_stage("선택", "파싱", tmp_path / "none2.py", [], [], "none2", optional=True) is True
    assert RP.records[-1]["status"] == "SKIPPED" and RP.records[-1]["errors"] == 0


def test_run_pipeline_log_tail_masks_paths_and_truncates(tmp_path, monkeypatch):
    RP = _load_run_pipeline()
    monkeypatch.setattr(RP, "ROOT", tmp_path)
    text = f"a\nb\n{tmp_path}\\x.csv " + "가" * 500 + "\nlast"
    out = RP.safe_tail(text)
    assert str(tmp_path) not in out and "<data root>" in out and out.count(" / ") == 2
    assert all(len(part) <= 100 for part in out.split(" / "))


# ---- final_validation: 표 열 수(T03)
def test_html_cols_counts_colspan_rowspan_and_first_last_rows():
    assert FV._html_cols('<tr><td colspan="3">a</td><td>b</td></tr>') == (4, 4)               # T03: 이전 결과 2
    assert FV._html_cols("<table><tr><td>a</td><td>b</td></tr><tr><td colspan='3'>c</td></tr></table>") == (2, 3)
    assert FV._html_cols('<table><tr><td rowspan="2">a</td><td>b</td></tr><tr><td>c</td></tr></table>') == (2, 2)
    assert FV._html_cols("<table><tr><td><table><tr><td>x</td><td>y</td><td>z</td></tr></table></td></tr></table>") == (1, 1)   # 안쪽 표는 세지 않는다
    assert FV._html_cols("<p>표 없음</p>") is None and FV._html_cols("") is None


def test_boundary_evidence_uses_last_row_of_previous_and_first_row_of_next_table():
    tables = {"A": {"html": '<table><tr><td>h</td></tr><tr><td colspan="3">x</td><td>y</td></tr></table>'},
              "B": {"html": "<table><tr><td>1</td><td>2</td><td>3</td><td>4</td></tr><tr><td>5</td></tr></table>"}}
    pending = [{"문서": "R1", "앞 쪽": "1", "다음 쪽": "2", "자동 판정": "아니었음", "근거 종합": "이어짐", "글 읽기": "없음", "그림 읽기": "없음", "HWP 대응": "없음", "머리 행 반복": "아니오"}]
    boundary = [{"문서": "R1", "앞 쪽": "1", "다음 쪽": "2", "앞 표 ID": "A", "다음 표 ID": "B"}]
    r = FV.boundary_evidence(pending, tables, boundary)[0]
    assert r["cols_prev_last_row"] == 4 and r["cols_next_first_row"] == 4 and r["same_cols"] is True


# ---- final_validation: 임베딩 입력 검증(T04~T06)
def _chunk(i, doc="R001", **kw):
    c = {"chunk_id": f"{doc}#{i:04d}", "doc_id": doc, "text": f"본문 {i}번 청크", "pages": [1, 2], "page_start": 1, "page_end": 2, "spans": [["", 1, 0, 5]],
         "table_ids": [], "parent_id": None, "part": None, "n_parts": None}
    c.update(kw)
    return c


def _validate(chunks, mutate=None, tables=None, limit=8191, docs=("R001",)):
    recs = EI.to_records(chunks)
    if mutate:
        mutate(recs)
    return FV.validate_embedding_inputs(recs, chunks, EI, set(docs), tables if tables is not None else {"R001_p001_t01": "R001", "R002_p001_t01": "R002"}, {"R001": 10}, limit_tokens=limit)


def test_embedding_validation_accepts_clean_input():
    v = _validate([_chunk(1), _chunk(2)])
    assert v["errors_by_type"] == {} and v["ready_for_embedding"] is True and v["ready_status"] in ("PASS", "ESTIMATED_PASS")


def test_embedding_validation_t04_unknown_id_empty_chunks_and_page_zero_are_errors():
    rec = {"id": "unknown", "text": "x", "metadata": {k: None for k in EI.META_KEYS} | {"doc_id": "R001", "pages": [0], "page_start": 0, "page_end": 0}}
    v = FV.validate_embedding_inputs([rec], [], EI, {"R001"}, {}, {"R001": 10})
    assert v["errors_by_type"].get("id_not_in_chunks") == 1 and v["errors_by_type"].get("pages_invalid_element") == 1       # 이전 결과 {}
    assert v["ready_for_embedding"] is False and v["reasons"]


def test_embedding_validation_t05_token_over_limit_blocks_ready():
    v = _validate([_chunk(1, text="가나다라마바사 " * 20)], limit=5)
    assert v["token_over_limit"] == 1 and v["errors_by_type"] == {} and v["ready_for_embedding"] is False       # 이전 결과 True
    assert any("토큰 한도" in x for x in v["reasons"])


def test_embedding_validation_t06_empty_input_returns_not_ready_without_exception():
    v = FV.validate_embedding_inputs([], [], EI, set(), {}, {})
    assert v["ready_for_embedding"] is False and v["total_records"] == 0 and v["reasons"]                        # 이전: min() ValueError


def test_embedding_validation_estimated_tokens_are_marked_not_measured(monkeypatch):
    monkeypatch.setitem(sys.modules, "tiktoken", None)                   # import tiktoken -> ImportError
    ok = _validate([_chunk(1)])
    assert ok["token_check"] == "ESTIMATED" and ok["ready_status"] == "ESTIMATED_PASS" and ok["ready_for_embedding"] is True
    over = _validate([_chunk(1, text="가" * 40)], limit=100)               # 글자 수×3 = 120 > 100 이면 추정 상한 초과로 막는다
    assert over["token_over_limit"] == 1 and over["ready_for_embedding"] is False


@pytest.mark.parametrize("mutate,chunks,key", [
    (lambda r: r[0].__setitem__("id", "R001#9999"), None, "id_not_in_chunks"),                        # id 불일치
    (lambda r: r[0].__setitem__("text", "바뀐 본문"), None, "text_mismatch"),                          # 본문 불일치
    (lambda r: r.pop(), None, "chunk_missing_in_records"),                                            # 청크가 레코드에 빠짐
    (lambda r: r[0]["metadata"].update(pages=[0, 1], page_start=0, page_end=1), None, "pages_invalid_element"),   # 0쪽
    (lambda r: r[0]["metadata"].update(pages=[1, "2"]), None, "pages_invalid_element"),
    (lambda r: r[0]["metadata"].update(table_ids=["R002_p001_t01"]), None, "table_id_other_doc"),     # 다른 문서의 표 ID
    (lambda r: r[0]["metadata"].update(table_ids=["R001_p009_t09"]), None, "table_id_not_found"),
    (lambda r: r[0]["metadata"].update(part=0, n_parts=2), None, "part_invalid"),                     # part ≥ 1
    (lambda r: r[0]["metadata"].update(doc_id="R001"), [_chunk(1, doc="R002"), _chunk(2)], "doc_id_mismatch_chunk"),
])
def test_embedding_validation_counterexamples(mutate, chunks, key):
    v = _validate(chunks or [_chunk(1), _chunk(2)], mutate=mutate)
    assert v["errors_by_type"].get(key, 0) >= 1 and v["ready_for_embedding"] is False


def test_embedding_validation_parent_group_part_counts():
    good = [_chunk(1, parent_id="R001:본문0001", part=1, n_parts=2), _chunk(2, parent_id="R001:본문0001", part=2, n_parts=2), _chunk(3, parent_id="R001:본문0002")]
    assert _validate(good)["errors_by_type"] == {}
    bad_n = [_chunk(1, parent_id="P", part=1, n_parts=3), _chunk(2, parent_id="P", part=2, n_parts=3)]          # 3조각이라 했는데 2개
    assert _validate(bad_n)["errors_by_type"].get("parent_group_inconsistent") == 1
    bad_part = [_chunk(1, parent_id="P", part=1, n_parts=2), _chunk(2, parent_id="P", part=1, n_parts=2)]       # part 번호가 겹침
    assert _validate(bad_part)["errors_by_type"].get("parent_group_inconsistent") == 1
    lone = [_chunk(1, parent_id="P"), _chunk(2, parent_id="P")]                                                 # 나뉜 표시 없이 같은 parent_id 를 둘이 씀
    assert _validate(lone)["errors_by_type"].get("parent_group_inconsistent") == 1


# ---- final_validation: 기준선 대조에서 변경 기록의 해시 확인
def test_compare_metrics_requires_revision_hashes_to_match_current_files():
    log = [{"오류 ID": "E1", "measure_key": "k", "expected_after": "10"}]
    rev = [{"issue_id": "E1", "metric_name": "k", "previous_value": "10", "current_value": "8", "reason": "코드 버전 변경", "review_status": "x", "reason_type": "t",
            "chunk_sha256": "aaa", "override_sha256": "bbb", "source_sha256": ""}]
    now = {"chunk_sha256": "aaa", "override_sha256": "bbb", "source_sha256": "zzz"}
    assert len(FV.compare_metrics(log, {"k": 8}, rev, now)["explained"]) == 1
    assert len(FV.compare_metrics(log, {"k": 8}, rev, {**now, "chunk_sha256": "other"})["unexplained"]) == 1        # 청크가 또 바뀜
    assert len(FV.compare_metrics(log, {"k": 8}, rev, {**now, "override_sha256": "other"})["unexplained"]) == 1     # 판정 파일이 또 바뀜
    assert len(FV.compare_metrics(log, {"k": 8}, rev)["unexplained"]) == 1                                         # 지금 해시를 안 주면 확인 불가 → 인정 안 함


# ---- 표 경계 논리 표 묶음, 판정 파일 만들기
def _bd(doc, a, b, ta, tb, link=True):
    return {"문서": doc, "앞 쪽": a, "다음 쪽": b, "앞 표 ID": ta, "다음 표 ID": tb, "자동 판정": "이었음" if link else "아니었음", "근거 종합": "이어짐" if link else "새 표"}


def test_logical_table_groups_require_same_doc_and_connected_table_ids():
    g = RB.group_logical_tables([_bd("R1", 1, 2, "A", "B"), _bd("R1", 2, 3, "B", "C")])
    assert len(g) == 1 and g[0]["표 ID"] == "A;B;C" and g[0]["경계 수"] == 2
    g = RB.group_logical_tables([_bd("R1", 1, 2, "A", "B"), _bd("R1", 2, 3, "X", "C")])           # 쪽은 맞물려도 앞 표 ID 가 다르면 다른 묶음
    assert len(g) == 2
    g = RB.group_logical_tables([_bd("R1", 1, 2, "A", "B"), _bd("R2", 2, 3, "B", "C")])           # 다른 문서
    assert len(g) == 2 and {x["논리 표 ID"] for x in g} == {"R1_LT001", "R2_LT001"}
    g = RB.group_logical_tables([_bd("R1", 1, 2, "", ""), _bd("R1", 2, 3, "", "")])               # 표 ID 를 못 찾았으면 잇지 않는다
    assert len(g) == 2


def test_make_boundary_overrides_blocked_when_inputs_missing_and_duplicate_keys_stop(tmp_path):
    import subprocess
    import make_boundary_overrides as MB
    (tmp_path / "chunks").mkdir()
    assert MB.main(tmp_path) is None                                     # 성공(건수)과 구분되는 BLOCKED
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(ROOT / "src" / "chunking" / "make_boundary_overrides.py"), str(tmp_path)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2 and "BLOCKED" in r.stdout
    head_r = "문서,다음 쪽,근거 종합,머리 행 반복,글 읽기,그림 읽기,HWP 대응\n"
    (tmp_path / "chunks" / "chunk_boundary_review.csv").write_text(head_r + "R1,2,이어짐,아니오,이어짐,이어짐,없음\n", encoding="utf-8-sig")
    head_l = "doc_id,next_page,auto,reason,input_sha256\n"
    (tmp_path / "chunks" / "chunk_table_boundary_log.csv").write_text(head_l + "R1,2,split,x,h\nR1,2,split,x,h\n", encoding="utf-8-sig")
    with pytest.raises(ValueError, match="중복"):
        MB.main(tmp_path)
