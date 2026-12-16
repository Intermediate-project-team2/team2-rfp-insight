"""쪽마다 글자·그림·빈칸의 특징을 센다. 원본 100개를 처음 볼 때 어떤 쪽에 보정이 필요한지 찾는 데 쓴다.

사용: python -I -X utf8 src/review/page_profile.py <프로젝트 루트> [결과 csv]
쪽마다 나오는 값
  글자       PyMuPDF 기본값으로 꺼낸 글의 길이 (앞뒤 빈칸 제외. OCR 대상을 고르는 기준과 같다)
  그림, 그림넓이  쪽에 놓인 그림 수와, 그림이 쪽에서 차지하는 넓이의 비율
  새그림파일   그 문서에서 처음 나온 그림 파일 수 (HWP 에 든 그림 파일 수와 견줄 때 쓴다)
  도형       선·칠 등 그려 넣은 도형 수
  기호코드    기호·수식 글꼴이라 그대로 꺼내면 다른 글자로 나오는 글자 수
  벌어진곳    빈칸 글자 없이 자리만 띄운 곳의 수 (glyphs.add_spaces 와 같은 기준)
  가로쪽     가로로 누운 쪽인지
"""
import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_text import nfc  # noqa: E402
from glyphs import COMMON, EQUATION_FONT, SYMBOL_FONT, add_spaces, fix_char  # noqa: E402

pymupdf.TOOLS.mupdf_display_errors(False)
FIELDS = ["문서", "쪽", "글자", "그림", "그림넓이", "새그림파일", "도형", "기호코드", "벌어진곳", "가로쪽"]


def coded(c, font):
    """그대로 꺼내면 다른 글자로 나오는 글자인가"""
    return ("\ue000" <= c <= "\uf8ff" or c >= "\U000f0000"
            or bool(EQUATION_FONT.search(font) or SYMBOL_FONT.search(font) or c in COMMON) and fix_char(c, font) != c and not c.isspace())


def profile_doc(path):
    rows, known = [], set()
    with pymupdf.open(stream=Path(path).read_bytes(), filetype="pdf") as doc:
        for no, page in enumerate(doc, 1):
            code = wide = 0
            for block in page.get_text("rawdict")["blocks"]:
                for ln in block.get("lines", []):
                    chars = []
                    for s in ln["spans"]:
                        eq = bool(EQUATION_FONT.search(s["font"]))
                        for ch in s["chars"]:
                            code += coded(ch["c"], s["font"])
                            x0, y0, x1, y1 = ch["bbox"]
                            chars.append({"c": ch["c"], "x0": x0, "y0": y0, "x1": x1, "y1": y1, "eqfont": eq, "size": s["size"]})
                    if abs(ln["dir"][1]) < 0.1 and any(c["c"].strip() for c in chars):
                        wide += len(add_spaces(chars))
            files = {i[0] for i in page.get_images(full=True)} - known
            known |= files
            boxes = [pymupdf.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
            share = min(1.0, sum(abs(b) for b in boxes) / abs(page.rect))
            rows.append([nfc(Path(path).stem), no, len(page.get_text().strip()), len(boxes), round(share, 3), len(files),
                         len(page.get_drawings()), code, wide, int(page.rect.width > page.rect.height)])
    return rows


def profile(root, workers=6):
    """모든 쪽의 [문서, 쪽, 글자, …]"""
    with ProcessPoolExecutor(workers) as ex:
        return [r for rows in ex.map(profile_doc, sorted((Path(root) / "PDF").glob("*.pdf"))) for r in rows]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    out = profile(sys.argv[1])
    print(f"{len(out):,}쪽, 글자 {sum(r[2] for r in out):,}, 글자 30자 미만 {sum(r[2] < 30 for r in out)}쪽, "
          f"그림 파일 {sum(r[5] for r in out):,}, 기호코드 {sum(r[7] for r in out):,}, 벌어진 곳 {sum(r[8] for r in out):,}")
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(FIELDS)
            w.writerows(out)
