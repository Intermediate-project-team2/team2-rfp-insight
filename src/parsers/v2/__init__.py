"""파싱 V2: HWP·HWPX 는 rhwp 로 바로, PDF 는 PyMuPDF 와 Camelot 으로 읽어 같은 형식으로 만든다. 설명은 README.md.

필요한 모듈에서 바로 가져다 쓴다. 이 파일은 아무것도 가져오지 않으므로, 일정표만 쓸 때 rhwp 나 Camelot 이 없어도 된다.
  from src.parsers.v2.document import parse              # 문서 하나 -> (문서, 점검 결과, 버린 것과 남긴 것)
  from src.parsers.v2.markdown import to_markdown        # 문서 -> 마크다운
  from src.parsers.v2.hwp import HwpReader               # HWP 만
  from src.parsers.v2.pdf import PdfReader               # PDF 만
  from src.parsers.v2.schedule import read_schedule      # 일정표만
"""
