"""글자로 뽑히지 않는 내용(그림·색칠·도형)이 있는 쪽을 찾아 목록으로 만든다.

쪽마다 측정:
- img_pct   : 그림(이미지)이 쪽 면적에서 차지하는 비율(%)
- dark_fills: 안에 글자가 없고 어둡게 칠해진 사각형 수 (간트 차트, 색칠한 표 칸의 후보)
- shapes    : 선·곡선 등 벡터 도형 수 (구성도·조직도의 후보)
- text      : 그 쪽에서 뽑힌 글자 수
분류(kind): 이미지 / 일정표(간트)후보 / 이미지+일정표(간트)후보. 해당 없으면 목록에서 뺀다.
(색칠·도형만으로는 정보 손실 여부를 구분할 수 없어 목록에서 제외했다. 눈으로 확인한 결과 대부분 정상 양식이었다.)

사용: python -I -X utf8 src/parsers/v1/audit_graphics.py <데이터 폴더>   ->   data/parsed/graphic_pages.csv
"""
import csv
import re
import sys
import unicodedata
from pathlib import Path

import pymupdf

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402

IMG_PCT = 15      # 그림이 쪽의 15% 이상이면 '이미지쪽'
DARK_FILLS = 6    # 글자 없는 칠한 칸이 6개 이상 + 일정 단어가 있으면 '일정표(간트)후보'
SCHEDULE = re.compile(r"추진\s*일정|수행\s*일정|사업\s*일정|일정표|M\s*\+\s*\d|착수|\d\s*개월")


def lum(c) -> float:
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def main(root: Path) -> None:
    rows = []
    for pdf in sorted((root / P.PDF).glob("*.pdf")):
        name = unicodedata.normalize("NFC", pdf.stem)
        doc = pymupdf.open(stream=pdf.read_bytes(), filetype="pdf")
        for i, page in enumerate(doc, 1):
            area = page.rect.width * page.rect.height
            img = sum(pymupdf.Rect(i_["bbox"]).get_area() for i_ in page.get_image_info()) / area * 100
            dr = page.get_drawings()
            words = [pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in page.get_text("words")]
            # 안에 글자가 없는 칠한 칸 = 정보를 색으로만 나타낸 칸(간트 막대, 체크 칸 등). 머리글 배경은 글자가 있어 제외된다.
            dark = sum(1 for d in dr if d.get("fill") and lum(d["fill"]) < 0.75 and min(d["rect"].width, d["rect"].height) >= 4
                       and not any(d["rect"].contains(pt) for pt in words))
            shapes = sum(1 for d in dr if d["items"])
            kinds = []
            if img >= IMG_PCT:
                kinds.append("이미지")
            # 칠한 칸만으로는 회색 항목 칸과 구분되지 않아(눈으로 확인), 일정 관련 단어가 있는 쪽만 간트 후보로 본다
            if dark >= DARK_FILLS and SCHEDULE.search(page.get_text()):
                kinds.append("일정표(간트)후보")
            if kinds:
                rows.append([name, i, "+".join(kinds), round(img), dark, shapes, len(page.get_text().strip())])
    with open(root / P.GRAPHIC_PAGES, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["문서", "쪽", "종류", "그림 면적(%)", "어두운 칠 사각형", "도형 수", "글자 수"])
        w.writerows(rows)
    from collections import Counter
    c = Counter(r[2] for r in rows)
    print("그림·색칠·도형이 있는 쪽:", len(rows), dict(c), "| 문서", len({r[0] for r in rows}))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
