"""파싱 규칙의 합성 데이터 테스트. 실제 RFP 원문은 쓰지 않는다."""
import csv
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.parsers.v1 import build_final, clean_pages, make_doc_ids
from src.parsers import data_paths as P
from src.parsers.v1.build_metadata import to_won


@pytest.mark.parametrize("text, won", [
    ("1억원", 100_000_000),
    ("3,000만원", 30_000_000),
    ("12억 3천만원", 1_230_000_000),
    ("1억 2천500만원", 125_000_000),
    ("5천500만원", 55_000_000),
    ("300백만원", 300_000_000),
    ("3.5억", 350_000_000),
    ("50,000,000원", 50_000_000),
])
def test_to_won_reads_mixed_units(text, won):
    assert to_won(text) == won


# ---- 문서 번호표 (make_doc_ids) ----

def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def files(folder, names, suffix):
    """이름마다 내용이 다른 가짜 파일을 만들고 {이름: 경로} 를 돌려준다."""
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for name in names:
        out[name] = folder / f"{name}{suffix}"
        out[name].write_bytes(f"{name}{suffix}".encode())
    return out


def number_table(root, docs):
    """폴더에 있는 원본으로 번호표를 만든다. docs = 문서 이름(번호 순서대로)."""
    _, originals = make_doc_ids.raw_files(root)
    make_doc_ids.save_rows(root / P.DOC_IDS, [
        {"doc_id": f"{n:03d}", "doc": d, "original_file": originals[d].name, "original_sha256": make_doc_ids.sha(originals[d])}
        for n, d in enumerate(docs, 1)])


def numbered_root(tmp_path, docs=("가", "나", "다"), monkeypatch=None):
    """원본·PDF·번호표가 맞는 데이터 폴더. monkeypatch 를 주면 그 번호표를 '팀이 정한 것'으로 삼는다."""
    files(tmp_path / P.PDF, docs, ".pdf")
    files(tmp_path / P.ORIGINALS, docs, ".hwp")
    number_table(tmp_path, docs)
    if monkeypatch:
        monkeypatch.setattr(make_doc_ids.P, "DOC_IDS_SHA256", make_doc_ids.sha(tmp_path / P.DOC_IDS))
    return tmp_path


def test_numbers_do_not_depend_on_which_files_are_in_the_folder(tmp_path, monkeypatch):
    root = numbered_root(tmp_path, monkeypatch=monkeypatch)
    before = make_doc_ids.read_numbers(root)
    for f in (root / P.PDF / "가.pdf", root / P.ORIGINALS / "가.hwp"):
        f.unlink()

    assert make_doc_ids.read_numbers(root, ["나", "다"]) == before == {"가": "001", "나": "002", "다": "003"}
    assert make_doc_ids.add_documents(root) == 1            # 빠진 문서가 있으면 번호표를 건드리지 않는다
    assert make_doc_ids.read_numbers(root) == before


def test_read_numbers_stops_without_a_table_or_with_an_unknown_document(tmp_path):
    with pytest.raises(SystemExit) as e:
        make_doc_ids.read_numbers(tmp_path)
    assert P.DOC_IDS in str(e.value.code)
    with pytest.raises(SystemExit) as e:
        make_doc_ids.read_numbers(numbered_root(tmp_path), ["가", "처음 보는 문서"])
    assert "처음 보는 문서" in str(e.value.code)


def test_input_problems_is_empty_when_files_match_the_table(tmp_path, monkeypatch):
    root = numbered_root(tmp_path, monkeypatch=monkeypatch)
    (root / P.ORIGINALS / ".gitkeep").write_bytes(b"")      # 폴더 구조를 저장소에 남기려고 둔 파일

    assert make_doc_ids.input_problems(root) == []


def test_input_problems_finds_missing_changed_and_extra_files(tmp_path, monkeypatch):
    root = numbered_root(tmp_path, monkeypatch=monkeypatch)
    (root / P.PDF / "가.pdf").unlink()
    (root / P.ORIGINALS / "나.hwp").unlink()
    (root / P.ORIGINALS / "다.hwp").write_bytes("다른 내용".encode())
    files(root / P.PDF, ["라"], ".pdf")

    assert make_doc_ids.input_problems(root) == [
        "PDF 없음: 001 가", "원본 없음: 002 나", "원본 내용이 번호표와 다름: 003 다", "번호표에 없는 PDF: 라"]


def test_input_problems_refuses_a_missing_or_different_table(tmp_path, monkeypatch):
    root = numbered_root(tmp_path, monkeypatch=monkeypatch)
    number_table(root, ["나", "가", "다"])                  # 파일은 그대로인데 번호만 다른 표

    assert "팀이 정한 것과 다름" in make_doc_ids.input_problems(root)[0]
    (root / P.DOC_IDS).unlink()
    assert "번호표가 없음" in make_doc_ids.input_problems(root)[0]


def test_add_documents_gives_the_next_number_and_keeps_the_old_ones(tmp_path, monkeypatch, capsys):
    root = numbered_root(tmp_path, ("나", "다"), monkeypatch)
    files(root / P.PDF, ["가"], ".pdf")
    files(root / P.ORIGINALS, ["가"], ".hwp")

    assert make_doc_ids.add_documents(root) == 0
    assert make_doc_ids.read_numbers(root) == {"나": "001", "다": "002", "가": "003"}
    new = make_doc_ids.sha(root / P.DOC_IDS)
    assert new in capsys.readouterr().out                   # data_paths 에 적을 새 해시
    monkeypatch.setattr(make_doc_ids.P, "DOC_IDS_SHA256", new)
    assert make_doc_ids.add_documents(root) == 0 and make_doc_ids.sha(root / P.DOC_IDS) == new


def test_add_documents_refuses_an_old_table(tmp_path, monkeypatch, capsys):
    """옛 번호표에 더하면 그 뒤에 준 번호(여기서는 003)를 다른 문서에 다시 주게 된다."""
    root = numbered_root(tmp_path, monkeypatch=monkeypatch)
    number_table(root, ["가", "나"])
    before = (root / P.DOC_IDS).read_bytes()

    assert make_doc_ids.add_documents(root) == 1
    assert "팀이 정한 것과 다름" in capsys.readouterr().out and (root / P.DOC_IDS).read_bytes() == before


def test_add_documents_does_not_write_when_a_new_document_has_no_pdf(tmp_path, monkeypatch):
    root = numbered_root(tmp_path, monkeypatch=monkeypatch)
    before = (root / P.DOC_IDS).read_bytes()
    files(root / P.ORIGINALS, ["라"], ".hwp")

    assert make_doc_ids.add_documents(root) == 1
    assert (root / P.DOC_IDS).read_bytes() == before


@pytest.mark.parametrize("table_id, code, said", [
    ("001_p001_t01", 0, "문서 1 / 쪽 있는 문서 1 / 표 1 / 오류 0"),
    ("002_p001_t01", 1, "table_id 번호 불일치: 002_p001_t01 가"),
])
def test_check_compares_pages_and_tables_with_the_table_and_writes_nothing(tmp_path, capsys, table_id, code, said):
    root = numbered_root(tmp_path, ("가",))
    write_jsonl(root / P.PAGES_CLEAN, [{"doc": "가", "page": 1, "text": "글"}])
    write_jsonl(root / P.TABLES, [{"table_id": table_id, "doc": "가", "page": 1}])
    before = (root / P.DOC_IDS).read_bytes()

    assert make_doc_ids.check(root) == code
    assert said in capsys.readouterr().out
    assert (root / P.DOC_IDS).read_bytes() == before


def test_tables_take_their_number_from_the_table_not_from_the_file_order(tmp_path):
    """앞 번호 문서의 PDF 가 폴더에 없어도 뒤 문서의 표 번호가 밀리지 않는다."""
    pymupdf = pytest.importorskip("pymupdf")
    from src.parsers.v1 import build_tables_html
    root = numbered_root(tmp_path)
    for name in ("가", "나"):
        (root / P.PDF / f"{name}.pdf").unlink()
    d = pymupdf.open()
    page = d.new_page()
    for i in range(3):
        page.draw_line((100, 100 + 40 * i), (300, 100 + 40 * i))
        page.draw_line((100 + 100 * i, 100), (100 + 100 * i, 180))
    for n, at in enumerate(((110, 125), (210, 125), (110, 165), (210, 165))):
        page.insert_text(at, f"cell{n}")
    d.save(root / P.PDF / "다.pdf")
    (root / P.PARSED).mkdir(parents=True)

    build_tables_html.main(root, 1, 2)
    assert read_jsonl(root / P.TABLES) == []                # 범위도 번호표의 번호로 본다
    build_tables_html.main(root, 3, 3)
    assert [t["table_id"] for t in read_jsonl(root / P.TABLES)] == ["003_p001_t01"]


def test_split_rows_numbers_new_tables_with_the_number_table(tmp_path):
    """행 나누기가 번호를 다시 매길 때도 번호표의 번호를 쓴다(쪽에 나온 순서가 아니다)."""
    pymupdf = pytest.importorskip("pymupdf")
    from src.parsers.v1 import split_rows
    root = numbered_root(tmp_path)
    d = pymupdf.open()
    d.new_page().insert_text((100, 100), "text")
    d.save(root / P.PDF / "다.pdf")
    write_jsonl(root / P.PAGES_CLEAN, [{"doc": "다", "page": 1, "text": "글"}])
    write_jsonl(root / P.TABLES, [{"table_id": "", "doc": "다", "page": 1, "html": "<table><tr><td>칸</td></tr></table>"}])
    write_jsonl(root / P.HWP_REFERENCE, [])

    split_rows.main(root, root / P.PDF)

    assert [t["table_id"] for t in read_jsonl(root / P.TABLES)] == ["003_p001_t01"]


# ---- 최종본 (build_final) ----

def final_root(tmp_path):
    root = numbered_root(tmp_path)
    write_jsonl(root / P.PAGES_CLEAN, [
        {"doc": "가", "page": 1, "text": "같은 글  입니다"}, {"doc": "가", "page": 2, "text": "둘째 쪽"},
        {"doc": "나", "page": 1, "text": "다른 글"},
        {"doc": "다", "page": 1, "text": "같은 글 입니다\n둘째쪽"}])
    write_jsonl(root / P.TABLES, [
        {"table_id": "001_p001_t01", "doc": "가", "page": 1, "bbox": [1, 2, 3, 4], "n_rows": 1, "n_cols": 1,
         "html": "<table><tr><td>칸</td></tr></table>", "text": "칸", "method": "m"}])
    assert make_doc_ids.check(root) == 0
    return root


def test_find_duplicates_compares_text_without_whitespace(tmp_path):
    root = final_root(tmp_path)

    assert build_final.find_duplicates(root, build_final.read_doc_ids(root)) == {"R003": "R001"}


def test_build_final_attaches_tables_and_marks_duplicates(tmp_path):
    root = final_root(tmp_path)

    build_final.main(root)

    pages = read_jsonl(root / P.FINAL / P.FINAL_PAGES)
    assert [(p["doc_id"], p["page"], p["duplicate_of"]) for p in pages] == [
        ("R001", 1, None), ("R001", 2, None), ("R002", 1, None), ("R003", 1, "R001")]
    assert [t["table_id"] for t in pages[0]["tables"]] == ["R001_p001_t01"]
    assert set(pages[0]["tables"][0]) == {"table_id", "bbox", "n_rows", "n_cols", "html"}
    assert read_jsonl(root / P.FINAL / P.FINAL_TABLES)[0]["table_id"] == "R001_p001_t01"
    readme = (root / P.FINAL / "README.md").read_text(encoding="utf-8")
    assert "4쪽, 문서 3개" in readme and "글이 똑같은 문서: R001=R003" in readme
    assert "PDF만 읽은 결과다" in readme                      # 보정 전 글(pages_clean_pdf_only)이 없으면


def test_build_final_writes_to_the_given_folder_and_leaves_the_default_alone(tmp_path):
    root = final_root(tmp_path)

    build_final.main(root, tmp_path / "trial")

    assert len(read_jsonl(tmp_path / "trial" / P.FINAL_PAGES)) == 4
    assert not (root / P.FINAL).exists()


def test_find_duplicates_keeps_the_pairs_the_team_decided_even_when_the_text_differs(tmp_path, monkeypatch, capsys):
    """메타데이터는 팀이 정한 쌍을 빼므로, 새 파싱본에서 글이 달라져도 최종본이 그 문서를 중복으로 적어야 청킹이 멈추지 않는다."""
    root = final_root(tmp_path)
    doc_ids = build_final.read_doc_ids(root)
    capsys.readouterr()                                                         # 준비 단계가 찍은 글은 버린다
    assert build_final.find_duplicates(root, doc_ids) == {"R003": "R001"}      # 정한 쌍(R075, R098)의 문서가 없으면 글로만 본다
    assert capsys.readouterr().out == ""
    monkeypatch.setattr(build_final, "DUPLICATES", {"002": "001", "099": "001"})
    assert build_final.find_duplicates(root, doc_ids) == {"R003": "R001", "R002": "R001"}
    assert "R002" in capsys.readouterr().out                                    # 글이 다른데 중복으로 적었다고 알린다


def test_build_final_refuses_the_folder_it_reads_from(tmp_path):
    root = final_root(tmp_path)
    before = (root / P.TABLES).read_bytes()
    with pytest.raises(SystemExit) as e:
        build_final.main(root, Path(P.PARSED))             # 중간 결과의 tables.jsonl 을 읽으면서 덮어쓰게 되는 폴더
    assert P.PARSED in str(e.value.code)
    assert (root / P.TABLES).read_bytes() == before


@pytest.mark.parametrize("path, ignored", [
    ("exp/data/raw/PDF/a.pdf", True),                      # 저장소 안 다른 곳에 만든 데이터 폴더(--root)
    ("exp/data/raw/originals/a.pdf", True),
    ("exp/data/raw/document_list.csv", True),
    ("exp/data/parsed/pages.jsonl", True),
    ("exp/data/parsed/p2/rfp_parsed_final.jsonl", True),
    ("exp/data/processed/chunks/p2-structure-v3/structure_chunks.jsonl", True),
    ("data/parsed/p2/rfp_parsed_final.jsonl", True),
    ("exp/PDF/a.pdf", True),                               # 옛 폴더 이름
    ("exp/parsed/pages.jsonl", True),
    ("exp/data/raw/PDF/.gitkeep", False),                  # 폴더 구조는 올린다
    ("data/parsed/final/.gitkeep", False),
    ("src/parsers/data_paths.py", False),
])
def test_gitignore_keeps_rfp_data_out_wherever_the_data_folder_is(path, ignored):
    repo = Path(__file__).resolve().parents[1]
    if shutil.which("git") is None or not (repo / ".git").exists():
        pytest.skip("git 저장소가 아니다")
    done = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=repo)
    assert done.returncode in (0, 1) and (done.returncode == 0) == ignored


def test_chunking_reads_the_files_parsing_writes(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "src" / "chunking"))
    import chunk_common as C

    assert Path(C.P.__file__) == Path(P.__file__)         # 청킹은 경로를 따로 적지 않고 같은 파일(data_paths)을 읽는다
    assert C.final_file(tmp_path) == tmp_path / P.FINAL / P.FINAL_PAGES == tmp_path / C.INPUT
    assert C.final_file(tmp_path, "p2") == tmp_path / P.final_dir("p2") / P.FINAL_PAGES
    assert C.out_dir(tmp_path) == tmp_path / P.CHUNKS and C.out_dir(tmp_path, "p2", "v3") == tmp_path / P.chunk_dir("p2", "v3")
    assert C.metadata_file(tmp_path) == tmp_path / P.METADATA_98
    assert C.metadata_file(tmp_path, "p2") == tmp_path / "data/parsed/p2/metadata_98.csv"


# ---- 팀 결정 반영 (apply_team_decisions) ----

def metadata_row(doc_id, **changed):
    row = {"doc_id": doc_id, "file_name": f"{doc_id}.hwp", "project_name": f"사업 {doc_id}", "budget_krw": "1000",
           "duration_value": "2", "duration_unit": "개월", "duration_text": "2개월", "deadline_time": "확인"}
    return {**row, **changed}


def test_team_decisions_merge_duplicates_and_convert_duration_to_days():
    pytest.importorskip("openpyxl")
    from src.parsers.v1 import apply_team_decisions as A

    src = [metadata_row("005", duration_value="1", duration_unit="년"),
           metadata_row("006", project_name="사업(2차)", budget_krw=""),
           metadata_row("075", project_name="사업", budget_krw="7500", duration_value="", duration_unit="")]
    cols = A.columns(src[0])
    rows, differences = A.merged_rows(src, cols)
    cols_all, everything = A.all_rows(src, rows, cols)

    assert cols == ["doc_id", "duplicate_doc_ids", "duplicate_file_names", "file_name", "project_name", "budget_krw",
                    "duration_days", "duration_text"]
    assert [r["doc_id"] for r in rows] == ["R005", "R006"]
    assert rows[0]["duration_days"] == 365 and rows[1]["duration_days"] == 60
    assert rows[1]["duplicate_doc_ids"] == "R075" and rows[1]["duplicate_file_names"] == "075.hwp"
    assert rows[1]["budget_krw"] == "7500"                   # 남긴 문서의 빈 값은 합친 문서의 값으로 채운다
    assert rows[1]["project_name"] == "사업"                  # 006 의 사업명은 075 의 것을 쓴다
    assert ("006", "075", "budget_krw", "", "7500") in differences
    assert cols_all[:2] == ["doc_id", "duplicate_of"]
    assert [(r["doc_id"], r["duplicate_of"], r["duration_days"]) for r in everything] == [
        ("R005", "", 365), ("R006", "", 60), ("R075", "R006", "")]


# ---- 파싱 버전의 메타데이터 (build_metadata, apply_team_decisions) ----

def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["doc_id"]: r for r in csv.DictReader(f)}


def make_metadata(root, final=None):
    from src.parsers.v1 import apply_team_decisions, build_metadata
    build_metadata.main(root, final)
    apply_team_decisions.main(root, final)


def budgets(folder):
    return {name: {k: r["budget_krw"] for k, r in read_csv(folder / name).items()} for name in (P.FINAL_METADATA, P.FINAL_METADATA_ALL)}


def metadata_root(tmp_path, monkeypatch):
    """문서 둘의 기준 최종본(예산 1억 원)과, 가의 예산만 2억 원으로 읽은 p2."""
    pytest.importorskip("openpyxl")
    from src.parsers.v1 import apply_team_decisions
    monkeypatch.setattr(apply_team_decisions, "DUPLICATES", {})      # 문서가 둘뿐이라 팀이 정한 쌍이 없다
    root = numbered_root(tmp_path, ("가", "나"))
    (root / P.DOCUMENT_LIST).write_text("파일명,발주기관,사업명,예산(추출값)\n", encoding="utf-8")
    for folder, won in ((P.FINAL, "100,000,000"), (P.final_dir("p2"), "200,000,000")):
        write_jsonl(root / folder / P.FINAL_PAGES, [{"doc_id": "R001", "page": 1, "text": f"사업예산 : {won}원"},
                                                    {"doc_id": "R002", "page": 1, "text": "사업예산 : 300,000,000원"}])
    return root


def test_metadata_of_a_parse_version_comes_from_its_own_pages(tmp_path, monkeypatch, capsys):
    root = metadata_root(tmp_path, monkeypatch)
    make_metadata(root)
    assert P.G2B_VALUES in capsys.readouterr().out                    # 채울 입력이 없으면 스크립트를 직접 돌려도 알린다
    baseline = {f: f.read_bytes() for f in (root / P.METADATA_DRAFT, *(root / P.FINAL).iterdir())}
    p2 = root / P.final_dir("p2")
    make_metadata(root, p2)

    assert set(budgets(root / P.FINAL)[P.FINAL_METADATA].items()) == {("R001", "100000000"), ("R002", "300000000")}
    assert all(b == {"R001": "200000000", "R002": "300000000"} for b in budgets(p2).values())
    assert (p2 / "metadata_draft.csv").exists()
    assert {f: f.read_bytes() for f in baseline} == baseline          # 기준 폴더와 기준 초안은 그대로다


def test_a_new_parse_version_takes_the_rows_people_confirmed(tmp_path, monkeypatch):
    root = metadata_root(tmp_path, monkeypatch)
    make_metadata(root)
    draft = root / P.METADATA_DRAFT
    rows = list(read_csv(draft).values())
    rows[1].update(budget_krw="333", verified="확인")                 # 사람이 나 의 예산을 고쳤다

    def save(path, rows):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    save(draft, rows)
    p2 = root / P.final_dir("p2")
    make_metadata(root, p2)
    assert budgets(p2)[P.FINAL_METADATA] == {"R001": "200000000", "R002": "333"}

    rows = list(read_csv(p2 / draft.name).values())
    rows[1]["budget_krw"] = "444"                                     # p2 초안이 생긴 뒤에는 p2 에서 고친 값을 지킨다
    save(p2 / draft.name, rows)
    make_metadata(root, p2)
    assert budgets(p2)[P.FINAL_METADATA]["R002"] == "444"


# ---- 머리말·꼬리말 제거 (clean_pages) ----

def test_clean_pages_removes_repeated_header_and_page_number_but_keeps_amounts(tmp_path):
    pages = [{"doc": "가", "page": n, "text": f"시험기관 제안요청서\n예산 1,000원\n별지 제{n}호 서식\n본문 {'가나다라마바'[n - 1]} 내용이다\n- {n} -"}
             for n in range(1, 7)]
    write_jsonl(tmp_path / P.PAGES, pages)

    clean_pages.main(tmp_path)

    cleaned = read_jsonl(tmp_path / P.PAGES_CLEAN)
    assert [p["text"] for p in cleaned][:2] == ["예산 1,000원\n별지 제1호 서식\n본문 가 내용이다",
                                                 "예산 1,000원\n별지 제2호 서식\n본문 나 내용이다"]
    assert all("제안요청서" not in p["text"] and "- " not in p["text"] for p in cleaned)


# ---- 실패한 문서가 있으면 종료 코드 1 ----

def test_extract_pdf_exits_with_1_when_a_pdf_cannot_be_read(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    from src.parsers.v1 import extract_pdf

    (tmp_path / P.PDF).mkdir(parents=True)
    good = pymupdf.open()
    good.new_page().insert_text((72, 72), "hello")
    good.save(tmp_path / P.PDF / "a_good.pdf")
    (tmp_path / P.PDF / "b_broken.pdf").write_bytes(b"this is not a pdf")

    with pytest.raises(SystemExit) as stop:
        extract_pdf.main(tmp_path)

    assert stop.value.code == 1
    assert [p["doc"] for p in read_jsonl(tmp_path / P.PAGES)] == ["a_good"]      # 읽은 문서는 그대로 남긴다
    assert "b_broken" in (tmp_path / P.EXTRACT_FAILURES).read_text(encoding="utf-8-sig")


def test_extract_pdf_finishes_normally_when_every_pdf_is_read(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    from src.parsers.v1 import extract_pdf

    (tmp_path / P.PDF).mkdir(parents=True)
    good = pymupdf.open()
    good.new_page().insert_text((72, 72), "hello")
    good.save(tmp_path / P.PDF / "a_good.pdf")

    extract_pdf.main(tmp_path)

    assert not (tmp_path / P.EXTRACT_FAILURES).exists()


def test_hwp_reference_exits_with_1_when_a_hwp_cannot_be_read(tmp_path, capsys):
    pytest.importorskip("olefile")
    from src.parsers.v1 import hwp_reference

    (tmp_path / P.ORIGINALS).mkdir(parents=True)
    (tmp_path / P.PARSED).mkdir(parents=True)
    (tmp_path / P.ORIGINALS / "broken.hwp").write_bytes(b"this is not a hwp")

    with pytest.raises(SystemExit) as stop:
        hwp_reference.main(tmp_path)

    assert stop.value.code == 1
    assert "실패: broken.hwp" in capsys.readouterr().out
