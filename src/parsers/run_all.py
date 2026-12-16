"""파싱 전체를 순서대로 실행하고 마지막에 검증한다.

사용: python -I -X utf8 src/parsers/run_all.py <프로젝트 루트> <RapidOCR 라이브러리 폴더>
단계마다 새 프로세스로 돌린다(PyMuPDF 메모리 누적 방지). 표는 문서 8개씩 나눠 만든다.
어느 단계가 실패하면 거기서 멈춘다. 검증 결과는 parsed/ 의 *.md 에 기록된다.
"""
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
if lib:
    run("그림 속 글자 OCR", P / "ocr_figures.py", root, lib)
run("스키마 검증", P / "validate_schema.py", root)
run("표 검증", P / "validate_tables.py", root)
run("통합 검증", P / "verify_all.py", root)
run("검수용 md", P / "export_review_md.py", root)
run("문서 번호 대조", P / "make_doc_ids.py", root)
run("최종본", P / "build_final.py", root)
print("전체 완료")
