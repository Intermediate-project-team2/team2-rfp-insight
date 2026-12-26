"""데이터 폴더 안의 폴더·파일 이름. 파싱과 청킹이 읽고 쓰는 곳을 한곳에 둔다.
입력은 data/raw/, 파싱이 만드는 것은 모두 data/parsed/ (다음 단계가 읽는 결과는 그 안의 final/), 청킹이 만드는 것은 data/processed/ 에 있다.

모두 데이터 폴더(실행기의 --root, 기본은 저장소 루트) 기준 상대경로다. 쓸 때는 root / PAGES 처럼 붙인다.
실행기(src/pipelines/run_pipeline.py)와 청킹(src/chunking/chunk_common.py)도 이 파일의 이름을 읽는다. 경로를 다른 곳에 따로 적지 않는다.
"""
# 입력 (사람이 둔다)
ORIGINALS = "data/raw/originals"                    # 원본 HWP·PDF
PDF = "data/raw/PDF"                                # 변환한 PDF. 서버가 읽는 곳(RFP_DATA_DIR 의 raw/PDF)과 같다
DOCUMENT_LIST = "data/raw/document_list.csv"        # 받은 문서 목록(발주기관·사업명)
KEYWORDS = "data/raw/keywords_100.csv"              # 없어도 됨: 사람·LLM 이 적은 키워드
G2B_VALUES = "data/raw/g2b_values.csv"              # 없어도 됨: 나라장터 조회 값
CORRECTIONS = "data/raw/corrections.csv"            # 없어도 됨: 원문을 읽고 고친 값

# 중간 결과 (단계마다 만들고 고친다)
PARSED = "data/parsed"
PAGES = f"{PARSED}/pages.jsonl"                     # 쪽별 본문
PAGES_CLEAN = f"{PARSED}/pages_clean.jsonl"         # 머리말·꼬리말을 뺀 본문. 뒤 단계가 이 파일을 고쳐 쓴다
TABLES = f"{PARSED}/tables.jsonl"                   # HTML 표
HWP_REFERENCE = f"{PARSED}/hwp_reference.jsonl"     # HWP 원본에서 꺼낸 글과 표
PAGES_CLEAN_PDF_ONLY = f"{PARSED}/pages_clean_pdf_only.jsonl"   # HWP 로 고치기 전의 사본(실행기가 남긴다)
TABLES_PDF_ONLY = f"{PARSED}/tables_pdf_only.jsonl"
OCR_RAW = f"{PARSED}/ocr_raw.jsonl"                 # 빈 쪽 OCR 원문
OCR_FIGURES_RAW = f"{PARSED}/ocr_figures_raw.jsonl"  # 그림 쪽 OCR 원문

# 중간 결과의 기록 (사람이 확인하는 파일)
EXTRACT_SUMMARY = f"{PARSED}/extract_summary.csv"
EXTRACT_FAILURES = f"{PARSED}/extract_failures.csv"
REMOVED_LINES = f"{PARSED}/removed_lines.csv"
REMOVED_LINES_DETAIL = f"{PARSED}/removed_lines_detail.csv"
OCR_PAGES = f"{PARSED}/ocr_pages.csv"
OCR_FIGURE_PAGES = f"{PARSED}/ocr_figure_pages.csv"
GRAPHIC_PAGES = f"{PARSED}/graphic_pages.csv"
SPACING_RESTORED = f"{PARSED}/spacing_restored.csv"
HWP_CELL_LAYOUT = f"{PARSED}/hwp_cell_layout.csv"
SCHEMA_VALIDATION = f"{PARSED}/schema_validation.md"
SCHEMA_FAILURES = f"{PARSED}/schema_failures.csv"

# 문서 번호와 메타데이터 초안 (파싱 안에서만 읽는다)
DOC_IDS = f"{PARSED}/doc_ids.csv"                   # 문서 번호 대조표. 한 번 매긴 번호를 지킨다
METADATA_DRAFT = f"{PARSED}/metadata_draft.csv"     # build_metadata 결과(100건). 사람이 verified 를 채운 행은 다시 만들 때 지킨다

# 결과 (다음 단계가 읽는다)
FINAL = f"{PARSED}/final"                           # 결과 폴더. 최종본은 실행기의 --final-dir 로 다른 폴더에 쓸 수 있다
FINAL_PAGES = "rfp_parsed_final.jsonl"              # 최종본. 청킹이 읽는다
FINAL_TABLES = "tables.jsonl"
METADATA_98 = f"{FINAL}/metadata_98.csv"            # 글이 같은 문서를 합친 98건. 청킹이 읽는다
METADATA_100 = f"{FINAL}/metadata_100.csv"          # 팀 결정을 반영한 100건

# 청킹 결과 (src/chunking 이 쓴다)
CHUNKS = "data/processed"                           # 청크 폴더. 실행기의 --chunk-dir 로 다른 폴더에 쓸 수 있다
BASELINE_CHUNKS = "baseline_1000_200.jsonl"         # 기준선 청크(1000자, 겹침 200자). 이름의 숫자는 chunk_baseline 의 SIZE, OVERLAP
STRUCTURE_CHUNKS = "structure_chunks.jsonl"         # 구조 기반 청크. 색인이 읽는다
CHUNK_CHECK = "chunk_check.json"                    # 두 청크 파일을 원문과 대조한 수치
BOUNDARY_LOG = "chunk_table_boundary_log.csv"       # 쪽을 넘는 표를 이었는지 나눴는지의 기록
