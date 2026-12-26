"""파싱·청킹 실행기. 단계 스크립트를 순서대로 새 프로세스로 부르고, 하나라도 실패하면 거기서 멈춘다.

왜 쓰는가: 단계 순서를 손으로 맞추지 않고 명령 하나로 같은 청크를 다시 만들기 위해. 윈도우와 리눅스에서 같은 명령을 쓴다.

사용(저장소 루트에서):
  python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더>             # 저장된 파싱 최종본 -> 청킹 -> 검사
  python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse   # 원본 HWP·PDF 부터 전부 다시(약 1시간)
  --ocr-lib <폴더>  rapidocr 패키지가 들어 있는 폴더. 생략하면 지금 파이썬에 설치된 것을 쓴다
  --ocr-min-chars <수>  글자가 이보다 적은 쪽에 OCR 을 쓴다. 생략하면 30
  --parse-version <이름>  파싱본의 버전. 최종본을 data/parsed/<이름>/ 에 쓰고(--reparse), 청킹은 거기서 읽는다.
                         생략하면 기준(data/parsed/final). 기준 최종본을 덮어쓰지 않고 파싱을 바꿔 볼 때 쓴다
  --chunk-version <이름>  청크의 버전. 청크와 검사 결과를 data/processed/chunks/<이름>/ 에 쓴다.
                         --parse-version 과 함께 주면 폴더 이름이 <파싱 버전>-<청킹 버전> 이 된다. 생략하면 기준(data/processed)
  --chunk-max <MAX> [MAX_REQ]  구조 기반 청크의 길이 상한(일반 청크, 요구사항 청크). 생략하면 1000, 1800.
                         청킹과 검사에 같은 값을 넘긴다. --chunk-version 과 함께만 받는다(기준 청크는 기본 길이로만 만든다)

  예) --reparse --parse-version p2 --chunk-version structure-v3
      -> data/parsed/p2/ 에 최종본, data/processed/chunks/p2-structure-v3/ 에 청크

규칙:
- 버전을 주지 않으면 기준 자리(data/parsed/final, data/processed)를 읽고 쓴다.
- --parse-version 만 주면 청킹을 하지 않는다(--reparse 와 함께: 파싱까지만). 기준이 아닌 파싱본의 청크를 기준 자리에 쓰지 않기 위해서다.
- 이미 파일이 있는 버전 폴더에는 쓰지 않고 시작할 때 멈춘다. 다른 이름을 주거나 폴더를 지운다. 기준 자리는 다시 만들 수 있다.
- 메타데이터는 언제나 기준 폴더의 것을 읽는다. 버전 이름은 영문 소문자·숫자와 하이픈으로 짓는다.

데이터 폴더 안의 폴더·파일 이름은 src/parsers/data_paths.py 에 모여 있다.

새 프로세스로 나누는 이유: PDF 라이브러리(PyMuPDF)의 메모리가 쌓이지 않게 하고, 실패한 단계가 바로 드러나게 하려는 것이다.
"""
import argparse
import hashlib
import importlib.util
import shutil
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
PARSERS, CHUNKING = SRC / "parsers", SRC / "chunking"

sys.path.insert(0, str(PARSERS))
import data_paths as P  # noqa: E402  (데이터 폴더 안의 이름. 파싱·청킹 스크립트와 같은 파일을 읽는다)


def run(root: Path, script: Path, *args) -> None:
    name = script.stem + "".join(f" {a}" for a in args if isinstance(a, int))
    print(f"[{name}] 시작", flush=True)
    t0 = time.time()
    code = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), str(root), *map(str, args)], cwd=root).returncode
    print(f"[{name}] {'완료' if code == 0 else f'실패(종료 코드 {code})'} {time.time() - t0:.0f}초", flush=True)
    if code:
        sys.exit(1)


def find_ocr_lib() -> str:
    spec = importlib.util.find_spec("rapidocr")
    if spec is None:
        sys.exit("rapidocr 가 없다. pip install -r requirements-data.txt 를 하거나 --ocr-lib <폴더> 를 지정한다.")
    return str(Path(spec.origin).parents[1])


def parse(root: Path, lib: str, final: Path | None = None, min_chars: int | None = None) -> None:
    """원본 HWP·PDF -> 파싱 최종본과 메타데이터.

    final: 최종본을 쓸 다른 폴더. 주면 최종본까지만 만든다. min_chars: OCR 을 쓸 쪽의 글자 수 기준(없으면 스크립트 기본값)."""
    run(root, PARSERS / "extract_pdf.py")
    run(root, PARSERS / "clean_pages.py")
    run(root, PARSERS / "ocr_empty_pages.py", lib, *([] if min_chars is None else [min_chars]))
    for start in range(1, 101, 8):                       # 표는 문서 8개씩(메모리)
        run(root, PARSERS / "build_tables_html.py", start, min(start + 7, 100))
    run(root, PARSERS / "audit_graphics.py")             # OCR 할 그림 쪽 목록을 만든다
    run(root, PARSERS / "ocr_figures.py", lib)
    for now, kept in ((P.PAGES_CLEAN, P.PAGES_CLEAN_PDF_ONLY), (P.TABLES, P.TABLES_PDF_ONLY)):   # HWP 로 고치기 전 결과를 따로 남긴다
        shutil.copy2(root / now, root / kept)
    for script in ("hwp_reference", "restore_spacing", "split_rows", "validate_schema", "make_doc_ids"):
        run(root, PARSERS / f"{script}.py")
    run(root, PARSERS / "build_final.py", *([final] if final else []))
    if final:                                            # 기준이 아닌 최종본으로 기준 메타데이터를 덮어쓰지 않는다
        return
    run(root, PARSERS / "build_metadata.py")
    run(root, PARSERS / "apply_team_decisions.py")


def chunk(root: Path, parse_version: str | None = None, chunk_version: str | None = None, sizes: list[int] | None = None) -> None:
    """파싱 최종본 + 메타데이터 -> 청크 2종과 검사 결과.

    parse_version: 읽을 파싱본(없으면 기준 최종본). chunk_version: 쓸 버전 폴더(없으면 data/processed). 청킹 스크립트에 같은 이름의 인자로 넘긴다.
    sizes: 구조 기반 청크의 길이 상한 [MAX] 또는 [MAX, MAX_REQ]. 만드는 스크립트와 검사하는 스크립트에 같은 값을 넘긴다. 기준선 청크는 비교용이라 그대로다."""
    where = [*(["--parse-version", parse_version] if parse_version else []), *(["--chunk-version", chunk_version] if chunk_version else [])]
    run(root, CHUNKING / "chunk_baseline.py", *where)
    for script in ("chunk_structure", "check_chunks"):
        run(root, CHUNKING / f"{script}.py", *(sizes or []), *where)
    for name in (P.BASELINE_CHUNKS, P.STRUCTURE_CHUNKS):
        data = (root / P.chunk_dir(parse_version, chunk_version) / name).read_bytes()
        print(f"{name}: 줄 {data.count(b'\n'):,} · 해시 {hashlib.sha256(data).hexdigest()[:16]}")


def has_files(folder: Path) -> bool:
    return folder.is_dir() and any(folder.iterdir())


def empty_inputs(root: Path) -> list[str]:
    """다시 파싱할 문서가 하나도 없는 입력 폴더. 폴더만 있고 비어 있으면(.gitkeep 뿐이면) 빈 결과로 기존 결과를 덮어쓰게 된다."""
    pdfs = any((root / P.PDF).glob("*.pdf"))
    originals = any(p.is_file() and not p.name.startswith(".") for p in (root / P.ORIGINALS).iterdir())
    return [f"{name}({what})" for name, what, found in ((P.PDF, "*.pdf", pdfs), (P.ORIGINALS, "원본 파일", originals)) if not found]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="파싱·청킹 실행기(설명은 이 파일 맨 위)")
    ap.add_argument("--root", default=str(SRC.parent), help="데이터 폴더(기본: 저장소 루트)")
    ap.add_argument("--reparse", action="store_true", help="원본 HWP·PDF 부터 다시 파싱")
    ap.add_argument("--ocr-lib", default="", help="rapidocr 패키지가 들어 있는 폴더")
    ap.add_argument("--ocr-min-chars", type=int, help="글자가 이보다 적은 쪽에 OCR 을 쓴다(기본 30)")
    ap.add_argument("--parse-version", help=f"파싱본의 버전. {P.PARSED}/<이름>/ 에 쓰고 읽는다(기본: 기준 {P.FINAL})")
    ap.add_argument("--chunk-version", help=f"청크의 버전. {P.CHUNK_VERSIONS}/<이름>/ 에 쓴다(기본: 기준 {P.CHUNKS})")
    ap.add_argument("--chunk-max", type=int, nargs="+", metavar=("MAX", "MAX_REQ"), help="구조 기반 청크의 길이 상한(기본 1000 1800). --chunk-version 과 함께")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if a.chunk_max and (len(a.chunk_max) > 2 or not a.chunk_version):
        sys.exit("--chunk-max 는 값 하나(MAX)나 둘(MAX MAX_REQ)을 --chunk-version 과 함께 준다. 기준 청크는 기본 길이로만 만든다.")
    parse_only = bool(a.parse_version and not a.chunk_version)       # 기준이 아닌 파싱본의 청크는 버전 폴더에만 쓴다
    try:
        final = P.final_dir(a.parse_version)
        out = None if parse_only else P.chunk_dir(a.parse_version, a.chunk_version)
    except ValueError as e:
        sys.exit(str(e))
    if parse_only and not a.reparse:
        sys.exit("--parse-version 만으로는 할 일이 없다. 그 파싱본으로 청킹하려면 --chunk-version 을, 새로 파싱하려면 --reparse 를 함께 준다.")
    taken = [n for n in ([final] if a.reparse and a.parse_version else []) + ([out] if a.chunk_version else []) if has_files(root / n)]
    if taken:
        sys.exit(f"이미 있는 버전 폴더에는 쓰지 않는다: {', '.join(taken)}. 다른 버전 이름을 주거나 폴더를 지운다.")
    rebuilds_metadata = a.reparse and not a.parse_version            # 기준 폴더를 다시 파싱할 때만 메타데이터를 새로 만든다
    need = [P.PDF, P.ORIGINALS, P.DOCUMENT_LIST] if a.reparse else [f"{final}/{P.FINAL_PAGES}"]
    need += [] if parse_only or rebuilds_metadata else [P.METADATA_98]
    missing = [n for n in need if not (root / n).exists()]
    if missing:
        sys.exit(f"데이터 폴더에 입력이 없다: {', '.join(missing)}")
    if a.reparse and empty_inputs(root):                             # 어느 단계도 돌기 전에 멈춘다
        sys.exit(f"다시 파싱할 문서가 없다: {', '.join(empty_inputs(root))}. 기존 결과는 그대로 두었다.")
    if parse_only:
        print(f"청킹 버전(--chunk-version)이 없어 파싱까지만 한다. 최종본: {final}", flush=True)
    if a.reparse:
        lib = str(Path(a.ocr_lib).resolve()) if a.ocr_lib else find_ocr_lib()
        parse(root, lib, root / final if a.parse_version else None, a.ocr_min_chars)
    if not parse_only:
        chunk(root, a.parse_version, a.chunk_version, a.chunk_max)


if __name__ == "__main__":
    main()
