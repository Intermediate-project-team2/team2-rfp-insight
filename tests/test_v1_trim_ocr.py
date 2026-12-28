"""v1_trim 의 그림 읽기: 읽을 그림 고르기, 모델이 쓴 글 바꾸기, 쪽 글 바꾸기, 저장. 모델은 가짜를 쓴다."""
import csv
import json

import pymupdf
import pytest
from PIL import Image, ImageDraw

from src.chunking import chunk_common as C
from src.parsers import data_paths as P
from src.parsers.v1_trim import build, picture_areas, picture_model, with_ocr
from src.parsers.v1_trim.from_v1 import FIGURE
from src.parsers.v1_trim.picture_areas import cropped, shape_of, wanted
from src.parsers.v1_trim.picture_model import lines_of, read
from src.parsers.v1_trim.pictures import above_table
from src.parsers.v1_trim.with_ocr import new_text


class FakeModel:
    """지시문마다 정해 둔 답을 한다. 답이 None 이면 끝까지 쓰지 못한 것이다."""

    def __init__(self, table="<fcel>항목<fcel>값<nl>", text="글"):
        self.answers, self.asked = {picture_model.TABLE: table, picture_model.TEXT: text}, []

    def ask(self, image, task):
        self.asked.append(task)
        return self.answers[task] or "6 개월" * 9, self.answers[task] is not None


# ---------- 모델이 쓴 글 ----------

def test_table_marks_become_rows():
    text = "<fcel>구분<lcel><fcel>표시<nl><fcel>① 가<fcel>나<br>다<fcel>☒<nl><ucel><fcel>라<ecel><nl><ecel><ecel><ecel><nl>"
    assert lines_of(text.replace("<br>", "\n")) == "구분 |  | 표시\n① 가 | 나 다 | ■\n | 라"


def test_plain_text_and_circled_numbers():
    assert lines_of("제목\n\n  $\\textcircled{2}$ 둘째  줄\\(^{{*}}\\) [\\(\\underline{\\text{별첨}}\\) 1]") == "제목\n② 둘째 줄* [별첨 1]"


def test_endless_table_is_read_again_as_text_then_given_up():
    model = FakeModel(table=None)
    assert read(model, grid()) == ("글", "글") and model.asked == [picture_model.TABLE, picture_model.TEXT]
    assert read(FakeModel(table=None, text=None), grid()) == (None, "못 읽음")
    model = FakeModel()
    assert read(model, grid())[1] == "표" and model.asked == [picture_model.TABLE]


def test_title_above_the_table_is_read_once():
    page = Image.new("RGB", (600, 500), "white")
    page.paste(grid(), (0, 100))
    ImageDraw.Draw(page).rectangle([200, 40, 400, 60], fill="black")
    model = FakeModel(table="<fcel>항목<fcel>값<nl>", text="항목\n결과서\n.")
    text, how = read(model, page)
    assert model.asked == [picture_model.TABLE, picture_model.TEXT] and how == "표" and lines_of(text) == "결과서\n항목 | 값"
    model = FakeModel()
    assert read(model, grid())[0] == "<fcel>항목<fcel>값<nl>" and model.asked == [picture_model.TABLE]   # 표 위에 아무것도 없다
    ImageDraw.Draw(page).rectangle([200, 70, 400, 95], fill="black")          # 표 바로 위의 글자도 중간에서 자르지 않는다
    assert above_table(page).height >= 96


# ---------- 읽을 그림 ----------

@pytest.mark.parametrize("tables, kind, chosen", [
    ([(0, 0), (30, 0.6)], "첨부물", [0, 1]),
    ([(0, 0), (30, 0.6)], "그림뿐인 쪽", [0, 1]),
    ([(0, 0), (3, 0.6)], "그림뿐인 쪽", []),
    ([(0, 0), (30, 0.6)], "본문", [1]),
    ([(18, 0.02), (6, 0.5)], "본문", []),                         # 구성도: 칸이 많아도 좁거나, 넓어도 칸이 적다
])
def test_which_pictures_are_read(tables, kind, chosen):
    assert wanted(tables, kind) == chosen


def grid(width=600, height=400, rows=6, cols=4):
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for r in range(rows + 1):
        draw.line([(10, 10 + r * (height - 20) // rows), (width - 10, 10 + r * (height - 20) // rows)], "black", 2)
    for c in range(cols + 1):
        draw.line([(10 + c * (width - 20) // cols, 10), (10 + c * (width - 20) // cols, height - 10)], "black", 2)
    for n in range(rows):                                         # 칸마다 다른 글 대신 크기가 다른 점
        draw.ellipse([40 + n * 20, 25 + n * 63, 60 + n * 45, 45 + n * 63], "black")
    return image


def test_cropped_picture_keeps_both_shapes():
    part, hidden = cropped(grid(), [100, 50, 500, 350])
    assert part.size == (400, 300) and hidden.size == (600, 300) and hidden.getpixel((50, 150)) == (255, 255, 255)
    assert cropped(grid(), [0, 0, 600, 400]) == [] and cropped(grid(), [5, 5, 5, 5]) == []


def pdf_with(path, places, image):
    image.save(path.with_suffix(".png"))
    with pymupdf.open() as document:
        for boxes in places:
            page = document.new_page()
            for box in boxes:
                page.insert_image(pymupdf.Rect(box), filename=str(path.with_suffix(".png")), keep_proportion=False)
        document.save(path)
    return path


def test_picture_is_taken_from_the_original_when_it_is_there(tmp_path, monkeypatch):
    pdf = pdf_with(tmp_path / "a.pdf", [[(50, 50, 500, 350)]], grid())
    stored = grid().resize((1200, 800))
    monkeypatch.setattr(picture_areas, "pictures_in_hwp", lambda path: [Image.effect_noise((300, 200), 90).convert("RGB"), stored])
    found = picture_areas.find_pictures(pdf, "a.hwp", {1: "본문"})
    assert [(p["table"], p["source"]) for p in found[1]] == [(True, "HWP")] and found[1][0]["image"] is stored
    monkeypatch.setattr(picture_areas, "pictures_in_hwp", lambda path: [Image.effect_noise((300, 200), 90).convert("RGB")])
    assert picture_areas.find_pictures(pdf, "a.hwp", {1: "본문"})[1][0]["source"] == "PDF"
    assert picture_areas.find_pictures(pdf, None, {1: "본문"})[1][0]["source"] == "PDF"


def test_covered_picture_is_read_as_it_looks(tmp_path, monkeypatch):
    pdf = pdf_with(tmp_path / "a.pdf", [[(50, 50, 500, 350)]] * 2, grid())
    with pymupdf.open(pdf) as document:
        document[0].draw_rect(pymupdf.Rect(300, 250, 400, 270), color=None, fill=(0, 1, 0))      # 일부를 가린 도형
        document[1].draw_rect(pymupdf.Rect(300, 400, 400, 420), color=None, fill=(0, 1, 0))      # 그림 밖의 도형
        document.saveIncr()
    monkeypatch.setattr(picture_areas, "pictures_in_hwp", lambda path: [grid().resize((1200, 800))])
    found = picture_areas.find_pictures(pdf, "a.hwp", {1: "첨부물", 2: "첨부물"})
    assert [found[n][0]["source"] for n in (1, 2)] == ["PDF", "HWP"]
    image = found[1][0]["image"]
    assert image.getpixel((int(image.width * 300 / 450), int(image.height * 210 / 300))) == (0, 255, 0)


def test_strips_are_joined_and_logos_are_skipped(tmp_path):
    pdf = pdf_with(tmp_path / "a.pdf", [[(50, 50, 500, 200), (50, 200, 500, 350), (10, 700, 60, 730)]], grid())
    with pymupdf.open(pdf) as document:
        assert [tuple(round(v) for v in a) for a in picture_areas.areas_of(document[0])] == [(50, 50, 500, 350)]


def test_banner_on_every_page_is_not_read(tmp_path):
    banner = Image.linear_gradient("L").resize((400, 60)).convert("RGB")
    pdf = pdf_with(tmp_path / "a.pdf", [[(50, 50, 500, 150)]] * 3, banner)
    assert picture_areas.find_pictures(pdf, None, {1: "첨부물", 2: "첨부물", 3: "첨부물"}) == {1: [], 2: [], 3: []}
    assert len(picture_areas.find_pictures(pdf, None, {1: "첨부물", 2: "첨부물"})[1]) == 1


def test_shape_ignores_size_and_brightness():
    assert shape_of(grid()) @ shape_of(grid().resize((300, 200)).point(lambda v: v // 2 + 60)) > picture_areas.SAME


# ---------- 쪽의 글 ----------

BODY = f"1. 개요\n본문\n\n{FIGURE}\n구분\n값"


@pytest.mark.parametrize("text, printed, texts, expected, same, done", [
    (BODY, [], ["가 | 나"], f"1. 개요\n본문\n\n{FIGURE}\n가 | 나", 2, "바꿈"),
    (BODY, [], [], "1. 개요\n본문", 2, "V1 의 글을 뺌"),            # 본문의 구성도
    (BODY, [], ["가", None], BODY, 6, "그대로(못 읽음)"),
    ("본문", [], ["가 | 나"], f"본문\n\n{FIGURE}\n가 | 나", 1, "더함"),
    ("본문", [], [], "본문", 1, "그대로"),
    ("[OCR]\n붙임 3\n옛 글", ["붙임 3"], ["가 | 나"], f"붙임 3\n\n{FIGURE}\n가 | 나", 0, "바꿈"),
    ("[OCR]\n옛 글", ["가 나"], ["가 | 나", ""], f"{FIGURE}\n가 | 나", 0, "바꿈"),   # 제목이 그림의 글에 있으면 다시 적지 않는다
    ("[OCR]\n옛 글", [], [], "[OCR]\n옛 글", 2, "그대로(그림뿐인 쪽)"),
])
def test_page_text(text, printed, texts, expected, same, done):
    assert new_text(text, printed, texts) == (expected, same, done)


def test_pages_whose_picture_text_was_dropped_are_not_read_again():
    v1 = {1: BODY, 2: "본문", 3: "[OCR]\n글", 4: "본문"}
    assert with_ocr.kinds_of(v1, {1: "1. 개요", 2: "본문", 3: "[OCR]\n글", 4: BODY}) == {2: "본문", 3: "그림뿐인 쪽", 4: "본문"}


# ---------- 저장 ----------

@pytest.fixture
def data(tmp_path):
    """그림이 첫 쪽에 있는 문서 하나짜리 데이터 폴더. 원본은 HWP 가 아니다."""
    rows = [{"doc_id": "R001", "duplicate_of": None, "doc": "가", "page": p, "text": t, "tables": []} for p, t in ((1, BODY), (2, "2. 본문"))]
    rows.append({"doc_id": "R002", "duplicate_of": "R001", "doc": "나", "page": 1, "text": BODY, "tables": []})
    for version in (None, build.VERSION):
        folder = tmp_path / P.final_dir(version)
        folder.mkdir(parents=True)
        made = [dict(r, line_tables=[[], [], None, None, None, None]) if version and r["page"] == 1 and r["doc_id"] == "R001" else r for r in rows]
        (folder / P.FINAL_PAGES).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in made), encoding="utf-8")
        (folder / P.FINAL_METADATA).write_text("doc_id\nR001\n", encoding="utf-8")
    (tmp_path / P.PDF).mkdir(parents=True)
    pdf_with(tmp_path / P.PDF / "R001_가.pdf", [[(50, 50, 500, 350)], []], grid())
    (tmp_path / P.ORIGINALS).mkdir(parents=True)
    (tmp_path / P.ORIGINALS / "가.pdf").write_bytes(b"")
    with open(tmp_path / P.DOC_IDS, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["doc_id", "doc", "original_file"], ["001", "가", "가.pdf"], ["002", "나", "나.pdf"]])
    return tmp_path


def test_only_the_picture_page_changes_and_readings_are_kept(data):
    model = FakeModel()
    out = with_ocr.main(data, model=model)
    before = [json.loads(line) for line in open(data / P.final_dir(build.VERSION) / P.FINAL_PAGES, encoding="utf-8")]
    after = [json.loads(line) for line in open(out / P.FINAL_PAGES, encoding="utf-8")]
    assert after[0]["text"] == f"1. 개요\n본문\n\n{FIGURE}\n항목 | 값" and after[0]["line_tables"] == [[], [], None, None, None]
    assert after[1:] == before[1:]
    record = json.loads((out / build.RECORD).read_text(encoding="utf-8"))
    assert record["parse_version"] == with_ocr.VERSION and record["model"]["revision"] == picture_model.REVISION
    again = FakeModel()                                           # 읽은 글이 남아 있으면 모델을 부르지 않고 같은 결과를 만든다
    second = with_ocr.main(data, version="again", model=again)
    assert model.asked == [picture_model.TABLE] and again.asked == []
    assert (second / P.FINAL_PAGES).read_bytes() == (out / P.FINAL_PAGES).read_bytes()
    with pytest.raises(SystemExit, match="덮어쓰지"):
        with_ocr.main(data, model=model)


def test_nothing_is_written_without_the_trimmed_version_or_the_pdf(data):
    next((data / P.PDF).glob("*.pdf")).unlink()
    with pytest.raises(SystemExit, match="찾지 못한"):
        with_ocr.main(data, model=FakeModel())
    (data / P.final_dir(build.VERSION) / P.FINAL_PAGES).unlink()
    with pytest.raises(SystemExit, match="먼저 실행"):
        with_ocr.main(data, model=FakeModel())
    assert not (data / P.final_dir(with_ocr.VERSION)).exists()


def test_reads_the_base_version_it_is_given(data):
    """v1-trim 과 다른 이름으로 만든 파싱본이 함께 있으면, 준 이름의 글과 메타데이터를 읽고 그 해시를 적는다."""
    old, new = data / P.final_dir(build.VERSION), data / P.final_dir("v1-trim-b")
    new.mkdir()
    (new / P.FINAL_PAGES).write_text((old / P.FINAL_PAGES).read_text(encoding="utf-8").replace("2. 본문", "2. 새 규칙의 본문"), encoding="utf-8")
    (new / P.FINAL_METADATA).write_text("doc_id\nR001\nR002\n", encoding="utf-8")
    out = with_ocr.main(data, version="v1-trim-b-ocr", model=FakeModel(), base_version="v1-trim-b")
    assert "2. 새 규칙의 본문" in (out / P.FINAL_PAGES).read_text(encoding="utf-8")
    assert (out / P.FINAL_METADATA).read_bytes() == (new / P.FINAL_METADATA).read_bytes()
    inputs = json.loads((out / build.RECORD).read_text(encoding="utf-8"))["inputs"]
    assert inputs["v1-trim-b"] == C.file_sha256(new / P.FINAL_PAGES) and build.VERSION not in inputs


def test_missing_base_version_is_named_in_the_message(data):
    with pytest.raises(SystemExit, match="--parse-version v1-trim-b 을 먼저 실행"):
        with_ocr.main(data, version="v1-trim-b-ocr", model=FakeModel(), base_version="v1-trim-b")
    assert not (data / P.final_dir("v1-trim-b-ocr")).exists()
