"""PDF 의 표를 원본 셀 좌표 기준 HTML(rowspan/colspan)로 저장한다. 셀 내용을 복제하지 않는다.

사용: python -I -X utf8 src/parsers/build_tables_html.py <데이터 폴더>
출력: data/parsed/tables.jsonl  (표 1개 = 1줄: table_id, doc, page, bbox, n_rows, n_cols, html, text)
"""
import json
import sys
import unicodedata
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_paths as P  # noqa: E402
from table_grid import page_tables, table_bbox  # noqa: E402
from table_render import table_html  # noqa: E402


def main(root: Path, start: int = 1, end: int = 10**6) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    pdfs = sorted(((unicodedata.normalize("NFC", p.stem), p) for p in (root / P.PDF).glob("*.pdf")))
    out = root / P.TABLES
    n = 0
    # 이어쓰기: 시작 문서 번호 이상의 기존 줄은 지우고 그 뒤에 덧붙인다 (메모리 때문에 문서 묶음별로 나눠 실행)
    keep = []
    if out.exists():
        keep = [l for l in out.open(encoding="utf-8") if int(json.loads(l)["table_id"][:3]) < start]
    with out.open("w", encoding="utf-8") as f:
        f.writelines(keep)
        for no, (doc, path) in enumerate(pdfs, 1):
            if no < start or no > end:
                continue
            d = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
            for pi, page in enumerate(d):
                k = 0
                for tb, g in page_tables(page):
                    k += 1
                    n += 1
                    h, nr, nc, flat = table_html(g)
                    f.write(json.dumps({"table_id": f"{no:03d}_p{pi + 1:03d}_t{k:02d}", "doc": doc, "page": pi + 1,
                                        "bbox": [round(v, 1) for v in table_bbox(page, tb)], "n_rows": nr, "n_cols": nc,
                                        "html": h, "text": flat, "method": "pymupdf.find_tables+cell_geometry"},
                                       ensure_ascii=False) + "\n")
            d.close()
            del d
            print(no, flush=True)
    print("표", n, "개 ->", out)


if __name__ == "__main__":
    a = sys.argv
    main(Path(a[1]), int(a[2]) if len(a) > 2 else 1, int(a[3]) if len(a) > 3 else 10**6)
