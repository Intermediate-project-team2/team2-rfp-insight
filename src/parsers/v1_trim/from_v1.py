"""V1 최종본의 쪽 글에서 목차와 빈칸 서식을 빼고 일정표를 [작업, 기간] 표로 바꾼다. 쪽번호와 나머지 줄의 글은 V1 그대로다.

목차, 서식, 일정표의 규칙은 toc.py, forms.py, schedule.py 에 있다. V1 의 글을 그 규칙이 읽는 블록으로 바꾸는 것은 여기서만 한다.
"""
import re
from html import escape
from html.parser import HTMLParser

from src.chunking import chunk_common as C

from .forms import drop_forms
from .schedule import NO_BAR, grid_of, period_rows, read_schedule
from .text import squash, text_of_block
from .toc import TOC_ENTRY, TOC_ITEM, TOC_TITLE, find_toc

# V1 은 목차의 점선을 '…' 하나로 줄여 적는다. toc.py 의 규칙이 알아보게 탭으로 바꾼다(찾을 때만 쓰고 결과에는 넣지 않는다)
LEADER = re.compile(r"\s*…\s*(?=\d+\s*$)")
SPACED = re.compile(r"\S.{1,60}\s\d{1,3}$")                       # 점선 없이 빈칸만 있는 목차의 줄: "1. 사업 일반 1"
FIGURE = "[그림 속 글자(OCR)]"                                     # V1 이 그림에서 읽은 글 앞에 적는 표시
# 이름은 서식이지만 발주기관이 이 사업의 값을 채워 넣은 법정 서식. 사업기간 산정 근거나 심의 결과가 들어 있어 남긴다
FILLED = re.compile(r"영향평가(?:검토)?결과서|영향평가단계|예산편성.{0,40}재평가|적정사업기간.{0,8}산정|추정사업기간|과업내용.{0,10}(?:심의|확정)")


def cells_of(line):
    """표 한 행의 칸. 줄바꿈 표시(<br>)는 실제 줄바꿈으로 바꾼다."""
    return [c.strip().replace("<br>", "\n") for c in line.strip().removeprefix("|").removesuffix("|").split("|")]


def blocks_of_pages(pages):
    """{쪽: 글} -> toc.py, forms.py 가 읽는 블록. 글은 한 줄이, 표는 이어진 '|' 줄이 한 블록이다. lines: 블록이 차지하는 (쪽, 줄 번호)"""
    out = []
    for page, text in sorted(pages.items()):
        table = None
        for n, line in enumerate(text.split("\n")):
            if line.startswith("|"):
                if table is None:
                    table = {"type": "table", "pages": [page], "rows": [], "lines": []}
                    out.append(table)
                table["rows"].append(cells_of(line))
                table["lines"].append((page, n))
                continue
            table = None
            if line.strip():
                out.append({"type": "text", "pages": [page], "text": line.strip(), "lines": [(page, n)]})
    return out


def mixed_toc(blocks):
    """표지나 본문과 한 쪽에 섞여 있어 find_toc 이 못 찾은 목차. 반환: 블록 번호 집합

    앞 20쪽에서 '목차' 제목부터, 끝의 쪽번호가 줄어들지 않고 이어지는 마지막 줄까지다. 그런 줄이 3개가 안 되면 목차로 보지 않는다."""
    for start, b in enumerate(blocks):
        if b["pages"][0] > 20 or b["type"] != "text" or not TOC_TITLE.fullmatch(squash(b["text"])):
            continue
        end, last, entries = start, 0, 0
        for i, line in enumerate(blocks[start + 1:], start + 1):
            text = LEADER.sub("\t", line.get("text", ""))
            number = re.search(r"(\d{1,3})[\s\-]*$", text)
            if number and (TOC_ENTRY.match(text) or SPACED.match(text)) and int(number[1]) >= last:
                end, last, entries = i, int(number[1]), entries + 1
            elif not (line["type"] == "text" and TOC_ITEM.match(text) and len(text) <= 50):   # 쪽번호가 없는 장 제목은 건너뛴다
                break
        if entries < 3:
            continue
        found = set(range(start, end + 1))
        page = [i for i, b in enumerate(blocks) if b["pages"] == blocks[end]["pages"] and i not in found]
        if page and page[0] == end + 1 and blocks[page[0]].get("text") == FIGURE:             # 목차 쪽의 머리 그림에서 읽은 글만 남으면 함께 뺀다
            found |= set(page)
        return found
    return set()


def is_filled(part):
    """발주기관이 채운 법정 서식인지. 제목이 그림 속에 있기도 해서 앞부분의 글도 본다."""
    return bool(FILLED.search(squash(part["title"] + "".join(map(text_of_block, part["blocks"])))[:400]))


def find_drops(pages):
    """버릴 줄을 찾는다. 반환: (버릴 (쪽, 줄 번호) 집합, 버린 자리에 적을 글 {(쪽, 줄 번호): 글}, 기록)

    기록: 목차와 서식마다 {종류, 이름, 제목, 첫 쪽, 끝 쪽, 처리, 이유, 글자}"""
    blocks = blocks_of_pages(pages)
    toc, _ = find_toc([dict(b, text=LEADER.sub("\t", b["text"])) if b["type"] == "text" else b for b in blocks])
    toc = toc or mixed_toc(blocks)
    drops, notes, log = set(), {}, []

    def write(kind, part, done, why):
        size = sum(len(squash(text_of_block(b))) for b in part["blocks"])
        log.append({"종류": kind, "이름": part["name"], "제목": part["title"], "첫 쪽": part["pages"][0], "끝 쪽": part["pages"][-1],
                    "처리": done, "이유": why, "글자": size})

    if toc:
        found = [blocks[i] for i in sorted(toc)]
        drops |= {at for b in found for at in b["lines"]}
        write("목차", {"name": "목차", "title": "", "pages": [found[0]["pages"][0], found[-1]["pages"][-1]], "blocks": found}, "버림", "목차")
    _, _, parts = drop_forms([b for i, b in enumerate(blocks) if i not in toc], (), len(pages))
    filled = None                                                 # 바로 앞의 서식이 발주기관이 채운 것이면 그 서식
    for part in parts:
        # 이름표가 한 쪽에 두 번 찍힌 서식은 둘로 나뉜다. 뒤의 것도 같은 서식이다
        again = filled and re.search(r"\d", part["name"]) and squash(part["name"]) == squash(filled["name"]) and part["pages"][0] == filled["pages"][-1]
        filled = part if again or is_filled(part) else None
        if part["why"] == "붙임·양식·별첨·별표":                    # 서식이 아닌 첨부물
            continue
        if part["done"] != "버림":
            write("서식", part, "남김", part["why"])
        elif filled:
            write("서식", part, "남김", "발주기관이 채움")
        else:
            lines = [at for b in part["blocks"] for at in b["lines"]]
            drops |= set(lines)
            notes[lines[0]] = " ".join(f"{part['name']} {part['title']}".split()) + "(생략)"
            write("서식", part, "버림", part["why"])
    return drops, notes, log


def trim_page(page, text, drops, notes):
    """한 쪽의 남은 줄. 반환: [(원래 줄 번호, 글)]. 뺀 자리에 빈 줄이 겹치면 하나만 둔다. 뺀 것이 없는 쪽은 그대로다."""
    lines = list(enumerate(text.split("\n")))
    if not any((page, n) in drops for n, _ in lines):
        return lines
    out = []
    for n, line in lines:
        if (page, n) in notes:
            out += [(n, ""), (n, notes[page, n]), (n, "")]        # 앞뒤 글과 한 문단이 되지 않게 빈 줄로 뗀다
        elif (page, n) not in drops:
            out.append((n, line))
    out = [x for i, x in enumerate(out) if x[1].strip() or i and out[i - 1][1].strip()]
    while out and not out[-1][1].strip():
        out.pop()
    return out or [(0, "")]


class Cells(HTMLParser):
    """V1 표의 HTML 을 [(행, 열, 행 수, 열 수, 글)] 로 읽는다."""

    def __init__(self, html):
        super().__init__()
        self.found, self.used, self.rows, self.col, self.cell = [], set(), 0, 0, None
        self.feed(html)
        self.cols = max((c + 1 for _, c in self.used), default=0)

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows, self.col = self.rows + 1, 0
        elif tag in ("td", "th"):
            size = dict(attrs)
            self.cell = [int(size.get("rowspan") or 1), int(size.get("colspan") or 1), ""]
        elif tag == "br" and self.cell:
            self.cell[2] += " "

    def handle_data(self, data):
        if self.cell:
            self.cell[2] += data

    def handle_endtag(self, tag):
        if tag not in ("td", "th") or not self.cell:
            return
        (height, width, text), self.cell, row = self.cell, None, self.rows - 1
        while (row, self.col) in self.used:                       # 위 행에서 내려온 병합 칸은 건너뛴다
            self.col += 1
        self.used |= {(row + i, self.col + j) for i in range(height) for j in range(width)}
        self.found.append((row, self.col, height, width, text.strip()))


def schedule_of(html):
    """V1 표 하나를 [[작업, 기간]] 으로 읽는다. 일정표가 아니면 None 이나 []. V1 은 색칠한 칸을 ■ 로 적으므로, 기간 열에서 ■ 로 시작하는 칸을 색이 있는 칸으로 본다."""
    table = Cells(html)
    if table.rows < 3 or not (found := period_rows(grid_of([(*c, None) for c in table.found], table.rows, table.cols))):
        return None
    last, first = found
    cells = []
    for r, c, height, width, text in table.found:
        bar = r > last and (c >= first or text == "■") and text.startswith("■")   # 작업 이름 앞의 ■ 는 글머리표다
        cells.append((r, c, height, width, text.removeprefix("■") if bar else text, "■" if bar else None))
    return read_schedule(grid_of(cells, table.rows, table.cols))


def schedules_of(record):
    """한 쪽의 일정표. 반환: [(표 ID, 표가 있는 줄 번호들, 새 표의 줄들, 새 표의 HTML, 작업 수)]

    작업의 절반 이상에 막대가 없으면(재무 현황 서식 등) 바꾸지 않는다. 글에서 어느 표인지 확실하지 않은 것도 그대로 둔다."""
    blocks = C.blocks_of(record["text"])
    links = {tid: (i, same) for tid, i, same, _ in C.table_links(record, blocks)}
    out = []
    for table in record["tables"]:
        schedule = schedule_of(table["html"])
        if not schedule or sum(when == NO_BAR for _, when in schedule) * 2 >= len(schedule):
            continue
        block, same = links.get(table["table_id"], (None, 0))
        if same < 0.9 or sum(i == block for i, _ in links.values()) > 1:
            continue
        lines = [record["text"].count("\n", 0, start) for start, _ in blocks[block][1]]
        part = any(re.search(r"\(\d+/\d+", when) for _, when in schedule)
        rows = [["작업", "기간" + "(k/n: 그 기간을 n칸으로 나눈 것 가운데 k번째 칸)" * part], *schedule]
        html = "".join("<tr>" + "".join(f"<td>{escape(c, quote=False)}</td>" for c in row) + "</tr>" for row in rows)
        out.append((table["table_id"], lines, [f"| {name} | {when} |" for name, when in rows], f"<table>{html}</table>", len(schedule)))
    return out
