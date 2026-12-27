"""PDF 읽기: 본문 줄과 표를 순서대로 놓고, 머리말·꼬리말을 빼고, 쪽을 넘는 표를 잇는다."""
import re
from collections import Counter

import pymupdf

from .pdf_tables import add_header, clean, frame_body, has_grid, leftovers, misread, tables_camelot, tables_pymupdf
from .schedule import read_schedule
from .table_join import box_to_text, find_forms, join_tables, split_forms
from .text import squash

PAGE_NO = re.compile(r"[-–]\s*\d+\s*[-–]")                      # 쪽번호: "-11-"


def page_blocks(page, tables):
    """본문 줄과 표를 위에서 아래 순서로 놓는다. 표 안의 글자는 본문에서 뺀다."""
    items = []
    for table in tables:
        rows = [row for row in table["rows"] if any(row)]
        if rows:
            items.append((table["box"].y0, table["box"].x0, {"type": "table", "rows": rows, "grid": table.get("grid")}))
        for line in leftovers(page, table):                      # 칸에서 빠진 글자는 표 바로 뒤에 글로 남긴다
            items.append((table["box"].y1, table["box"].x0, {"type": "text", "text": line}))
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block["lines"]:
            box = pymupdf.Rect(line["bbox"])
            center = (box.tl + box.br) / 2
            text = clean("".join(span["text"] for span in line["spans"]))
            if text and not any(center in t["box"] for t in tables):
                items.append((box.y0, box.x0, {"type": "text", "text": text}))
    for image in page.get_image_info():
        box = pymupdf.Rect(image["bbox"]) & page.rect
        if box.width > 100 and box.height > 60:                  # 로고 같은 작은 그림은 뺀다
            items.append((box.y0, box.x0, {"type": "image", "picture": (page.number, tuple(box))}))
    items.sort(key=lambda item: (round(item[0]), item[1]))
    return [dict(item[2], pages=[page.number + 1]) for item in items]


def drop_margins(blocks):
    """쪽번호와, 여러 쪽의 맨 위나 맨 아래에 되풀이되는 줄(머리말, 꼬리말)을 뺀다."""
    norm = lambda b: re.sub(r"\d+", "#", squash(b["text"])) if b["type"] == "text" else None
    drop = {i for i, b in enumerate(blocks) if b["type"] == "text" and PAGE_NO.fullmatch(b["text"])}
    total = len({b["pages"][0] for b in blocks})
    for _ in range(20):                                           # 머리말이 여러 줄이면 바깥쪽부터 한 줄씩 벗겨 낸다. 표지(1쪽)는 둔다
        pages = {}
        for i, b in enumerate(blocks):
            if i not in drop:
                pages.setdefault(b["pages"][0], []).append(i)
        before = len(drop)
        for side in (0, -1):
            edges = Counter(norm(blocks[ix[side]]) for ix in pages.values())
            drop |= {ix[side] for page, ix in pages.items() if page > 1 and (k := norm(blocks[ix[side]])) and edges[k] >= max(5, total * 0.3)}
        if len(drop) == before:
            break
    return [b for i, b in enumerate(blocks) if i not in drop], [blocks[i] for i in sorted(drop)]


class PdfReader:
    def __init__(self, path):
        pymupdf.TOOLS.mupdf_display_errors(False)
        pymupdf.no_recommend_layout()                             # 다른 패키지를 권하는 안내 문구를 끈다
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError("암호가 걸린 문서입니다")
            if not len(doc):
                raise ValueError("쪽이 하나도 없습니다(손상된 파일)")
            self.repaired = doc.is_repaired
            pages = list(doc)
            tables = {p.number + 1: tables_pymupdf(p) for p in pages}
            wrong = {p.number + 1: misread(p, tables[p.number + 1]) for p in pages}
            missing = {p.number + 1 for p in pages if not tables[p.number + 1] and has_grid(p) and not any(frame_body(p, t) for t in p.find_tables().tables)}
            cropped = {p.number + 1 for p in pages if p.mediabox != p.cropbox}   # 이런 쪽은 Camelot의 좌표가 어긋난다
            suspects = sorted(({n for n in wrong if wrong[n]} | missing) - cropped)
            self.camelot_pages = []
            if suspects:                                          # 칸을 잘못 읽었거나 표를 놓친 쪽만 Camelot으로 다시 읽는다
                for n, found in tables_camelot(path, doc, suspects).items():
                    found = [t for t in found if len(t["rows"]) > 1 and len(t["rows"][0]) > 1 and any(map(any, t["rows"]))]
                    if found and (n in missing or misread(doc[n - 1], found) < wrong[n]):
                        grids = [(t, next((o["grid"] for o in tables[n] if o["box"].intersects(t["box"])), None)) for t in found]
                        tables[n] = [add_header(t, tables[n]) | {"grid": grid} for t, grid in grids]
                        self.camelot_pages.append(n)
            blocks = [b for p in pages for b in page_blocks(p, tables[p.number + 1])]
            self.unsure_pages = [n for n in tables if misread(doc[n - 1], tables[n])]   # 표에 어긋난 글자가 남은 쪽
            self.raw = clean("".join(p.get_text() for p in pages))
            self.page_count = len(pages)
            self.empty_pages = [p.number + 1 for p in pages if len(squash(p.get_text())) < 10 and p.get_images()]   # 글자 없이 그림만 있는 쪽
        blocks, self.margins = drop_margins(blocks)
        forms = find_forms(blocks)
        joined, repeated = join_tables(split_forms(box_to_text(blocks, forms), forms), forms)
        self.margins += [{"type": "table", "pages": [], "rows": [row]} for row in repeated]
        self.joined = sum(len(b["pages"]) > 1 for b in joined if b["type"] == "table")
        self.blocks = []
        for b in joined:
            if b["type"] == "table":
                schedule = read_schedule(b["grid"]) if b["grid"] and not b["form"] else None
                b = {"type": "table", "pages": sorted({b["pages"][0], b["pages"][-1]}), "rows": b["rows"]}
                b |= {} if schedule is None else {"schedule": schedule}
            self.blocks.append(b)
        self.path = path

    def picture(self, number):
        """쪽에서 그림이 있는 자리를 그대로 그려 낸다. 반환: (그림 파일, None)"""
        page, box = number
        with pymupdf.open(self.path) as doc:
            return doc[page].get_pixmap(clip=pymupdf.Rect(box), dpi=200).tobytes("png"), None
