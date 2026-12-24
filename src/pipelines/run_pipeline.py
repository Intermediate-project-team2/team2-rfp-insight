"""파싱·청킹 실행기. 단계 스크립트를 순서대로 새 프로세스로 부르고, 하나라도 실패하면 거기서 멈춘다.

왜 쓰는가: 단계 순서를 손으로 맞추지 않고 명령 하나로 같은 청크를 다시 만들기 위해. 윈도우와 리눅스에서 같은 명령을 쓴다.

사용(저장소 루트에서):
  python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더>             # 저장된 파싱 최종본 -> 청킹 -> 검사 -> 특수기호 후처리
  python -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더> --reparse   # 원본 HWP·PDF 부터 전부 다시(약 1시간)
  --ocr-lib <폴더>  rapidocr 패키지가 들어 있는 폴더. 생략하면 지금 파이썬에 설치된 것을 쓴다

새 프로세스로 나누는 이유: PDF 라이브러리(PyMuPDF)의 메모리가 쌓이지 않게 하고, 실패한 단계가 바로 드러나게 하려는 것이다.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
PARSERS, CHUNKING = SRC / "parsers", SRC / "chunking"


LAST_FAILURE: dict = {}          # 실패한 단계(실패 기록 파일에 남김)


def run(root: Path, script: Path, *args) -> None:
    name = script.stem + "".join(f" {a}" for a in args if isinstance(a, int))
    LAST_FAILURE["단계"] = name
    print(f"[{name}] 시작", flush=True)
    t0 = time.time()
    code = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), str(root), *map(str, args)], cwd=root).returncode
    print(f"[{name}] {'완료' if code == 0 else f'실패(종료 코드 {code})'} {time.time() - t0:.0f}초", flush=True)
    if code:
        LAST_FAILURE.update({"단계": name, "종료_코드": code})
        sys.exit(1)


def find_ocr_lib() -> str:
    spec = importlib.util.find_spec("rapidocr")
    if spec is None:
        sys.exit("rapidocr 가 없다. pip install -r requirements-data.txt 를 하거나 --ocr-lib <폴더> 를 지정한다.")
    return str(Path(spec.origin).parents[1])


def parse(root: Path, lib: str) -> None:
    """원본 HWP·PDF -> 파싱_최종본/ 과 메타데이터."""
    run(root, PARSERS / "extract_pdf.py")
    run(root, PARSERS / "clean_pages.py")
    run(root, PARSERS / "ocr_empty_pages.py", lib)
    for start in range(1, 101, 8):                       # 표는 문서 8개씩(메모리)
        run(root, PARSERS / "build_tables_html.py", start, min(start + 7, 100))
    run(root, PARSERS / "audit_graphics.py")             # OCR 할 그림 쪽 목록을 만든다
    run(root, PARSERS / "ocr_figures.py", lib)
    for name in ("pages_clean", "tables"):               # HWP 로 고치기 전 결과를 따로 남긴다
        shutil.copy2(root / f"parsed/{name}.jsonl", root / f"parsed/{name}_pdf_only.jsonl")
    for script in ("hwp_reference", "restore_spacing", "split_rows", "validate_schema", "make_doc_ids", "build_final",
                   "build_metadata", "apply_team_decisions"):
        run(root, PARSERS / f"{script}.py")


OUTPUTS = ("baseline_1000_200.jsonl", "structure_chunks.jsonl", "chunk_check.json",
           "chunk_table_boundary_log.csv", "run_log.json",
           "structure_chunks_cleaned.jsonl")
BACKUP, MARK, FAILED = ".backup", ".in_progress", "run_failed.json"
METHOD_NAMES = ("기준(1000/200)", "구조 기반")
MUST_BE_ZERO = ("원문과 다른 청크", "누락 글자", "길이 상한 초과", "청크에 없는 표 ID", "청크 번호 중복")


def gate(result: Path) -> None:
    """검사 결과에서 0이어야 하는 항목을 확인한다."""
    checks = json.loads(result.read_text(encoding="utf-8"))
    bad = [f"{name} 결과 없음" for name in METHOD_NAMES if name not in checks]
    bad += [f"{name} {key} 가 양의 정수가 아님" for name, r in checks.items() for key in ("문서", "청크")
            if type(r.get(key)) is not int or r[key] <= 0]
    bad += [f"{name} {key} {r.get(key, '항목 없음')}" for name, r in checks.items() for key in MUST_BE_ZERO
            if type(r.get(key)) is not int or r[key]]
    if bad:
        sys.exit("검사 실패: " + ", ".join(bad))


def save(path: Path, data: bytes) -> None:
    """임시 파일에 쓰고 디스크까지 내린 뒤 이름을 바꾼다."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def recover(out: Path) -> bool:
    """끝나지 못한 실행이 있으면 실행 전 파일로 되돌린다. 되돌리는 중에 또 꺼져도 다시 부르면 된다."""
    mark, backup = out / MARK, out / BACKUP
    if not mark.exists():
        return False
    if not backup.is_dir():
        raise RuntimeError(f"복구 실패: 이전 결과 백업({backup.name})이 없습니다. 파일을 확인한 뒤 {MARK} 를 지우세요.")
    for n in OUTPUTS:
        if (backup / n).exists():
            save(out / n, (backup / n).read_bytes())
        else:
            (out / n).unlink(missing_ok=True)
        (out / (n + ".tmp")).unlink(missing_ok=True)
    mark.unlink()
    shutil.rmtree(backup, ignore_errors=True)
    return True


def chunk(root: Path) -> None:
    """파싱_최종본/ + 메타데이터 -> data/processed/ 의 청크 2종, 검사 결과, 후처리한 청크.

    한 단계라도 실패하거나 검사에서 원문 불일치·누락·상한 초과가 나오면 실행 전 파일로 되돌린다.
    전원이 꺼지거나 강제 종료되면 표시 파일(.in_progress)이 남고, 다음 실행이 먼저 되돌린다.
    표시 파일이 있는 동안의 data/processed 는 쓰지 않는다.
    """
    out = root / "data" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    LAST_FAILURE.clear()
    if recover(out):
        print("이전 실행이 끝나지 않아 실행 전 파일로 되돌림", flush=True)
    backup = out / BACKUP
    shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir()
    for n in OUTPUTS:
        if (out / n).exists():
            save(backup / n, (out / n).read_bytes())
    save(out / MARK, b"")                  # 백업을 다 쓴 다음에 표시한다
    try:
        for script in ("chunk_baseline", "chunk_structure", "check_chunks", "embedding_input"):
            run(root, CHUNKING / f"{script}.py")
        LAST_FAILURE["단계"] = "검사 기준"
        gate(out / "chunk_check.json")
    except BaseException as error:
        recover(out)
        save(out / FAILED, json.dumps({**LAST_FAILURE, "오류": type(error).__name__, "내용": str(error)[:500]},
                                      ensure_ascii=False, indent=1).encode("utf-8"))
        print("실패: data/processed 를 실행 전 상태로 되돌림", flush=True)
        raise
    (out / FAILED).unlink(missing_ok=True)
    (out / MARK).unlink()
    shutil.rmtree(backup, ignore_errors=True)
    for name in ("baseline_1000_200.jsonl", "structure_chunks.jsonl", "structure_chunks_cleaned.jsonl"):
        data = (root / "data" / "processed" / name).read_bytes()
        print(f"{name}: 줄 {data.count(b'\n'):,} · 해시 {hashlib.sha256(data).hexdigest()[:16]}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="파싱·청킹 실행기(설명은 이 파일 맨 위)")
    ap.add_argument("--root", default=str(SRC.parent), help="데이터 폴더(기본: 저장소 루트)")
    ap.add_argument("--reparse", action="store_true", help="원본 HWP·PDF 부터 다시 파싱")
    ap.add_argument("--ocr-lib", default="", help="rapidocr 패키지가 들어 있는 폴더")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    # 손으로 작성·확인한 메타데이터 값. 없으면 사업명·청크가 달라지므로 먼저 확인한다
    need = ["PDF", "원본", "문서목록_메타데이터.csv",
            "공유자료/키워드_100건.csv", "공유자료/g2b_값.csv", "공유자료/교정_값.csv"] if a.reparse else ["파싱_최종본/rfp_parsed_final.jsonl", "공유자료/최종/메타데이터_98건.csv"]
    missing = [n for n in need if not (root / n).exists()]
    if missing:
        sys.exit(f"데이터 폴더에 입력이 없다: {', '.join(missing)}")
    if a.reparse:
        parse(root, str(Path(a.ocr_lib).resolve()) if a.ocr_lib else find_ocr_lib())
    chunk(root)


if __name__ == "__main__":
    main()
