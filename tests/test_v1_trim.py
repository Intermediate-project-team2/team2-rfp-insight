"""V1 최종본 줄이기(src/parsers/v1_trim)의 합성 데이터 테스트. 실제 RFP 원문은 쓰지 않는다."""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src" / "chunking")]

import chunk_structure as CS  # noqa: E402

from src.parsers import data_paths as P  # noqa: E402
from src.parsers.v1_trim import build  # noqa: E402
from src.parsers.v1_trim.forms import drop_forms  # noqa: E402
from src.parsers.v1_trim.from_v1 import find_drops, schedules_of, trim_page  # noqa: E402
from src.parsers.v1_trim.schedule import span_text  # noqa: E402
from src.parsers.v1_trim.same_table import Source, owner, rising, tables_of_lines  # noqa: E402
from src.parsers.v1_trim.toc import find_toc  # noqa: E402

FORM = "[서식 1] 입찰 참가 신청서\n\n| 상호 | | 대표자 | |\n| 주소 | | 전화번호 | |\n\n위와 같이 입찰에 참가하고자 신청합니다.\n\n2024년 월 일\n\n신청인 (인)"


def trimmed(pages):
    drops, notes, log = find_drops(pages)
    return {p: "\n".join(line for _, line in trim_page(p, t, drops, notes)) for p, t in pages.items()}, log


# ---------- 목차와 서식 버리기 ----------

def test_contents_are_dropped_on_the_second_page_too():
    first = "목 차\n\n" + "\n\n".join(f"{n}. 사업 안내 {n} … {n}" for n in range(1, 9))
    second = "\n\n".join(f"{n}. 제안 안내 {n} … {n + 10}" for n in range(9, 17))
    out, log = trimmed({1: "제안요청서", 2: first, 3: second, 4: "1. 사업 개요\n\n이 사업은 시스템을 새로 만든다."})
    assert out[2] == out[3] == "" and out[1] == "제안요청서" and out[4].startswith("1. 사업 개요")
    assert [(r["종류"], r["첫 쪽"], r["끝 쪽"]) for r in log] == [("목차", 2, 3)]


COVER_TOC = "제안요청서\n\n목 차\n\nⅠ. 사업 안내\n\n1. 개요 … 1\n\n2. 범위 … 2\n\nⅡ. 제안 안내\n\n1. 일정 … 5"


def test_contents_that_share_pages_with_the_cover_and_the_body_are_dropped():
    body = "Ⅰ 사업 안내\n\n1. 개요\n\nㅇ 사업 기간은 계약한 날부터 7개월이다"
    out, log = trimmed({1: COVER_TOC, 2: "2. 평가 … 7\n\n" + body, 3: "2. 범위\n\n이 사업은 화면을 새로 만든다."})
    assert out[1] == "제안요청서" and out[2].strip() == body
    assert [(r["종류"], r["첫 쪽"], r["끝 쪽"]) for r in log] == [("목차", 1, 2)]


def test_contents_with_plain_spaces_take_the_header_picture_with_them():
    toc = "목 차\n\nI. 사업 개요\n\n1. 사업 일반 1\n\n2. 추진 배경 1\n\n[관련 서식 1~20호] 41"
    out, _ = trimmed({1: "제안요청서", 2: toc + "\n\n[그림 속 글자(OCR)]\n가나다", 3: "Ⅰ. 사업 개요\n\n본문이다."})
    assert out[2] == "" and out[3].startswith("Ⅰ. 사업 개요")


def test_guide_that_only_lists_headings_is_not_contents():
    page = "제안서 작성 방법\n\n목차\n\n1. 일반 현황\n\n2. 수행 계획 10\n\n3. 지원 방안 5\n\n위 순서로 쓴다."
    assert trimmed({1: "제안요청서", 2: page})[0][2] == page


def test_blank_form_leaves_one_line_and_other_pages_stay_the_same():
    body = "1. 사업 개요\n\n\n이 사업은 시스템을 새로 만든다."
    out, log = trimmed({1: body, 2: "2. 제출 서류\n\n아래 서식을 쓴다.", 3: FORM})
    assert out[1] == body                                         # 뺀 것이 없는 쪽은 빈 줄까지 그대로다
    assert out[3] == "서식 1 입찰 참가 신청서(생략)"
    assert [(r["처리"], r["첫 쪽"]) for r in log] == [("버림", 3)]


def test_form_filled_in_by_the_agency_is_kept():
    form = "[서식 2] 소프트웨어 개발사업의 적정 사업기간 종합 산정서\n\n| 사업명 | 가나 시스템 구축 |\n| 추정 사업기간 | 7개월 |"
    out, log = trimmed({1: "1. 사업 개요", 2: "2. 제출 서류", 3: form})
    assert out[3] == form
    assert [(r["처리"], r["이유"]) for r in log] == [("남김", "발주기관이 채움")]


def test_filled_form_is_kept_even_when_its_title_is_the_project_name():
    form = "[별지 제4호서식]\n\n가나 시스템 구축 용역\n\n검토의견\n\n추정 사업기간\n\n본 사업의 기간은 6개월이 적정함"
    out, log = trimmed({1: "1. 사업 개요", 2: "2. 제출 서류", 3: form})
    assert out[3] == form
    assert [(r["처리"], r["이유"]) for r in log] == [("남김", "발주기관이 채움")]


def test_filled_form_with_its_label_printed_twice_is_kept_whole():
    page = "[서식 10]\n\n소프트웨어사업 영향평가 검토결과서\n\n[서식10]\n\n사업명\n\n가나 시스템 구축 사업\n\n담당 부서\n\n정보화 담당\n\n영향 없음"
    out, log = trimmed({1: "1. 사업 개요", 2: "2. 제출 서류", 3: page, 4: FORM.replace("서식 1", "서식 11")})
    assert out[3] == page and out[4].endswith("(생략)")           # 다음 서식까지 남기지는 않는다
    assert [r["처리"] for r in log] == ["남김", "남김", "버림"]


# ---------- 목차와 서식을 찾는 규칙 ----------

def block(page, body):
    return {"type": "text", "pages": [page], "text": body}


def attachments():
    return [block(1, "사업 개요"), block(8, "[서식 1] 입찰 참가 신청서"), block(8, "상호와 대표자를 적는다"),
            block(9, "[서식 2] 보안서약서"), block(9, "비밀을 지키겠습니다"), block(10, "[붙임 1] 장비 목록"), block(10, "서버 2대")]


def test_blank_forms_are_dropped_but_security_forms_and_attachments_stay():
    blocks, kept, _ = drop_forms(attachments(), page_count=10)
    assert [(b["name"], b["title"], b["pages"]) for b in blocks if b["type"] == "form"] == [("서식 1", "입찰 참가 신청서", [8])]
    assert [(f["name"], f["why"]) for f in kept] == [("서식 2", "보안")]
    left = "\n".join(b["text"] for b in blocks if b["type"] == "text")
    assert "상호와 대표자" not in left and "비밀을 지키겠습니다" in left and "서버 2대" in left


def test_keeping_forms_drops_nothing():
    blocks, kept, _ = drop_forms(attachments(), page_count=10, drop=False)
    assert [b["text"] for b in blocks] == [b["text"] for b in attachments()]
    assert [f["name"] for f in kept] == ["서식 1", "서식 2"]


def test_toc_page_is_found_and_body_is_not():
    blocks = [block(1, "제안요청서"), block(2, "목차\n1. 사업 개요 ........ 3\n2. 추진 계획 ........ 4\n3. 제안 안내 ........ 5"), block(3, "1. 사업 개요\n이 사업은 가상의 사업이다.")]
    assert find_toc(blocks) == ({1}, [2])


def test_toc_table_that_starts_on_the_cover_page_is_dropped():
    toc = {"type": "table", "pages": [1, 3], "rows": [["목 차"], ["1. 사업 개요 ........ 4\n2. 추진 계획 ........ 5"], ["3. 제안 안내 ........ 6"]]}
    assert find_toc([block(1, "제안요청서"), toc, block(4, "1. 사업 개요")]) == ({1}, [2, 3])
    listed = toc | {"rows": [["목 차"], ["이 표는 목차가 아니라 제안서에 넣을 항목을 설명하는 가상의 글이다."]]}
    assert find_toc([block(1, "제안요청서"), listed, block(4, "1. 사업 개요")]) == (set(), [])


# ---------- HWP 의 표 찾기 ----------

CELLS = [("요구사항 고유번호", (0,)), ("SFR-001", (0,)), ("세부내용", (0,)), ("통합 검색 화면에서 여러 조건을 함께 고른다", (0,)),
         ("화면 종류마다 보이는 항목을 정리한 표", (0, 1)), ("다음 쪽에 이어지는 내용으로 결과를 내려받는다", (0,)),
         ("표가 끝난 뒤에 나오는 평범한 본문 문장이다", ()), ("요구사항 고유번호", (2,)), ("SFR-002", (2,)), ("관리자가 사용자 권한을 바꾸는 기능을 만든다", (2,))]


def test_lines_find_their_table_in_the_original():
    lines = ["| 요구사항 고유번호 | SFR-001 |", "| 세부내용 | 통합 검색 화면에서 여러 조건을 함께 고른다 |", "",
             "| 화면 종류마다 보이는 항목을 정리한 표 |", "| | 다음 쪽에 이어지는 내용으로 결과를 내려받는다 |",
             "표가 끝난 뒤에 나오는 평범한 본문 문장이다", "| 요구사항 고유번호 | SFR-002 |", "원본에 없는 줄이라 찾을 수 없다"]
    assert tables_of_lines(lines, Source(CELLS)) == [[0], [0], None, [0, 1], [0], [], [2], None]


def test_text_found_twice_is_not_trusted():
    twice = Source([("같은 문장이 두 표에 모두 적혀 있다", (0,)), ("같은 문장이 두 표에 모두 적혀 있다", (1,))])
    assert tables_of_lines(["| 같은 문장이 두 표에 모두 적혀 있다 |"], twice) == [None]


def test_owner_of_mixed_pieces():
    assert owner([(1,), (1, 2)]) == (1,)                          # 바깥 표와 그 안의 표
    assert owner([(1,), (3,)]) is None and owner([(), (3,)]) is None and owner([]) is None
    assert owner([()]) == ()


def test_rising_drops_points_out_of_order():
    assert rising([(0, 5), (1, 90), (2, 10), (3, 20)]) == [(0, 5), (2, 10), (3, 20)]
    assert rising([]) == []


# ---------- 청킹이 표시를 따름 ----------

def marked(*pages):
    """(글, 줄마다의 표) -> 쪽 기록"""
    return {i + 1: {"doc": "t.hwp", "page": i + 1, "text": t, "tables": [], "line_tables": m} for i, (t, m) in enumerate(pages)}


def bare(pages):
    return {p: {k: v for k, v in r.items() if k != "line_tables"} for p, r in pages.items()}


def shape(pages, rules=None):
    return [(u["type"], len(u["rows"])) for u in CS.collect(pages, "T001", rules)]


REQ = "| 요구사항 고유번호 | SFR-001 |\n| 정의 | 가 |"


def test_requirement_continues_after_text_and_inner_table():
    pages = marked((REQ, [[0], [0]]), ("칸 안에 있던 글\n\n| 안쪽 | 표 |\n\n| 세부내용 | 나 |", [[0], None, [0, 1], None, [0]]))
    assert shape(pages) == [("requirement", 5)]
    assert len(shape(bare(pages))) > 1                            # 표시가 없으면 전과 같다


def test_text_outside_the_table_ends_the_requirement():
    pages = marked((REQ, [[0], [0]]), ("표 밖의 글\n\n| 다른 | 표 |", [[], None, [1]]))
    assert shape(pages) == shape(bare(pages)) == [("requirement", 2), ("section", 1), ("table", 1)]


def test_note_above_a_joined_table_is_not_lost():
    pages = marked((REQ + "\n\n(단위: 원)\n\n| 금액 | 100 |", [[0], [0], None, None, None, [0]]))
    assert shape(pages) == [("requirement", 4)]


CONTINUED, NEW_HEAD = "| 나 | 2 |", "| 품목명 | 규격값 |"             # 이어지는 행, 머리 행이 다시 나온 행


@pytest.mark.parametrize("row, second, units, reason", [
    (CONTINUED, [0], 1, "원본에서 한 표"),
    (NEW_HEAD, [0], 1, "원본에서 한 표"),                              # 새 표처럼 보여도 원본에서 한 표면 잇는다
    (CONTINUED, [1], 1, "새 표 신호 없음(원본에서는 다른 표)"),          # 작성자가 이어지는 표를 둘로 나눠 그렸다
    (NEW_HEAD, [1], 2, "원본에서 다른 표"),
    (CONTINUED, [0, 1], 1, "새 표 신호 없음"),
    (CONTINUED, None, 1, "새 표 신호 없음"),
    (NEW_HEAD, None, 2, "머리 행 되풀이"),
])
def test_table_boundary_uses_the_original_only_to_join(row, second, units, reason):
    rules = CS.Rules()
    pages = marked(("| 품목명 | 규격값 |\n| 가 | 1 |", [[0], [0]]), (row, [second]))
    assert len(shape(pages, rules)) == units
    assert [row["auto_reason"] for row in rules.log] == [reason]


def test_marks_must_match_the_lines():
    with pytest.raises(ValueError):
        CS.collect(marked(("가\n나", [None])), "T001")


# ---------- 저장 ----------

@pytest.fixture
def data(tmp_path):
    """원본이 PDF 인 문서 하나짜리 데이터 폴더. HWP 를 읽지 않는 경로만 확인한다."""
    final = tmp_path / P.final_dir()
    final.mkdir(parents=True)
    pages = {1: "1. 사업 개요", 2: "2. 제출 서류", 3: FORM}
    with open(final / P.FINAL_PAGES, "w", encoding="utf-8", newline="\n") as f:
        for p, t in pages.items():
            tables = [{"table_id": "R001-3-1", "bbox": [0, 0, 1, 1], "n_rows": 2, "n_cols": 4, "html": "<table></table>"}] if p == 3 else []
            f.write(json.dumps({"doc_id": "R001", "duplicate_of": None, "doc": "가", "page": p, "text": t, "tables": tables}, ensure_ascii=False) + "\n")
    (final / P.FINAL_METADATA).write_text("doc_id\nR001\n", encoding="utf-8")
    (tmp_path / P.ORIGINALS).mkdir(parents=True)
    (tmp_path / P.ORIGINALS / "가.pdf").write_bytes(b"")
    with open(tmp_path / P.DOC_IDS, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["doc_id", "doc", "original_file", "original_sha256"], ["001", "가", "가.pdf", ""]])
    return tmp_path


def test_build_keeps_every_page_and_never_overwrites(data):
    before = (data / P.final_dir() / P.FINAL_PAGES).read_bytes()
    out = build.main(data)
    rows = [json.loads(line) for line in open(out / P.FINAL_PAGES, encoding="utf-8")]
    assert [r["page"] for r in rows] == [1, 2, 3]
    assert rows[2]["text"] == "서식 1 입찰 참가 신청서(생략)" and rows[2]["tables"] == []
    assert "line_tables" not in rows[0]                           # PDF 원본에는 표시가 없다
    assert (data / P.final_dir() / P.FINAL_PAGES).read_bytes() == before
    record = json.loads((out / build.RECORD).read_text(encoding="utf-8"))
    assert record["parse_version"] == build.VERSION and "commit" in record
    assert record["inputs"][P.FINAL_PAGES] == hashlib.sha256(before).hexdigest()
    assert record["output"][P.FINAL_PAGES] == {"sha256": hashlib.sha256((out / P.FINAL_PAGES).read_bytes()).hexdigest(), "pages": 3}
    with pytest.raises(SystemExit, match="덮어쓰지"):
        build.main(data)


def test_build_writes_nothing_when_an_original_is_missing(data):
    (data / P.ORIGINALS / "가.pdf").unlink()
    with pytest.raises(SystemExit, match="원본을 찾지 못한"):
        build.main(data)
    assert not (data / P.final_dir(build.VERSION)).exists()


def table_page(rows, tid="R001_p001_t01"):
    """[[칸 …]] -> 표 하나가 있는 쪽 기록"""
    html = "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</table>"
    text = "추진 일정\n\n" + "\n".join("| " + " | ".join(row) + " |" for row in rows) + "\n\n끝"
    html = re.sub(r"<td>(M[+\d]*)</td><td>\1</td>", r'<td colspan="2">\1</td>', html)   # V1 은 합친 칸을 HTML 에만 남긴다
    return {"doc_id": "R001", "page": 1, "text": text, "tables": [{"table_id": tid, "n_rows": len(rows), "n_cols": len(rows[0]), "html": html}]}


def new_rows(rows):
    return [row for _, _, lines, _, _ in schedules_of(table_page(rows)) for row in lines]


def test_schedule_marks_become_periods():
    rows = [["구분", "M", "M", "M+1", "M+1", "M+2", "M+2"], ["■ 분석", "■", "■", "", "", "", ""], ["■ 개발", "", "■", "■", "", "", ""], ["■ 보고", "■ 착수", "", "", "", "", "■ 완료"]]
    out = new_rows(rows)
    assert out == ["| 작업 | 기간 |", "| 분석 | M |", "| 개발 | M 후반 ~ M+1 전반 |", "| 보고 | M 전반 (착수), M+2 후반 (완료) |"]


@pytest.mark.parametrize("cells, start, end, text", [
    (4, 0, 0, "M 초"), (4, 1, 2, "M 중반"), (4, 0, 1, "M 전반"), (4, 1, 3, "M 중반~말"), (4, 0, 3, "M"), (3, 1, 1, "M 중반"), (5, 1, 2, "M(2/5~3/5)"),
    (4, 3, 4, "M 말 ~ M+1 초"), (4, 0, 7, "M ~ M+1"), (4, 0, 5, "M 초 ~ M+1 중반"), (2, 1, 3, "M 후반 ~ M+1 후반"), (1, 0, 1, "M ~ M+1")])
def test_part_of_a_month_is_written_in_words(cells, start, end, text):
    assert span_text([(month, i, cells) for month in ("M", "M+1") for i in range(1, cells + 1)], start, end) == text


def test_first_period_without_a_period_name_is_not_a_task_name():
    rows = [["구분", "사전", "M", "M+1", "M+2"], ["계획 수립", "■", "", "", ""], ["개발", "", "■", "■", ""], ["시험", "", "", "", "■"]]
    assert new_rows(rows) == ["| 작업 | 기간 |", "| 계획 수립 | 사전 |", "| 개발 | M ~ M+1 |", "| 시험 | M+2 |"]


def test_blank_finance_form_and_ordinary_table_are_not_schedules():
    finance = [["구분", "2022년", "2023년", "2024년"], ["자본금", "", "", ""], ["매출액", "", "", ""], ["합계", "■", "", ""]]
    assert new_rows(finance) == []
    assert new_rows([["항목", "배점", "비고"], ["기술", "80", ""], ["가격", "20", ""]]) == []


def test_build_replaces_the_schedule_in_text_and_html(data):
    page = table_page([["구분", "1월", "2월", "3월"], ["분석", "■", "", ""], ["개발", "", "■", "■"]])
    out, log = build.trim_document([page], data / P.ORIGINALS / "가.pdf")
    assert out[0]["text"] == "추진 일정\n\n| 작업 | 기간 |\n| 분석 | 1월 |\n| 개발 | 2월 ~ 3월 |\n\n끝"
    table = out[0]["tables"][0]
    assert table["table_id"] == "R001_p001_t01" and (table["n_rows"], table["n_cols"]) == (3, 2) and "■" not in table["html"]
    assert [(r["종류"], r["처리"], r["이유"]) for r in log] == [("일정표", "바꿈", "작업 2개")]
