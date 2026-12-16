"""파싱 전체를 순서대로 실행하고 마지막에 검증한다.

사용: python -I -X utf8 src/parsers/run_all.py <프로젝트 루트> <RapidOCR 라이브러리 폴더>
단계마다 새 프로세스로 돌린다(PyMuPDF 메모리 누적 방지). 표는 문서 8개씩 나눠 만든다.
어느 단계가 실패하면 거기서 멈춘다. 검증 결과는 parsed/ 의 *.md 에 기록된다.
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

root = Path(sys.argv[1]).resolve()
lib = sys.argv[2] if len(sys.argv) > 2 else None
P = Path(__file__).resolve().parent
LOGS = root / "logs"


def run(label, *args):
    t0 = time.time()
    print(f"[{label}] 시작", flush=True)
    # 출력은 logs/ 에 단계별로 저장한다 (실패 원인 추적용)
    LOGS.mkdir(exist_ok=True)
    log = LOGS / f"{label.replace(' ', '_').replace('/', '-')}.log"
    with open(log, "w", encoding="utf-8") as lf:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", *map(str, args)], cwd=root,
                           stdout=lf, stderr=subprocess.STDOUT)
    ok = r.returncode == 0
    print(f"[{label}] {'완료' if ok else '실패(코드 %d) -> %s' % (r.returncode, log)} {time.time() - t0:.0f}초", flush=True)
    if not ok:
        sys.exit(1)


run("추출", P / "extract_pdf.py", root)
run("정제", P / "clean_pages.py", root)
if lib:
    run("쪽 전체 OCR", P / "ocr_empty_pages.py", root, lib)
for s in range(1, 101, 8):
    run(f"표 {s}-{min(s + 7, 100)}", P / "build_tables_html.py", root, s, min(s + 7, 100))
run("그림 쪽 찾기", P / "audit_graphics.py", root)
if lib:
    run("그림 속 글자 OCR", P / "ocr_figures.py", root, lib)
# PDF 만 읽은 결과를 따로 남긴다. HWP 원본으로 고친 뒤에는 HWP 직접 파싱과 견줄 수 없다(notebooks/03)
for name in ("pages_clean", "tables"):
    shutil.copy2(root / f"parsed/{name}.jsonl", root / f"parsed/{name}_pdf_only.jsonl")
# HWP 원본이 있는 96개 문서는 원본 글로 띄어쓰기·줄바꿈을 되돌리고, 한 칸에 뭉친 행을 원본의 칸 배치대로 나눈다
run("HWP 원본 읽기", P / "hwp_reference.py", root)
run("띄어쓰기 복원", P / "restore_spacing.py", root)
run("행 나누기", P / "split_rows.py", root)
run("스키마 검증", P / "validate_schema.py", root)
run("표 검증", P / "validate_tables.py", root)
run("통합 검증", P / "verify_all.py", root)
if (P / "test_parsed.py").exists():   # 원문이 든 시험 파일은 저장소에 없음
    run("회귀 시험", P / "test_parsed.py", root)
run("검수용 md", P / "export_review_md.py", root)
run("문서 번호 대조", P / "make_doc_ids.py", root)
run("최종본", P / "build_final.py", root)
print("전체 완료")
