"""글자가 거의 없는 쪽(이미지로만 된 서식·표)에 한국어 OCR(RapidOCR, PP-OCRv5 korean)을 적용해 pages_clean.jsonl 을 갱신한다.

사용:  python -I src/parsers/ocr_empty_pages.py <프로젝트 폴더> <rapidocr 설치 폴더>
- 대상: 정제 글자 수가 MIN_CHARS 미만인 쪽
- OCR 결과(쪽 번호 줄은 뺀다)가 더 길면 텍스트를 '[OCR]' 표시와 함께 교체하고, 대상 목록을 parsed/OCR_적용쪽.csv 에 남긴다
- 주의: clean_pages.py 를 다시 돌리면 pages_clean.jsonl 이 새로 만들어지므로, 그 뒤에 이 스크립트를 다시 실행한다
"""
import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

MIN_CHARS = 30
DPI = 150
# '- 9 -' 같은 쪽 번호 줄. 세면 제목만 있는 쪽에서 OCR 글이 더 길어 보여, 맞는 제목이 잘못 읽은 글로 바뀐다 (006번 11쪽 '…' → '…', 18쪽)
PAGE_NUM = re.compile(r"\s*[-–]\s*\d+\s*[-–]\s*")


def main(project: Path, lib: str) -> None:
    sys.path.insert(0, lib)
    sys.stdout.reconfigure(encoding="utf-8")
    import pymupdf
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    eng = RapidOCR(params={"Rec.lang_type": LangRec.KOREAN, "Rec.ocr_version": OCRVersion.PPOCRV5,
                           "Rec.model_type": ModelType.MOBILE})
    files = {unicodedata.normalize("NFC", p.stem): p for p in (project / "PDF").glob("*.pdf")}
    src = project / "parsed" / "pages_clean.jsonl"
    rows = [json.loads(l) for l in src.open(encoding="utf-8")]
    todo = [r for r in rows if len(r["text"].strip()) < MIN_CHARS and not r["text"].startswith("[OCR]")]
    print("OCR 대상", len(todo), "쪽")
    docs: dict[str, object] = {}
    log = [["문서", "쪽", "기존 글자수", "OCR 글자수", "평균 신뢰도", "적용", "기존 텍스트(원본 보존)"]]
    raw_f = (project / "parsed" / "ocr_raw.jsonl").open("w", encoding="utf-8")
    for r in todo:
        if r["doc"] not in docs:
            docs[r["doc"]] = pymupdf.open(stream=files[r["doc"]].read_bytes(), filetype="pdf")
        pix = docs[r["doc"]][r["page"] - 1].get_pixmap(dpi=DPI)
        res = eng(pix.tobytes("png"))
        txt = "\n".join(l for l in res.txts or [] if not PAGE_NUM.fullmatch(l)).strip()
        scores = [float(x) for x in (res.scores or [])]
        conf = round(sum(scores) / len(scores), 3) if scores else ""
        old = r["text"].strip()
        use = len(txt) > len(old)
        raw_f.write(json.dumps({"doc": r["doc"], "page": r["page"], "lines": list(res.txts or []), "scores": scores,
                                "old_text": old}, ensure_ascii=False) + "\n")
        log.append([r["doc"], r["page"], len(old), len(txt), conf, "예" if use else "아니오", old[:80]])
        if use:
            # 원래 있던 글자(대개 붙임 제목)가 OCR 글에 없으면 앞에 남긴다 (42쪽에서 제목이 사라지던 것)
            squash = lambda s: "".join(ch for ch in s if ch.isalnum())
            keep = old + "\n" if old and squash(old) not in squash(txt) else ""
            r["text"] = "[OCR]\n" + keep + txt
    raw_f.close()
    with src.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with (project / "parsed" / "OCR_적용쪽.csv").open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(log)
    print("적용", sum(1 for x in log[1:] if x[5] == "예"), "쪽 / 대상", len(todo))


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
