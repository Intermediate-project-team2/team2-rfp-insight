"""데이터 폴더 안의 폴더·파일 이름. 파싱과 청킹이 읽고 쓰는 곳을 한곳에 둔다.
입력은 data/raw/, 파싱이 만드는 것은 모두 data/parsed/ (다음 단계가 읽는 결과는 그 안의 final/), 청킹이 만드는 것은 data/processed/ 에 있다.

모두 데이터 폴더(실행기의 --root, 기본은 저장소 루트) 기준 상대경로다. 쓸 때는 root / PAGES 처럼 붙인다.
실행기(src/pipelines/run_pipeline.py)와 청킹(src/chunking/chunk_common.py)도 이 파일의 이름을 읽는다. 경로를 다른 곳에 따로 적지 않는다.

버전: 기준 결과는 data/parsed/final/ 과 data/processed/ 에 있다. 파싱이나 청킹을 바꿔 볼 때는 버전 이름을 주어 다른 폴더에 만든다.
  파싱 버전 p2                         -> data/parsed/p2/                         (최종본과 거기서 뽑은 메타데이터)
  청킹 버전 structure-v3               -> data/processed/chunks/structure-v3/     (기준 파싱본으로 만든 청크)
  파싱 버전 p2 + 청킹 버전 structure-v3 -> data/processed/chunks/p2-structure-v3/  (이름에 어느 파싱본의 청크인지 남긴다)
폴더를 정하는 곳은 아래 final_dir, chunk_dir 둘뿐이다. 메타데이터 초안의 자리는 metadata_draft 가 정한다.
"""
import re
from pathlib import Path

# 입력 (사람이 둔다)
ORIGINALS = "data/raw/originals"                    # 원본 HWP·PDF
PDF = "data/raw/PDF"                                # 변환한 PDF. 서버가 읽는 곳(RFP_DATA_DIR 의 raw/PDF)과 같다
DOCUMENT_LIST = "data/raw/document_list.csv"        # 받은 문서 목록(발주기관·사업명)
DOC_IDS = "data/raw/doc_ids.csv"                    # 문서 번호표. 데이터 담당자가 공유한다. 파싱은 읽기만 하고 번호를 매기지 않는다
DOC_IDS_SHA256 = "fc9bff0e5c7af068c7aface2d240f12bb88fec94fa7cdec927f213efa98c22b2"    # 팀이 정한 번호표의 해시. 문서를 추가해 번호표가 바뀌면 함께 고친다(make_doc_ids.py 가 새 값을 찍는다)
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
PICTURE_READINGS = f"{PARSED}/picture_readings.jsonl"   # 모델이 그림에서 읽은 글(v1_trim/with_ocr.py). 같은 그림은 다시 읽지 않는다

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

# 메타데이터 초안 (파싱 안에서만 읽는다)
METADATA_DRAFT = f"{PARSED}/metadata_draft.csv"     # build_metadata 결과(100건). 사람이 verified 를 채운 행은 다시 만들 때 지킨다. 다른 파싱 버전의 것은 metadata_draft 가 정한다

# 결과 (다음 단계가 읽는다)
FINAL = f"{PARSED}/final"                           # 기준 결과 폴더. 다른 파싱 버전의 최종본은 final_dir 이 정한다
FINAL_PAGES = "rfp_parsed_final.jsonl"              # 최종본. 청킹이 읽는다
FINAL_TABLES = "tables.jsonl"
FINAL_METADATA = "metadata_98.csv"                  # 글이 같은 문서를 합친 98건. 청킹이 읽는다
FINAL_METADATA_ALL = "metadata_100.csv"             # 팀 결정을 반영한 100건. 서버 DB 에 넣는다
METADATA_98 = f"{FINAL}/{FINAL_METADATA}"           # 기준 메타데이터
METADATA_100 = f"{FINAL}/{FINAL_METADATA_ALL}"

# 청킹 결과 (src/chunking 이 쓴다)
CHUNKS = "data/processed"                           # 기준 청크 폴더. 다른 버전의 청크는 chunk_dir 이 정한다
CHUNK_VERSIONS = f"{CHUNKS}/chunks"                 # 버전별 청크 폴더가 놓이는 곳
BASELINE_CHUNKS = "baseline_1000_200.jsonl"         # 기준선 청크(1000자, 겹침 200자). 이름의 숫자는 chunk_baseline 의 SIZE, OVERLAP
STRUCTURE_CHUNKS = "structure_chunks.jsonl"         # 구조 기반 청크. 색인이 읽는다
CHUNK_CHECK = "chunk_check.json"                    # 두 청크 파일을 원문과 대조한 수치
CHUNK_RECORD = "version.json"                       # 구조 기반 청크를 무엇으로 만들었는지(파싱본, 길이, 코드, 입력과 출력의 해시)
BOUNDARY_LOG = "chunk_table_boundary_log.csv"       # 쪽을 넘는 표를 이었는지 나눴는지의 기록


# 버전 이름 -> 폴더
VERSION_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")      # 영문 소문자·숫자, 사이에 하이픈. 예: p2, structure-v3
BASELINE_PARSE = "final"                                    # 기준 파싱본의 폴더 이름. 버전 이름으로 쓸 수 없다


def check_version(name: str, what: str) -> str:
    """버전 이름이 폴더 이름으로 쓸 수 있는 모양인지 본다. 아니면 ValueError."""
    if not VERSION_NAME.fullmatch(name):
        raise ValueError(f"{what} 버전 이름은 영문 소문자·숫자와 하이픈으로 짓는다(예: p2, structure-v3): {name}")
    return name


def final_dir(parse_version: str | None = None) -> str:
    """파싱 최종본 폴더. 버전을 주지 않으면 기준 폴더."""
    if not parse_version:
        return FINAL
    if parse_version == BASELINE_PARSE:
        raise ValueError(f"파싱 버전 이름으로 '{BASELINE_PARSE}' 은 쓸 수 없다. 기준 파싱본의 폴더 이름이다. 기준을 쓰려면 버전을 주지 않는다.")
    return f"{PARSED}/{check_version(parse_version, '파싱')}"


def metadata_draft(root: Path, final: Path | None = None) -> Path:
    """최종본 폴더(final)에서 뽑은 메타데이터 초안의 자리. 기준 초안은 중간 결과 폴더에, 다른 버전의 초안은 그 버전 폴더 안에 둔다."""
    if final is None or (root / final).resolve() == (root / FINAL).resolve():
        return root / METADATA_DRAFT
    return root / final / Path(METADATA_DRAFT).name


def chunk_dir(parse_version: str | None = None, chunk_version: str | None = None) -> str:
    """청크와 검사 결과 폴더. 둘 다 주지 않으면 기준 폴더.
    기준이 아닌 파싱본으로 만든 청크는 기준 폴더에 쓸 수 없으므로, 파싱 버전을 주면 청킹 버전도 주어야 한다."""
    if not chunk_version:
        if parse_version:
            raise ValueError(f"파싱 버전({parse_version})으로 만든 청크는 {CHUNKS} 에 쓸 수 없다. 기준 청크가 있는 곳이다. 청킹 버전도 준다.")
        return CHUNKS
    final_dir(parse_version)                                  # 파싱 버전 이름 검사
    name = check_version(chunk_version, "청킹")
    return f"{CHUNK_VERSIONS}/{parse_version}-{name}" if parse_version else f"{CHUNK_VERSIONS}/{name}"
