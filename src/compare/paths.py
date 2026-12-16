"""비교에 쓰는 입력·출력 경로. PDF 파싱 결과의 위치는 여기 한 곳에서만 바꾼다."""
import os
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = Path(__file__).resolve().parents[2] / "data" / "raw"
# 우리 PDF 파서 결과. HWP로 보정하기 전 것만 쓴다 (보정 뒤 최종본을 HWP와 비교하면 순환).
# 다른 결과로 다시 실행하려면 아래 세 줄 또는 환경변수 RFP_PDF_PARSED 만 바꾼다.
PDF_PARSED = Path(os.environ.get("RFP_PDF_PARSED", ROOT / "parsed"))
PDF_PAGES = PDF_PARSED / "pages_clean_pdf_only.jsonl"                 # 쪽 단위 글 (doc, page, text)
PDF_TABLES = PDF_PARSED / "tables_pdf_only.jsonl"                     # 표 (doc, page, html)
PDF_BASIS = os.environ.get("RFP_PDF_BASIS", "파서 검수 반영, HWP 보정 전")   # 해설에 표시
# 문서 번호(R001 형식)·처리 시간·OCR 쪽 수는 노트북 02의 집계를 쓴다 (02를 먼저 실행)
PDF_DOCS = ROOT / "notebooks" / "중간결과" / "02_pdf" / "결과" / "02_문서별_집계.csv"
HWP_NOTEBOOK = REPO / "notebooks" / "01_hwp_direct_extraction.ipynb"  # HWP 직접 파서
OUT = ROOT / "notebooks" / "중간결과" / "03_비교"                      # 수치 저장
SUMMARY = ROOT / "notebooks" / "중간결과" / "03_비교_요약.md"          # 보고서용 요약


def nfc(s):
    """한글 파일명 표기 통일."""
    return unicodedata.normalize("NFC", s)
