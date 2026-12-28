"""한컴 PDF 의 쪽에서 그림이 있는 자리를 찾고, 같은 그림을 HWP 원본에서 꺼낸다.

PDF 안의 그림은 JPEG 로 다시 압축되어 글자가 뭉개진다. 그래서 쪽과 자리만 PDF 에서 가져오고 글자는 HWP 의 그림에서 읽는다.
HWP 에서 찾지 못한 그림과 HWP 가 없는 문서의 그림은 PDF 에서 자른다.
발주처가 도형으로 일부를 가린 그림도 PDF 에서 자른다. 가린 것은 가려진 채로 읽어야 한다.
"""
import io
import struct
import zlib
from collections import Counter

import numpy as np
import olefile
import pymupdf
from PIL import Image

from ..v1.hwp_reference import records
from .pictures import largest_table

SAME = 0.93                                                       # 두 그림의 밝기가 이만큼 함께 움직이면 같은 그림으로 본다(상관계수)
SMALLEST = 0.03                                                   # 쪽 넓이의 이만큼이 안 되는 그림은 로고나 도장으로 보고 뺀다
HWP_UNIT = 75                                                     # HWP 의 길이 단위. 그림의 한 화소가 75다
pymupdf.TOOLS.mupdf_display_errors(False)                         # 한컴이 만든 PDF 의 사소한 형식 오류는 알리지 않는다


def on_white(image):
    """투명한 바탕을 흰색으로 바꾼 그림"""
    image = image.convert("RGBA")
    paper = Image.new("RGBA", image.size, "white")
    paper.alpha_composite(image)
    return paper.convert("RGB")


def shape_of(image):
    """그림의 크기와 밝기가 달라도 견줄 수 있게 작게 줄여 맞춘 값"""
    a = np.asarray(image.convert("L").resize((96, 96), Image.BILINEAR), dtype=np.float32).ravel()
    a = a - a.mean()
    return a / (np.linalg.norm(a) + 1e-9)


def cropped(image, box):
    """HWP 에서 가장자리를 잘라 쓴 그림이 PDF 에 나올 수 있는 두 모양: 자른 그대로, 그리고 너비는 두고 좌우를 하얗게 가린 것"""
    left, top, right, bottom = max(0, box[0]), max(0, box[1]), min(image.width, box[2]), min(image.height, box[3])
    if right - left < 8 or bottom - top < 8 or (left, top, right, bottom) == (0, 0, *image.size):
        return []
    part = image.crop((left, top, right, bottom))
    hidden = Image.new("RGB", (image.width, bottom - top), "white")
    hidden.paste(part, (left, 0))
    return [part, hidden]


def pictures_in_hwp(path):
    """HWP 에 든 그림. 잘라 쓴 것은 자른 모양도 함께 돌려준다. 열 수 없는 형식(WMF 등)은 뺀다."""
    with olefile.OleFileIO(str(path)) as f:
        packed = f.openstream("FileHeader").read()[36] & 1
        body = lambda name: list(records(zlib.decompress(f.openstream(name).read(), -15) if packed else f.openstream(name).read()))
        stored = {}
        for name in f.listdir():
            if name[0] == "BinData":
                data = f.openstream(name).read()
                for read in (lambda: zlib.decompress(data, -15), lambda: data):   # 그림마다 압축 여부가 다르다
                    try:
                        stored[int(name[1][3:7], 16)] = on_white(Image.open(io.BytesIO(read())))
                        break
                    except Exception:
                        continue
        # 본문은 그림을 DocInfo 에 적힌 순서로 가리킨다. 종류 1, 2 만 파일 안에 저장된 그림이다
        order = [struct.unpack_from("<H", b, 2)[0] if b[0] & 15 in (1, 2) else None for tag, _, b in body("DocInfo") if tag == 18]
        out = [stored[n] for n in sorted(stored)]
        for name in sorted(e for e in f.listdir() if e[0] == "BodyText"):
            for tag, _, b in body(name):
                if tag != 85 or len(b) < 73:                      # 그림 개체
                    continue
                index = struct.unpack_from("<H", b, 71)[0]
                image = stored.get(order[index - 1]) if 0 < index <= len(order) else None
                if image:
                    out += cropped(image, [round(v / HWP_UNIT) for v in struct.unpack_from("<iiii", b, 44)])
    return out


def areas_of(page):
    """쪽에서 그림이 있는 자리. 한컴은 큰 그림을 띠로 잘라 저장하므로 맞닿은 것은 합친다. 위에서부터 차례로"""
    joined = []
    for info in page.get_image_info():
        area = pymupdf.Rect(info["bbox"]) & page.rect
        if area.is_empty:
            continue
        for other in [a for a in joined if (a + (-1, -1, 1, 1)).intersects(area)]:
            area |= other
            joined.remove(other)
        joined.append(area)
    big = [a for a in joined if a.get_area() >= SMALLEST * page.rect.get_area() and min(a.width, a.height) >= 30]
    return sorted(big, key=lambda a: (round(a.y0), a.x0))


def covered(page, area):
    """그림 위에 도형이나 다른 그림이 얹혀 있는지. 그리는 순서를 따라가며 앞서 그린 그림을 절반 넘게 덮는 것을 찾는다.
    그림 전체를 덮는 도형은 보이지 않는 바탕이라 뺀다. 보이는 것이면 PDF 와 HWP 의 그림이 닮지 않아 여기까지 오지 않는다."""
    under = []
    for kind, box in page.get_bboxlog():
        box = pymupdf.Rect(box) & area
        if kind not in ("fill-path", "fill-shade", "fill-image") or box.width < 8 or box.height < 5:
            continue
        if box.get_area() < 0.95 * area.get_area() and any((box & u).get_area() > 0.5 * box.get_area() for u in under):
            return True
        if kind == "fill-image":
            under.append(box)
    return False


def wanted(tables, kind):
    """쪽의 그림 가운데 읽을 것의 번호. tables: 그림마다 (맞닿은 칸의 수, 넓이), kind: '첨부물', '그림뿐인 쪽', '본문'"""
    if kind == "첨부물":
        return list(range(len(tables)))
    if kind == "그림뿐인 쪽":                                      # 표가 하나라도 있으면 그 쪽의 그림을 모두 읽는다. 표 하나가 두 그림으로 나뉘기도 한다
        return list(range(len(tables))) if any(n >= 4 for n, _ in tables) else []
    return [i for i, (n, area) in enumerate(tables) if n >= 8 and area >= 0.2]   # 구성도와 화면 그림은 칸이 떨어져 있거나 일부만 표다


def find_pictures(pdf, hwp, kinds):
    """읽을 그림을 찾는다. hwp 가 없으면 None. kinds: {쪽: 종류}
    반환: {쪽: [{table: 표인지, source: 'HWP' 또는 'PDF', image: 그림}]}. 그림이 없는 쪽은 넣지 않고, 읽을 것이 없는 쪽은 빈 목록이다."""
    stored = pictures_in_hwp(hwp) if hwp else []
    shapes = np.array([shape_of(p) for p in stored])
    out = {}
    with pymupdf.open(pdf) as document:
        for number, kind in sorted(kinds.items()):
            page = document[number - 1]
            crop = lambda area, dpi: (lambda p: Image.frombytes("RGB", (p.width, p.height), p.samples))(page.get_pixmap(dpi=dpi, clip=area))
            areas = areas_of(page)
            if not areas:
                continue
            seen = [crop(a, 150) for a in areas]
            tables = [largest_table(image) for image in seen]
            out[number] = []
            for i in wanted(tables, kind):
                like = shapes @ shape_of(seen[i]) if stored else np.zeros(1)
                same = float(like.max()) >= SAME and not covered(page, areas[i])
                out[number].append({"table": tables[i][0] >= 4, "source": "HWP" if same else "PDF",
                                    "image": stored[int(like.argmax())] if same else crop(areas[i], 200)})
    return {page: [p for p in pictures if not repeated(p, out)] for page, pictures in out.items()}


def repeated(picture, found):
    """세 쪽 이상에 똑같이 나오는, 표가 아닌 그림. 쪽마다 찍힌 머리 띠나 로고다"""
    same = Counter(page for page, pictures in found.items() for p in pictures if p["image"] == picture["image"])
    return not picture["table"] and len(same) >= 3
