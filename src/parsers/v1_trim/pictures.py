"""그림에 적힌 글 읽기. 아직 build.py 에 연결하지 않았다: 검색 점수를 잰 뒤에 넣는다.

맥에 내장된 OCR(Apple Vision)을 쓰며, 문서를 밖으로 보내지 않는다.

- 첨부물(서식, 붙임, 양식, 별첨, 별표) 안의 그림은 모두 읽고, 본문의 그림은 표일 때만 읽는다.
- 표는 한 행을 한 줄로 쓰고 칸을 ' | ' 로 나눈다. '?' 는 무언가 적혀 있는데 읽지 못한 칸이다.
- 맥이 아니면 읽지 않는다. 그 쪽은 점검 결과의 '확인할 점' 에 적힌다.
- 틀린 글자가 있을 수 있다. 손글씨와 체크 표시는 원본을 확인한다.
"""
import io

import cv2
import numpy as np

from .text import PICTURE, PICTURE_MARK, squash

try:
    from ocrmac import ocrmac                                     # 맥에 내장된 OCR(Apple Vision). 문서를 밖으로 보내지 않는다
except ImportError:
    ocrmac = None


def table_cells(image):
    """그림에서 선으로 둘러싸인 칸을 찾는다. 반환: 이어진 선 덩어리마다 [(왼쪽, 위, 오른쪽, 아래)] (0~1)"""
    gray = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)
    scale = 1600 / max(gray.shape)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    height, width = gray.shape
    groups = []
    for page in (255 - gray, gray):                               # 어두운 선, 그리고 색칠한 칸 사이의 밝은 선
        ink = cv2.adaptiveThreshold(page, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -1)
        across = cv2.morphologyEx(cv2.dilate(ink, np.ones((3, 1))), cv2.MORPH_OPEN, np.ones((1, 60)))
        down = cv2.morphologyEx(cv2.dilate(ink, np.ones((1, 3))), cv2.MORPH_OPEN, np.ones((40, 1)))
        count, label, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(across | down, np.ones((5, 5))), connectivity=8)
        for n in range(1, count):
            x, y, w, h, _ = stats[n]
            if w < width * 0.4 or h < max(height * 0.12, 80):
                continue
            holes = np.where(label[y : y + h, x : x + w] == n, 0, 255).astype(np.uint8)
            holes[:10], holes[-10:], holes[:, :10], holes[:, -10:] = 0, 0, 0, 0   # 바깥 테두리가 없는 표도 가장자리에서 칸을 닫는다
            cells = [((x + a) / width, (y + b) / height, (x + a + cw) / width, (y + b + ch) / height)
                     for a, b, cw, ch, area in cv2.connectedComponentsWithStats(holes, connectivity=4)[2][1:]
                     if cw >= 36 and ch >= 20 and area >= 0.85 * cw * ch]   # 네모난 칸만. 글자 속 빈 곳은 작아서 빠진다
            if len(cells) >= 4:
                groups.append(cells)
    return groups


def touching(cells, size):
    """옆 칸, 위아래 칸과 선 하나를 사이에 두고 맞닿은 칸의 번호. 구성도의 네모들은 서로 떨어져 있어 걸러진다"""
    near = [16 / 1600 * max(size) / side for side in size]
    def beside(a, b, k):                                          # k=0이면 좌우, 1이면 위아래로 맞닿았는지
        other = 1 - k
        shared = min(a[other + 2], b[other + 2]) - max(a[other], b[other])
        return min(abs(a[k] - b[k + 2]), abs(a[k + 2] - b[k])) <= near[k] and shared > 0.5 * min(a[other + 2] - a[other], b[other + 2] - b[other])
    return [i for i, a in enumerate(cells) if all(any(beside(a, b, k) for j, b in enumerate(cells) if j != i) for k in (0, 1))]


def find_table(groups, words, size):
    """글이 든 칸 8개 이상이 맞닿아 있고 글의 40% 이상이 그 안에 있으면 표로 본다. 칸이 4~7개면 글의 80% 이상이어야 한다.
    반환: 칸 목록, 표가 아니면 []"""
    inside = lambda w, c: c[0] <= w["x"] + w["w"] / 2 <= c[2] and c[1] <= w["y"] <= c[3]
    amount = lambda ws: sum(len(squash(w["text"])) for w in ws)
    best, most = [], 3
    for cells in groups:
        used = [cells[i] for i in touching(cells, size)]
        used = [c for c in used if any(inside(w, c) for w in words)]
        if len(used) > most and amount([w for w in words if any(inside(w, c) for c in used)]) >= (0.4 if len(used) >= 8 else 0.8) * amount(words):
            best, most = cells, len(used)
    return best


def in_lines(words, size):
    """가운데 높이가 비슷한 글을 한 줄로 묶는다. 떨어진 글은 ' | '로 나눈다. 반환: [(높이, 글)]"""
    lines = []
    for w in sorted(words, key=lambda w: w["y"]):
        line = lines[-1] if lines else None
        if line and w["y"] - sum(v["y"] for v in line) / len(line) < 0.5 * min(w["h"], line[-1]["h"]):
            line.append(w)
        else:
            lines.append([w])
    out = []
    for line in lines:
        line.sort(key=lambda w: w["x"])
        text = line[0]["text"]
        for a, b in zip(line, line[1:]):
            text += (" | " if (b["x"] - a["x"] - a["w"]) * size[0] > a["h"] * size[1] else " ") + b["text"]
        out.append((line[0]["y"], text))
    return out


def in_rows(words, cells, size):
    """표의 글을 칸마다 모아 한 행을 한 줄로 쓴다. 열이 밀리지 않게 빈칸도 남긴다. 여러 행에 걸친 칸은 첫 행에 쓴다."""
    held, outside = {c: [] for c in cells}, []
    for w in words:
        c = next((c for c in cells if c[0] <= w["x"] + w["w"] / 2 <= c[2] and c[1] <= w["y"] <= c[3]), None)
        (held[c] if c else outside).append(w)
    rows = []
    for c in sorted(cells, key=lambda c: c[1]):
        if rows and c[1] - rows[-1][0][1] <= 0.4 * min(d[3] - d[1] for d in rows[-1] + [c]):
            rows[-1].append(c)
        else:
            rows.append([c])
    text = lambda ws: " ".join(t for _, t in in_lines(ws, size)).replace(" | ", " ")
    rows = [[(c[0], c[1], c[3], text(held[c])) for c in row] for row in rows if any(held[c] for c in row)]
    left, right = min(c[0] for c in cells), max(c[2] for c in cells)
    for w in list(outside):                                       # 칸을 못 찾은 글이라도 표 안에 있으면 높이가 맞는 행에 넣는다
        near = [row for row in rows if left <= w["x"] + w["w"] / 2 <= right and min(r[1] for r in row) <= w["y"] <= min(r[2] for r in row)]
        if near:
            near[-1].append((w["x"], *near[-1][0][1:3], w["text"]))
            outside.remove(w)
    return sorted([(row[0][1], " | ".join(r[3] for r in sorted(row))) for row in rows] + in_lines(outside, size))


def read_words(image):
    """그림의 글자와 자리. x는 왼쪽 끝, y는 가운데 높이 (0~1)"""
    from PIL import Image
    if max(image.size) < 1600:                                    # 작은 그림은 키워야 잘 읽힌다
        image = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)
    found = ocrmac.OCR(image, language_preference=["ko-KR", "en-US"]).recognize()
    return [{"text": t.strip(), "x": x, "w": w, "y": 1 - y - h / 2, "h": h} for t, _, (x, y, w, h) in found if t.strip()]   # Vision은 아래쪽이 0이다


def split_words(words, cells, image):
    """여러 칸의 글이 한 덩어리로 읽힌 칸과, 무언가 적혀 있는데 못 읽은 칸은 따로 확대해 다시 읽는다. 그래도 못 읽으면 "?"로 적는다."""
    from PIL import ImageOps

    def covers(w, c):                                             # 글이 칸의 30% 넘게 걸치는지
        wide = min(w["x"] + w["w"], c[2]) - max(w["x"], c[0]) > 0.3 * (c[2] - c[0])
        tall = min(w["y"] + w["h"] / 2, c[3]) - max(w["y"] - w["h"] / 2, c[1]) > 0.3 * min(c[3] - c[1], w["h"])
        return wide and tall

    def crop(c):
        dx, dy = 0.04 * (c[2] - c[0]), 0.06 * (c[3] - c[1])       # 칸의 선은 빼고 자른다
        return image.crop((int((c[0] + dx) * image.width), int((c[1] + dy) * image.height),
                           int((c[2] - dx) * image.width) + 1, int((c[3] - dy) * image.height) + 1))

    middle = {id(w): next((c for c in cells if c[0] <= w["x"] + w["w"] / 2 <= c[2] and c[1] <= w["y"] <= c[3]), None) for w in words}
    spread = [[c for c in cells if covers(w, c)] for w in words]
    again = {c for held in spread if len(held) > 1 for c in held}
    out = [w for w, held in zip(words, spread) if len(held) <= 1 and middle[id(w)] not in again]
    empty = {c for c in cells if c not in again and c not in middle.values()}
    for c in again | {c for c in empty if has_ink(crop(c))}:
        whole = image.crop((int(c[0] * image.width), int(c[1] * image.height), int(c[2] * image.width) + 1, int(c[3] * image.height) + 1))
        part = crop(c)
        found = read_words(whole)
        if not found and has_ink(part):                           # 글자가 가장자리에 붙어 있으면 못 읽으므로 여백을 두르고 키운다
            wide = ImageOps.expand(part, max(part.height, 20), part.getpixel((0, 0)))
            found = read_words(wide.resize((wide.width * 3, wide.height * 3))) or [{"text": "?", "x": 0.5, "w": 0, "y": 0.5, "h": 0.5}]
        for w in found:
            out.append({"text": w["text"], "x": c[0] + w["x"] * (c[2] - c[0]), "w": w["w"] * (c[2] - c[0]),
                        "y": c[1] + w["y"] * (c[3] - c[1]), "h": w["h"] * (c[3] - c[1])})
    return out


def has_ink(part):
    """칸에 바탕과 뚜렷이 다른 색이 글자만큼 있는지"""
    gray = np.array(part.convert("L")).astype(int)
    marks = np.abs(gray - np.median(gray)) > 60
    return marks.sum() >= max(6, 0.004 * marks.size)


def ocr(data, crop=None, only_table=False):
    """그림의 글자를 읽는다. 칸이나 떨어진 글은 ' | '로 나눈다. only_table이면 표인 그림만 읽는다.
    읽을 글자가 없거나 표가 아니면 "", 열 수 없는 그림이면 None"""
    from PIL import Image
    try:
        image = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception:
        return None
    paper = Image.new("RGBA", image.size, "white")                # 투명한 배경은 흰색으로 본다
    paper.alpha_composite(image)
    image = paper.convert("RGB").crop(crop) if crop else paper.convert("RGB")
    if min(image.size) < (60 if only_table else 12):
        return ""
    groups = table_cells(image)
    if only_table and not any(len(touching(cells, image.size)) >= 4 for cells in groups):
        return ""                                                 # 칸이 없으면 글자를 읽어 볼 것도 없다
    words = read_words(image)
    cells = find_table(groups, words, image.size)
    if only_table and not cells:
        return ""
    if cells:
        words = split_words(words, cells, image)
    text = "\n".join(t for _, t in (in_rows(words, cells, image.size) if cells else in_lines(words, image.size)))
    return text if sum(c.isalnum() for c in text) >= 10 else ""     # 로고나 도장의 글자는 뺀다


def read_pictures(blocks, reader, use_ocr=True):
    """첨부물(서식, 붙임, 양식, 별첨, 별표) 안의 그림은 모두, 본문의 그림은 표일 때만 OCR로 읽는다.
    반환: (블록, 읽은 그림 수, 못 읽은 그림의 쪽)"""
    cache, unread, count = reader.__dict__.setdefault("ocr_cache", {}), set(), 0   # 한 번 읽은 그림은 다시 읽지 않는다

    def text_at(number, page, attached):
        nonlocal count
        if not use_ocr:
            return ""
        if number not in cache:
            data, crop = reader.picture(number) if ocrmac else (None, None)
            cache[number] = ocr(data, crop, only_table=not attached) if data else None
            count += bool(cache[number])
        if cache[number] is None and (attached or ocrmac):
            unread.add(page)
        return cache[number] or ""

    def in_cell(cell, attached, page):
        def swap(m):
            text = text_at(ord(m[1]) - PICTURE, page, attached)
            return "[그림: " + text.replace("\n", " / ") + "]" if text else "[그림]"
        return PICTURE_MARK.sub(swap, cell)

    out = []
    for b in blocks:
        b = dict(b)
        attached, number = b.pop("attached", False), b.pop("picture", None)
        if b["type"] == "image" and number is not None:
            if text := text_at(number, b["pages"][0], attached):
                b["ocr"] = text
        elif b["type"] == "table":
            b["rows"] = [[in_cell(cell, attached, b["pages"][0]) for cell in row] for row in b["rows"]]
        elif b["type"] == "form":
            if texts := [t for n in b.pop("pictures") if (t := text_at(n, b["pages"][0], True))]:
                b["ocr"] = texts
        out.append(b)
    return out, count, sorted(unread)
