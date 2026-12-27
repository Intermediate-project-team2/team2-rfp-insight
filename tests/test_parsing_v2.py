"""파싱 V2 의 합성 데이터 테스트. 실제 RFP 본문은 쓰지 않는다."""
import csv
import io
import json
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

from src.parsers.v2.forms import drop_forms
from src.parsers.v2.inner_table import pull_out, requirement_of
from src.parsers.v2.markdown import to_markdown
from src.parsers.v2.schedule import grid_of, read_schedule
from src.parsers.v2.table_join import find_forms, join_tables
from src.parsers.v2.toc import find_toc

ROOT = Path(__file__).resolve().parents[1]


def text(page, body):
    return {"type": "text", "pages": [page], "text": body}


def table(page, rows):
    return {"type": "table", "pages": [page], "rows": rows}


def test_schedule_turns_colored_cells_into_periods():
    cells = [(0, i, 1, 1, name, None) for i, name in enumerate(["작업", "M1", "M2", "M3"])]
    cells += [(1, 0, 1, 1, "분석", None), (1, 1, 1, 1, "", "#0000FF"), (1, 2, 1, 1, "", "#0000FF"), (1, 3, 1, 1, "", None)]
    cells += [(2, 0, 1, 1, "시험", None), (2, 1, 1, 1, "", None), (2, 2, 1, 1, "", None), (2, 3, 1, 1, "", "#0000FF")]
    assert read_schedule(grid_of(cells, 3, 4)) == [["분석", "M1 ~ M2"], ["시험", "M3"]]


def test_ordinary_table_is_not_a_schedule():
    cells = [(r, c, 1, 1, f"{r}{c}가나", None) for r in range(3) for c in range(3)]
    assert read_schedule(grid_of(cells, 3, 3)) is None


def attachments():
    return [text(1, "사업 개요"), text(8, "[서식 1] 입찰 참가 신청서"), text(8, "상호와 대표자를 적는다"),
            text(9, "[서식 2] 보안서약서"), text(9, "비밀을 지키겠습니다"), text(10, "[붙임 1] 장비 목록"), text(10, "서버 2대")]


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
    blocks = [text(1, "제안요청서"), text(2, "목차\n1. 사업 개요 ........ 3\n2. 추진 계획 ........ 4\n3. 제안 안내 ........ 5"), text(3, "1. 사업 개요\n이 사업은 가상의 사업이다.")]
    assert find_toc(blocks) == ({1}, [2])


def test_table_cut_by_a_page_break_is_joined_and_repeated_header_removed():
    head = ["구분", "내용", "비고"]
    joined, repeated = join_tables([table(1, [head, ["가", "1", "a"]]), table(2, [head, ["나", "2", "b"]])], {})
    assert [(t["pages"], t["rows"]) for t in joined] == [([1, 2], [head, ["가", "1", "a"], ["나", "2", "b"]])]
    assert repeated == [head]


def test_repeated_forms_are_not_joined_together():
    blocks = [table(n, [["번호", f"R-{n}"], ["이름", f"기능 {n}"], ["설명", f"설명 {n}"]]) for n in (1, 2, 3)]
    forms = find_forms(blocks)
    assert list(forms) == [("번호", "이름")]
    assert len(join_tables(blocks, forms)[0]) == 3


def holding(page, rows, r, c, *pieces, **more):
    """r행 c열에 표가 든 표. pieces: 그 칸의 글과 표"""
    return table(page, rows) | {"inner": [(r, c, list(pieces))]} | more


def test_inner_tables_leave_their_name_and_follow_the_outer_table():
    deep, first = table(4, [["깊은", "표"]]), table(4, [["등급", "점수"], ["상", "5"]])
    first = holding(4, first["rows"], 1, 1, "5", deep)
    second = {"type": "table", "pages": [], "rows": [["가", "나"]]}               # 쪽을 모르면 바깥 표의 쪽을 따른다
    rows = [["요구사항 고유번호", "SFR-001"], ["요구사항 명칭", "좌석  예약"], ["세부내용", "펼친 글"]]
    outer = holding(3, rows, 2, 1, "기준", first, "끝", second, attached=True)
    out = pull_out([text(3, "앞"), outer, text(5, "뒤")], {})
    assert [(b.get("name"), b.get("title"), b["pages"], b.get("rows")) for b in out[1:-1]] == [
        (None, None, [3], rows[:2] + [["세부내용", "기준\n[표 안의 표 1]\n끝\n[표 안의 표 2]"]]),
        ("표 안의 표 1", "SFR-001 좌석 예약", [4], [["등급", "점수"], ["상", "5\n[표 안의 표 3]"]]),
        ("표 안의 표 3", "SFR-001 좌석 예약", [4], [["깊은", "표"]]),
        ("표 안의 표 2", "SFR-001 좌석 예약", [3], [["가", "나"]])]
    assert all(b["attached"] for b in out[1:-1]) and not any("inner" in b for b in out)
    assert rows[2][1] == "펼친 글"                                                  # 받은 블록은 바꾸지 않는다
    assert "[표 안의 표 1] SFR-001 좌석 예약\n\n| 등급 | 점수 |" in to_markdown({"blocks": out})


def test_same_inner_table_keeps_its_name_when_blocks_are_read_twice():
    a, b = (holding(1, [["펼친 글"]], 0, 0, table(1, [["가", "나"]])) for _ in range(2))
    names = {}
    assert [x["name"] for x in pull_out([a, b], names) if "name" in x] == ["표 안의 표 1", "표 안의 표 2"]
    assert [x["name"] for x in pull_out([dict(b)], names) if "name" in x] == ["표 안의 표 2"]


def test_table_moved_out_of_a_caption_gets_the_same_name_in_both_places():
    blocks = [text(1, "본문\n\uee80"), table(1, [["안", "쪽"]]), text(1, "\uee00\n설명"), table(1, [["바깥", "표"]])]
    out = pull_out(blocks, {})
    assert [b.get("text") or (b.get("name"), b["rows"]) for b in out] == [
        "본문", ("표 안의 표 1", [["안", "쪽"]]), "[표 안의 표 1]\n설명", (None, [["바깥", "표"]])]


@pytest.mark.parametrize("rows, found", [
    ([["요구사항 번호", "SFR-교육-001", "요구사항명", "가"], ["내용", "x"]], ("SFR-교육-001", "가")),
    ([["요구사항 ID", "요구사항 명칭", "내용"], ["PER-001", "속도", "x"], ["PER-002", "용량", "y"]], ("PER-002", "용량")),
    ([["요구사항 번호", "SFR-001"], ["요구사항 명칭", "가"], ["요구사항 번호", "SFR-002"], ["내용", "x"]], ("SFR-002", "")),
    ([["② 요구사항 고유번호", "", "ECR-002"], ["③ 명 칭", "", "장비"], ["내용", "", "x"]], ("ECR-002", "장비")),
    ([["SFR-003", ""], ["요구사항 명칭", "화면"], ["내용", "x"]], ("SFR-003", "화면")),
    ([["관리번호", "AB-001"], ["내용", "x"]], ("", "")),                              # 요구사항 표가 아니다
])
def test_requirement_of_the_row_is_found(rows, found):
    assert requirement_of(rows, len(rows) - 1) == found


def test_markdown_keeps_the_page_range_and_escapes_cells():
    doc = {"blocks": [text(1, "첫 쪽"), table(2, [["가|나", "줄1\n줄2"], ["1", "2"]]), text(3, "셋째 쪽")]}
    assert to_markdown(doc, pages=(2, 2)) == "<!-- 2쪽 -->\n\n| 가\\|나 | 줄1<br>줄2 |\n| --- | --- |\n| 1 | 2 |\n"


def test_light_modules_do_not_need_the_file_readers():
    code = "import sys, src.parsers.v2.schedule, src.parsers.v2.forms, src.parsers.v2.toc, src.parsers.v2.markdown, src.parsers.v2.inner_table; print({'rhwp','camelot','cv2','pymupdf'} & set(sys.modules))"
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "set()"


# ---- rhwp 가 읽지 못하는 HWP 고치기 (기록은 [종류, 깊이, 내용]) ----

@pytest.fixture
def fix():
    pytest.importorskip("olefile")
    from src.parsers.v2 import hwp_repair

    return hwp_repair


def style(*names):
    return bytearray(b"".join(struct.pack("<H", len(n) // 2) + n for n in names) + b"tail")


def test_records_survive_split_and_join(fix):
    records = [[66, 0, bytearray(b"abc")], [67, 1, bytearray(5000)], [26, 2, bytearray()]]      # 5000바이트는 크기를 따로 적는다
    assert fix.split(fix.join(records)) == records


def test_only_broken_style_names_are_blanked(fix):
    good, broken = "본문".encode("utf-16-le"), b"\x19\xd9A\x00"                                  # 짝이 없는 0xD919
    records = [[26, 0, style(good, good)], [26, 0, style(good, broken)]]
    assert fix.fix_style_names(records) == 1
    assert records == [[26, 0, style(good, good)], [26, 0, style(good, "  ".encode("utf-16-le"))]]


def tracked(text, ranges, shapes=((0, 1),), lines=(0,), last=True, level=1, controls=0):
    """변경 추적이 있는 문단. ranges: (시작, 끝, 종류). 17은 지운 글, 16은 새로 쓴 글"""
    codes = text.encode("utf-16-le")
    head = struct.pack("<IIHBBHHH", len(codes) // 2 | last << 31, controls, 0, 0, 0, len(shapes), len(ranges), len(lines)) + b"id"
    return [[66, level, bytearray(head)], [67, level + 1, bytearray(codes)], [68, level + 1, bytearray(b"".join(struct.pack("<II", *s) for s in shapes))],
            [69, level + 1, bytearray(b"".join(struct.pack("<I", at) + bytes(32) for at in lines))]] + (
            [[70, level + 1, bytearray(b"".join(struct.pack("<III", a, b, kind << 24) for a, b, kind in ranges))]] if ranges else [])


TABLE_SPOT = "\x0b" + "\0" * 6 + "\x0b"                          # 글 안에서 표가 놓인 자리


def table_with_caption(side, *caption, count=2):
    """설명이 있는 표가 든 문단. side: 설명의 자리(2 위, 3 아래)"""
    return [[66, 0, bytearray(b"host")], [71, 1, bytearray(b" lbt")], [87, 2, bytearray()],
            [72, 2, bytearray(struct.pack("<HHII", count, 0, 0, side))], *caption, [77, 2, bytearray(b"outer")], [72, 2, bytearray(b"cell")], [66, 2, bytearray(b"in cell")]]


@pytest.mark.parametrize("side", [2, 3])
def test_table_inside_a_caption_moves_next_to_the_outer_table(fix, side):
    held = [[71, 3, bytearray(b" lbt")], [77, 4, bytearray(b"inner")]]
    inner = tracked(TABLE_SPOT + "뒤\r", [], [(0, 5), (8, 6)], (0, 8), last=False, level=2, controls=1 << 11) + held
    words = tracked("설명\r", [], level=2)
    before, after = [[66, 0, bytearray(b"before")]], [[66, 0, bytearray(b"after")]]
    records = before + table_with_caption(side, *inner, *words) + after
    assert fix.lift_tables_out_of_captions(records, before=4) == 1

    # 있던 자리와 옮긴 표의 앞에 같은 순번(4)의 숨은 글자가 남고, 뒤의 위치는 하나씩 밀린다
    host = table_with_caption(side, *tracked("\uee04\r", [], [(0, 5)], last=False, level=2), *words)
    lifted = tracked("\uee84" + TABLE_SPOT + "뒤\r", [], [(0, 5), (9, 6)], (0, 9), last=False, level=0, controls=1 << 11)
    lifted += [[kind, level - 2, body] for kind, level, body in held]
    assert records == before + (lifted + host if side == 2 else host + lifted) + after


def test_plain_caption_and_table_inside_a_cell_stay(fix):
    records = table_with_caption(3, [66, 2, bytearray(b"words")]) + [[71, 3, bytearray(b" lbt")], [77, 4, bytearray(b"in cell")]]
    copy = [[kind, level, bytearray(body)] for kind, level, body in records]
    assert fix.lift_tables_out_of_captions(records) == 0 and records == copy


def test_pictures_point_to_the_number_of_their_file(fix):
    picture = lambda n: [85, 0, bytearray(71) + struct.pack("<H", n) + b"rest"]
    info = [[18, 0, bytearray(struct.pack("<HH", 1, 8))], [18, 0, bytearray(struct.pack("<HH", 0, 5))], [18, 0, bytearray(struct.pack("<HH", 0x21, 3))]]
    files = fix.picture_files(info)
    assert files == [8, None, 3]                                  # 둘째는 문서 밖의 파일이다
    records = [picture(n) for n in (1, 2, 3, 9)]
    assert fix.fix_picture_numbers(records, files) == 1
    assert records == [picture(n) for n in (8, 2, 3, 9)]


@pytest.mark.parametrize("before, after, removed", [
    (tracked("105점\r", [(2, 3, 16), (0, 2, 17)], [(0, 7), (2, 9)]), tracked("5점\r", [(0, 1, 16)], [(0, 9)]), "10"),
    (tracked("하나 둘 셋\r", [(3, 5, 17)], [(0, 1), (5, 2)], (0, 5)), tracked("하나 셋\r", [], [(0, 1), (3, 2)], (0, 3)), "둘 "),
    (tracked("남은 글 지운 글\r", [(4, 10, 17)], last=False), tracked("남은 글\r", [(4, 5, 17)], last=False), " 지운 글"),      # 문단 끝 줄바꿈과 그 표시는 남는다
])
def test_text_deleted_with_change_tracking_is_cut(fix, before, after, removed):
    assert fix.cut_deleted_text(before) == (removed, 0)
    assert before == after


@pytest.mark.parametrize("ranges, kept", [([(0, 2, 16)], 0), ([(3, 4, 17)], 0), ([(0, 3, 17)], 1)])
def test_new_text_paragraph_ends_and_objects_are_not_cut(fix, ranges, kept):
    text = "글\x0b끝\r" if kept else "글과끝\r"                    # 0x0B 는 표나 그림이 놓인 자리다
    records = tracked(text, ranges)
    assert fix.cut_deleted_text(records) == ("", kept)
    assert records == tracked(text, ranges)


class FakeOle:
    """olefile 대신 쓰는, 스트림 셋짜리 HWP"""

    def __init__(self, streams):
        self.streams, self.fp = streams, io.BytesIO()

    __enter__ = lambda self: self
    __exit__ = lambda self, *_: None
    openstream = lambda self, name: io.BytesIO(self.streams[self.key(name)])
    get_size = lambda self, name: len(self.streams[self.key(name)])
    listdir = lambda self: [name.split("/") for name in self.streams]
    key = staticmethod(lambda name: name if isinstance(name, str) else "/".join(name))

    def write_stream(self, name, data):
        assert len(data) == self.get_size(name)
        self.streams[self.key(name)] = data
        self.fp = io.BytesIO(b"written")


def fake_hwp(fix, monkeypatch, info, body, level):
    def packed(records):
        deflate = zlib.compressobj(level, zlib.DEFLATED, -15)
        return deflate.compress(fix.join(records)) + deflate.flush()

    ole = FakeOle({"FileHeader": bytes(36) + b"\1" + bytes(3), "DocInfo": packed(info), "BodyText/Section0": packed(body)})
    monkeypatch.setattr(fix.olefile, "isOleFile", lambda _: True)
    monkeypatch.setattr(fix.olefile, "OleFileIO", lambda *_, **__: ole)
    return ole


def test_repair_writes_only_the_streams_that_changed(fix, monkeypatch):
    info = [[26, 0, style(b"\x19\xd9", b"\x19\xd9")]]
    ole = fake_hwp(fix, monkeypatch, info, [[66, 0, bytearray(b"same")]], 0)
    body = ole.streams["BodyText/Section0"]
    data, notes = fix.repair(b"original")
    assert data == b"written" and notes == ["HWP를 고쳐서 읽음: 깨진 스타일 이름 2개를 비움"]
    assert fix.split(zlib.decompressobj(-15).decompress(ole.streams["DocInfo"])) == [[26, 0, style(b" \0", b" \0")]]
    assert ole.streams["BodyText/Section0"] == body


def test_repair_reports_the_deleted_text_it_cut(fix, monkeypatch):
    ole = fake_hwp(fix, monkeypatch, [], tracked("105점\r", [(0, 2, 17)]), 0)
    assert fix.repair(b"original") == (b"written", ["HWP를 고쳐서 읽음: 변경 추적으로 지운 글 2자를 뺌"])
    assert fix.split(zlib.decompressobj(-15).decompress(ole.streams["BodyText/Section0"])) == tracked("5점\r", [])


def test_repair_leaves_a_healthy_file_alone(fix, monkeypatch):
    fake_hwp(fix, monkeypatch, [[26, 0, style(b"A\0", b"A\0")]], [[66, 0, bytearray(b"same")]], 0)
    assert fix.repair(b"original") == (b"original", [])


def test_repair_gives_back_the_original_when_the_new_stream_does_not_fit(fix, monkeypatch):
    fake_hwp(fix, monkeypatch, [[26, 0, style(b"\x19\xd9", b"\x19\xd9")]], [], 0)
    monkeypatch.setattr(fix, "join", lambda records: os.urandom(5000))
    assert fix.repair(b"original") == (b"original", ["HWP에 고칠 곳이 있는지 확인하지 못함"])


def test_file_that_is_not_hwp5_is_returned_as_it_is(fix):
    assert fix.repair(b"PK not an ole file") == (b"PK not an ole file", [])


# ---- 파일을 읽는 부분 (rhwp, Camelot 이 있어야 한다) ----

@pytest.fixture
def cli():
    pytest.importorskip("rhwp")
    pytest.importorskip("camelot")
    from src.parsers.v2 import __main__

    return __main__


def write_pdf(path):
    """표가 하나 있는 한 쪽짜리 PDF"""
    import pymupdf

    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "Sample notice for the parser test, not a real document at all.")
        for y in (100, 130, 160):
            page.draw_line((72, y), (372, y))
        for x in (72, 222, 372):
            page.draw_line((x, 100), (x, 160))
        for x, y, word in ((80, 120, "Item"), (230, 120, "Value"), (80, 150, "Server"), (230, 150, "Two")):
            page.insert_text((x, y), word)
        doc.save(path)


def test_cli_reads_a_folder_and_does_not_overwrite_a_version(tmp_path, cli):
    write_pdf(tmp_path / "data/raw/originals/a.pdf")
    cli.main(["--root", str(tmp_path), "--no-ocr"])

    out = tmp_path / "data/parsed/v2"
    doc = json.loads((out / "a.pdf.json").read_text(encoding="utf-8"))
    assert [b["rows"] for b in doc["blocks"] if b["type"] == "table"] == [[["Item", "Value"], ["Server", "Two"]]]
    assert "| Server | Two |" in (out / "a.pdf.md").read_text(encoding="utf-8")
    with open(out / "report.csv", encoding="utf-8-sig", newline="") as f:
        row = next(csv.DictReader(f))
    assert (row["파일"], row["상태"], row["빠진 글자"]) == ("a.pdf", "정상", "0")
    assert (out / "forms.csv").exists() and "a.pdf" in (out / "review.html").read_text(encoding="utf-8")

    with pytest.raises(SystemExit) as e:
        cli.main(["--root", str(tmp_path), "--no-ocr"])
    assert "쓰지 않는다" in str(e.value.code)


def test_cli_finishes_the_other_documents_and_exits_1_when_one_fails(tmp_path, cli):
    write_pdf(tmp_path / "in/good.pdf")
    (tmp_path / "in/bad.hwp").write_bytes(b"not a hwp file")
    with pytest.raises(SystemExit) as e:
        cli.main(["--root", str(tmp_path), "--input", str(tmp_path / "in"), "--parse-version", "p3", "--no-ocr"])
    assert e.value.code == 1
    out = tmp_path / "data/parsed/p3"
    assert (out / "good.pdf.json").exists() and not (out / "bad.hwp.json").exists()
    with open(out / "report.csv", encoding="utf-8-sig", newline="") as f:
        assert {r["파일"]: r["상태"] for r in csv.DictReader(f)} == {"bad.hwp": "실패", "good.pdf": "정상"}


@pytest.mark.parametrize("name", ["final", "", "../p2"])
def test_cli_refuses_the_baseline_folder_and_bad_names(tmp_path, cli, name):
    write_pdf(tmp_path / "data/raw/originals/a.pdf")
    with pytest.raises(SystemExit) as e:
        cli.main(["--root", str(tmp_path), "--parse-version", name])
    assert "버전 이름" in str(e.value.code)
    assert not (tmp_path / "data/parsed").exists()


def test_cli_leaves_nothing_behind_when_there_is_no_input(tmp_path, cli):
    (tmp_path / "data/raw/originals").mkdir(parents=True)
    with pytest.raises(SystemExit) as e:
        cli.main(["--root", str(tmp_path)])
    assert "--input" in str(e.value.code)
    assert not (tmp_path / "data/parsed").exists()
