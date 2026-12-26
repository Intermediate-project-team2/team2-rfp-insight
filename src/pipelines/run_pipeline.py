"""파싱·청킹 실행기. 단계 스크립트를 순서대로 새 프로세스로 부르고, 하나라도 실패하면 거기서 멈춘다.

왜 쓰는가: 단계 순서를 손으로 맞추지 않고 명령 하나로 같은 청크를 다시 만들기 위해. 윈도우와 리눅스에서 같은 명령을 쓴다.

사용(저장소 루트에서):
  python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더>             # 저장된 파싱 최종본 -> 청킹 -> 검사
  python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse   # 원본 HWP·PDF 부터 전부 다시(약 1시간)
  --ocr-lib <폴더>  rapidocr 패키지가 들어 있는 폴더. 생략하면 지금 파이썬에 설치된 것을 쓴다
  --ocr-min-chars <수>  글자가 이보다 적은 쪽에 OCR 을 쓴다. 생략하면 30
  --final-dir <폴더>  기준(data/parsed/final)이 아닌 파싱 최종본 폴더. --reparse 와 함께 주면 최종본을 여기에 쓰고,
                     --chunk-dir 와 함께 주면 여기 있는 최종본으로 청킹한다. 기준 최종본을 덮어쓰지 않고 파싱을 다시 해 볼 때 쓴다.
                     --chunk-dir 없이 주면 최종본까지만 만들고 멈춘다(기준 청크를 다른 파싱 결과로 덮어쓰지 않게)
  --chunk-dir <폴더>  청크와 검사 결과를 쓸 폴더. 생략하면 data/processed. 청크 버전 폴더에 바로 쓰거나 시험 청크를 따로 둘 때 쓴다

--final-dir, --chunk-dir 은 데이터 폴더 기준 상대경로나 절대경로로 준다. 메타데이터는 언제나 기준 폴더의 것을 읽는다.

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
import data_paths as P  # noqa: E402

CHUNKS = "data/processed"                                # 청킹이 쓰는 기본 폴더 (src/chunking/chunk_common.py 의 OUT 과 같은 값)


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


def chunk(root: Path, final: Path | None = None, out: Path | None = None) -> None:
    """파싱 최종본 + 메타데이터 -> 청크 2종과 검사 결과.

    final: 읽을 최종본 폴더(없으면 기준 최종본). out: 쓸 폴더(없으면 data/processed)."""
    where = [*(["--final-dir", final] if final else []), *(["--chunk-dir", out] if out else [])]
    for script in ("chunk_baseline", "chunk_structure", "check_chunks"):
        run(root, CHUNKING / f"{script}.py", *where)
    for name in ("baseline_1000_200.jsonl", "structure_chunks.jsonl"):
        data = (out or root / CHUNKS).joinpath(name).read_bytes()
        print(f"{name}: 줄 {data.count(b'\n'):,} · 해시 {hashlib.sha256(data).hexdigest()[:16]}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="파싱·청킹 실행기(설명은 이 파일 맨 위)")
    ap.add_argument("--root", default=str(SRC.parent), help="데이터 폴더(기본: 저장소 루트)")
    ap.add_argument("--reparse", action="store_true", help="원본 HWP·PDF 부터 다시 파싱")
    ap.add_argument("--ocr-lib", default="", help="rapidocr 패키지가 들어 있는 폴더")
    ap.add_argument("--ocr-min-chars", type=int, help="글자가 이보다 적은 쪽에 OCR 을 쓴다(기본 30)")
    ap.add_argument("--final-dir", default="", help="기준이 아닌 파싱 최종본 폴더(--reparse 나 --chunk-dir 와 함께)")
    ap.add_argument("--chunk-dir", default="", help="청크와 검사 결과를 쓸 폴더(기본 data/processed)")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    final = root / a.final_dir if a.final_dir else None
    out = root / a.chunk_dir if a.chunk_dir else None
    if final and not (a.reparse or out):
        sys.exit("--final-dir 은 --reparse 나 --chunk-dir 와 함께 쓴다.")
    if final and out and out.resolve() == (root / CHUNKS).resolve():
        sys.exit(f"--final-dir 로 읽은 최종본의 청크는 {CHUNKS} 에 쓸 수 없다. 기준 청크가 있는 곳이다. --chunk-dir 에 다른 폴더를 준다.")
    need = [P.PDF, P.ORIGINALS, P.DOCUMENT_LIST] if a.reparse else [final / P.FINAL_PAGES if final else f"{P.FINAL}/{P.FINAL_PAGES}"]
    need += [P.METADATA_98] if out or not a.reparse else []      # 기준 폴더를 다시 파싱할 때는 메타데이터도 새로 만든다
    missing = [str(n) for n in need if not (root / n).exists()]
    if missing:
        sys.exit(f"데이터 폴더에 입력이 없다: {', '.join(missing)}")
    if a.reparse:
        parse(root, str(Path(a.ocr_lib).resolve()) if a.ocr_lib else find_ocr_lib(), final, a.ocr_min_chars)
        if final and not out:
            print(f"파싱 최종본을 {final} 에 썼다. 메타데이터와 청킹은 하지 않았다.")
            return
    chunk(root, final, out)


if __name__ == "__main__":
    main()
