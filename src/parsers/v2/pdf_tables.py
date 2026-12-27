"""PDF 한 쪽의 표 찾기.

PyMuPDF 로 찾고, 칸이 어긋났거나 표를 놓친 것으로 보이는 쪽은 Camelot 으로 다시 찾는다. 어느 쪽을 쓸지는 PdfReader(pdf.py)가 정한다.
"""
import re
from collections import Counter

import camelot
import numpy as np
import pymupdf

from .schedule import grid_of, period_rows
from .text import SYMBOLS, squash


def clean(text):
    """깨진 글머리표를 바꾸고 불필요한 공백을 정리한다."""
    text = re.sub(r"^\s*\xad\s*", "- ", text or "", flags=re.M)  # 줄 맨 앞의 소프트 하이픈 = 글머리표
    text = text.replace("\xa0", " ").translate(SYMBOLS)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def frame_body(page, table):
    """표가 아니라 쪽 테두리이면 그 안쪽 영역을 돌려준다: 칸 하나로 된 행이 쪽 높이의 절반을 넘는 경우"""
    for row in table.rows:
        cells = [cell for cell in row.cells if cell]
        if len(cells) == 1 and cells[0][2] - cells[0][0] > (table.bbox[2] - table.bbox[0]) * 0.9 \
                and cells[0][3] - cells[0][1] > page.rect.height * 0.5:
            return pymupdf.Rect(cells[0]) + (3, 3, -3, -3)


def pdf_grid(page, table):
    """표의 칸을 병합까지 살려 행×열로 펼친다. 머리글에 기간이 있으면 쪽을 그림으로 그려 칸의 배경색도 읽는다."""
    found = {tuple(box): text or "" for row, texts in zip(table.rows, table.extract()) for box, text in zip(row.cells, texts) if box}
    if not found:
        return None

    def edges(values):
        out = []
        for v in sorted(values):
            if not out or v - out[-1] > 6:                        # 옆 칸과 선이 조금 어긋난 것은 같은 선으로 본다
                out.append(v)
        return out

    xs, ys = edges(v for b in found for v in b[::2]), edges(v for b in found for v in b[1::2])
    near = lambda line, v: min(range(len(line)), key=lambda i: abs(line[i] - v))
    cells = []
    for box, text in found.items():
        c, r, right, bottom = near(xs, box[0]), near(ys, box[1]), near(xs, box[2]), near(ys, box[3])
        cells.append([r, c, max(bottom - r, 1), max(right - c, 1), clean(text), None])
    grid = grid_of(cells, len(ys), len(xs))
    if period_rows(grid):
        pixels = page.get_pixmap(dpi=72, alpha=False)
        image = np.frombuffer(pixels.samples, np.uint8).reshape(pixels.height, pixels.width, 3)
        for cell, (x0, y0, x1, y1) in zip(cells, found):
            part = image[int(y0) + 2 : int(y1) - 1, int(x0) + 2 : int(x1) - 1].reshape(-1, 3)
            color = Counter(map(tuple, part.tolist())).most_common(1)[0][0] if len(part) else (255,) * 3
            cell[5] = None if min(color) >= 250 else "#%02X%02X%02X" % color
        grid = grid_of(cells, len(ys), len(xs))
    return [row[:-1] for row in grid[:-1]]                        # 마지막 선 뒤에는 칸이 없다


def tables_pymupdf(page, clip=None):
    """PyMuPDF로 찾은 표 목록. row_boxes는 머리글을 보충할 때, grid는 일정표를 읽을 때 쓴다."""
    tables, body = [], None
    for table in page.find_tables(clip=clip).tables:
        if clip is None and (frame := frame_body(page, table)):   # 틀은 표가 아니므로 버린다
            body = frame
            continue
        rows = [[clean(cell) for cell in row] for row in table.extract()]
        if any(any(row) for row in rows):
            tables.append({"box": pymupdf.Rect(table.bbox), "rows": rows, "row_boxes": [pymupdf.Rect(r.bbox) for r in table.rows],
                           "grid": pdf_grid(page, table)})
    return tables or (tables_pymupdf(page, body) if body else [])


def tables_camelot(path, doc, pages):
    """Camelot으로 찾은 표 목록을 쪽별로 돌려준다."""
    result = {n: [] for n in pages}
    for table in camelot.read_pdf(str(path), pages=",".join(map(str, pages)), flavor="lattice"):
        n = int(table.page)
        if not table.rows or not table.cols:                      # 선만 있고 칸이 없는 것을 표로 잡는 때가 있다
            continue
        height = doc[n - 1].rect.height  # Camelot은 y좌표가 아래에서 위로 커지므로 뒤집는다
        box = pymupdf.Rect(table.cols[0][0], height - table.rows[0][0], table.cols[-1][1], height - table.rows[-1][1])
        rows = [[re.sub(r" +", " ", clean(cell)) for cell in row] for row in table.df.values.tolist()]
        result[n].append({"box": box, "rows": rows})
    return result


def add_header(table, originals):
    """Camelot이 놓친 머리글을 PyMuPDF 표에서 가져온다. 표 위쪽의 행들을 열마다 합쳐 한 행으로 만든다."""
    for original in originals:
        if len(original["rows"][0]) != len(table["rows"][0]) or not original["box"].intersects(table["box"]):
            continue
        above = [row for row, box in zip(original["rows"], original["row_boxes"]) if box.y1 <= table["box"].y0 + 3]
        header = ["\n".join(filter(None, column)) for column in zip(*above)]
        if any(header):
            return {"box": table["box"] | original["box"], "rows": [header] + table["rows"]}
    return table


def leftovers(page, table):
    """표 영역 안에 있지만 어느 칸에도 들어가지 않은 글자를 줄별로 돌려준다."""
    cells = squash("".join(cell for row in table["rows"] for cell in row))
    words = [(w[5:7], clean(w[4])) for w in page.get_text("words")
             if pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) in table["box"]]
    lacking = Counter("".join(word for _, word in words)) - Counter(cells)   # 칸에 모자란 글자
    lines = {}
    for line, word in words:
        need = Counter(word)
        if word and sum((need & lacking).values()) > len(word) / 2:
            lacking -= need
            lines.setdefault(line, []).append(word)
    return [" ".join(found) for found in lines.values()]


def misread(page, tables):
    """표를 잘못 읽은 글자 수: 그 쪽의 글보다 더 많이 들어간 글자(칸이 겹침) + 칸에서 빠진 글자"""
    count = lambda text: Counter(re.sub(r"[\s\-•\xad\uf09f]", "", text))
    in_tables = "".join(cell for table in tables for row in table["rows"] for cell in row)
    twice = sum((count(in_tables) - count(page.get_text())).values())
    return twice + sum(len(squash(line)) for table in tables for line in leftovers(page, table))


def has_grid(page):
    """표처럼 가로선 여러 개와 세로선이 함께 그려진 쪽인지"""
    rows, cols = set(), set()
    for d in page.get_drawings():
        r = d["rect"]
        if r.width > 60 and r.height < 3:
            rows |= {round(r.y0), round(r.y1)}
        if r.height > 12 and r.width < 3:
            cols |= {round(r.x0), round(r.x1)}
    return len(rows) >= 3 and len(cols) >= 1
