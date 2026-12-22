"""그림(이미지) 쪽의 그림 영역만 OCR 해서, 본문에 없는 글자를 '[그림 속 글자(OCR)]' 블록으로 덧붙인다.

사용: python -I src/parsers/ocr_figures.py <프로젝트 폴더> <rapidocr 설치 폴더>
- 대상: parsed/그림도형쪽_목록.csv 에서 종류에 '이미지'가 든 쪽 (그림 면적 15% 이상)
- 그림 영역(get_image_info bbox, 쪽의 5% 이상)만 150dpi 로 잘라 OCR, 신뢰도 0.6 미만·2자 미만 줄은 버린다
- 본문에 이미 있는 줄(공백·기호 제외 비교)은 덧붙이지 않는다. 원본 OCR 결과는 parsed/ocr_figures_raw.jsonl 에 보존
- 다시 실행해도 같은 결과가 되도록 기존 블록을 먼저 지운다. clean_pages → ocr_empty_pages → 이 스크립트 순서로 실행
"""
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

MARK = "[그림 속 글자(OCR)]"
MIN_CONF = 0.6


def norm(s: str) -> str:
    return re.sub(r"[^가-힣A-Za-z0-9]", "", s)


def main(project: Path, lib: str) -> None:
    sys.path.insert(0, lib)
    sys.stdout.reconfigure(encoding="utf-8")
    import pymupdf
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    eng = RapidOCR(params={"Rec.lang_type": LangRec.KOREAN, "Rec.ocr_version": OCRVersion.PPOCRV5,
                           "Rec.model_type": ModelType.MOBILE})
    files = {unicodedata.normalize("NFC", p.stem): p for p in (project / "PDF").glob("*.pdf")}
    want = {}
    for r in csv.DictReader((project / "parsed" / "그림도형쪽_목록.csv").open(encoding="utf-8-sig")):
        if "이미지" in r["종류"]:
            want[(unicodedata.normalize("NFC", r["문서"]), int(r["쪽"]))] = True
    src = project / "parsed" / "pages_clean.jsonl"
    rows = [json.loads(l) for l in src.open(encoding="utf-8")]
    docs, log = {}, [["문서", "쪽", "그림 수", "OCR 줄", "덧붙인 줄"]]
    raw = (project / "parsed" / "ocr_figures_raw.jsonl").open("w", encoding="utf-8")
    for r in rows:
        r["text"] = r["text"].split("\n\n" + MARK)[0]
        if (r["doc"], r["page"]) not in want or r["text"].startswith("[OCR]"):
            continue
        if r["doc"] not in docs:
            docs[r["doc"]] = pymupdf.open(stream=files[r["doc"]].read_bytes(), filetype="pdf")
        page = docs[r["doc"]][r["page"] - 1]
        area = page.rect.width * page.rect.height
        have = norm(r["text"])
        got, add, nimg = [], [], 0
        for im in page.get_image_info():
            bb = pymupdf.Rect(im["bbox"]) & page.rect
            if bb.is_empty or bb.width * bb.height < 0.05 * area:
                continue
            nimg += 1
            res = eng(page.get_pixmap(dpi=150, clip=bb).tobytes("png"))
            for t, sc in zip(res.txts or [], res.scores or []):
                got.append({"text": t, "score": float(sc)})
                n = norm(t)
                if float(sc) >= MIN_CONF and len(n) >= 2 and n not in have and t not in add:
                    add.append(t)
        raw.write(json.dumps({"doc": r["doc"], "page": r["page"], "lines": got}, ensure_ascii=False) + "\n")
        if add:
            r["text"] += "\n\n" + MARK + "\n" + "\n".join(add)
        log.append([r["doc"], r["page"], nimg, len(got), len(add)])
    raw.close()
    with src.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with (project / "parsed" / "OCR_그림쪽.csv").open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(log)
    print("그림 OCR", len(log) - 1, "쪽, 덧붙인 줄", sum(x[4] for x in log[1:]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
