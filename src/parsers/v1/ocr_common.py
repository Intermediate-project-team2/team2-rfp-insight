"""OCR 엔진 설정. 쪽 전체 OCR(ocr_empty_pages.py)과 그림 OCR(ocr_figures.py)이 같은 엔진을 쓰도록 한 곳에 둔다."""
import sys


def load_engine(lib: str):
    """rapidocr 설치 폴더(lib)를 모듈 찾는 길 맨 앞에 넣고 한국어 OCR 엔진(RapidOCR, PP-OCRv5 korean)을 만든다.

    (pymupdf 모듈, 엔진) 을 돌려준다. pymupdf 도 같은 폴더의 것을 써야 해서 길을 넣은 뒤에 여기서 가져온다."""
    sys.path.insert(0, lib)
    sys.stdout.reconfigure(encoding="utf-8")
    import pymupdf
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    eng = RapidOCR(params={"Rec.lang_type": LangRec.KOREAN, "Rec.ocr_version": OCRVersion.PPOCRV5,
                           "Rec.model_type": ModelType.MOBILE})
    return pymupdf, eng
