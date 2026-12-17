"""눈 확인용: 문서의 대표 쪽들을 PDF에서 PNG 한 장(격자)으로 만든다. 사용: render_pages.py <doc_id> <출력폴더> [쪽 번호...]"""
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))


def montage(pdf_path: Path, pages: list[int], out: Path, dpi: int = 80, cols: int = 2) -> Path:
    doc = pymupdf.open(pdf_path)
    ims = []
    for p in pages:
        pix = doc[p - 1].get_pixmap(dpi=dpi)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        ImageDraw.Draw(im).text((6, 4), f"p.{p}", fill=(255, 0, 0))
        ims.append(im)
    w, h = max(i.width for i in ims), max(i.height for i in ims)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (w * cols, h * rows), "white")
    for k, im in enumerate(ims):
        sheet.paste(im, ((k % cols) * w, (k // cols) * h))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
