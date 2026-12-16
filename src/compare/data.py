"""원본 100건 살펴보기(EDA)와 우리 PDF 파서 결과 읽기."""
import hashlib
import json

import pandas as pd
import pymupdf

from .measure import norm
from .paths import PDF_DOCS, PDF_PAGES, PDF_TABLES, ROOT, nfc


def source_files():
    return {nfc(p.stem): p for p in sorted((ROOT / "원본").iterdir())}


def pdf_files():
    return {nfc(p.stem): p for p in sorted((ROOT / "PDF").glob("*.pdf"))}


def scan_pdfs(pdfs):
    """PDF를 직접 열어 쪽마다 글자 수·그림 수·그림 면적을 잼 (파서와 별개의 확인)."""
    pymupdf.TOOLS.mupdf_display_errors(False)
    pages, hashes = [], {}
    for name, path in pdfs.items():
        with pymupdf.open(stream=path.read_bytes(), filetype="pdf") as doc:
            texts = []
            for no, page in enumerate(doc, 1):
                text = page.get_text()
                areas = [abs(pymupdf.Rect(i["bbox"]) & page.rect) for i in page.get_image_info()]
                pages.append({"doc": name, "page": no, "글자": len(text.strip()), "그림": len(areas),
                              "그림면적비": sum(areas) / abs(page.rect)})
                texts.append(text)
        hashes[name] = hashlib.sha256(norm("".join(texts)).encode()).hexdigest()
        pymupdf.TOOLS.store_shrink(100)
    return pd.DataFrame(pages), hashes


def load_doc_table():
    """노트북 02의 문서별 집계 (doc_id, 쪽, 표, OCR 쪽, 처리 시간, 실패)."""
    df = pd.read_csv(PDF_DOCS, encoding="utf-8-sig", dtype={"doc_id": str, "실패": str})
    df["doc"] = df["파일명"].map(lambda s: nfc(s.rsplit(".", 1)[0]))
    return df.set_index("doc")


def _records(path):
    with open(path, encoding="utf-8") as f:
        yield from map(json.loads, f)


def load_pdf_result():
    """{문서: {'pages': [쪽 글], 'tables': [(쪽, html)]}}"""
    out = {}
    for r in sorted(_records(PDF_PAGES), key=lambda r: (nfc(r["doc"]), r["page"])):
        out.setdefault(nfc(r["doc"]), {"pages": [], "tables": []})["pages"].append(r["text"])
    for t in _records(PDF_TABLES):
        out[nfc(t["doc"])]["tables"].append((t["page"], t["html"]))
    return out
