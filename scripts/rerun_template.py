"""제출 패키지 안에서 작업 폴더를 만들어 파이프라인(과 노트북)을 다시 실행한다. (build_submission.py 가 이 파일을 pipeline/code/rerun.py 로 복사한다)

사용(패키지 폴더 어디서든):
  python -I -X utf8 pipeline/code/rerun.py --data-root <원문이 든 데이터 폴더> [--work <작업 폴더>] [--notebooks] [--skip-chunking]
- manifest.json 의 origin(원본 경로)대로 파일을 작업 폴더에 놓아 코드·노트북이 기대하는 폴더 구조(src/, docs/, notebooks/, data/raw)를 만든다.
- data/raw 는 데이터 폴더를 가리키는 연결(Windows 는 junction)이다. 데이터 폴더의 파일은 고치지 않는다(파이프라인은 improvement/·logs/·chunks/ 를 만든다).
- 노트북은 읽기 전용이다. --notebooks 는 작업 폴더의 노트북을 실행해 오류 수를 센다(jupyter 필요).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--data-root", required=True)
ap.add_argument("--work", default=str(PKG.parent / "rerun_work"))
ap.add_argument("--notebooks", action="store_true")
ap.add_argument("--skip-chunking", action="store_true")
a = ap.parse_args()
work, data = Path(a.work).resolve(), Path(a.data_root).resolve()
manifest = json.loads((PKG / "manifest.json").read_text(encoding="utf-8"))
for e in manifest["files"]:
    if e.get("origin"):
        dst = work / e["origin"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PKG / e["path"], dst)
link = work / "data" / "raw"
link.parent.mkdir(parents=True, exist_ok=True)
if not link.exists():
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(data)], check=True, stdout=subprocess.DEVNULL)
    else:
        os.symlink(data, link, target_is_directory=True)
print("작업 폴더:", work)
cmd = [sys.executable, "-I", "-X", "utf8", str(work / "src/pipeline/run_pipeline.py"), "--root", str(data)] + (["--skip-chunking"] if a.skip_chunking else [])
rc = subprocess.run(cmd, cwd=work).returncode
print("파이프라인 종료 코드:", rc)
if a.notebooks:
    errors = 0
    for nb in sorted((work / "notebooks").glob("*.ipynb")):
        r = subprocess.run([sys.executable, "-m", "jupyter", "nbconvert", "--to", "notebook", "--execute", "--output", nb.stem + "_executed.ipynb",
                            "--ExecutePreprocessor.timeout=900", str(nb)], cwd=nb.parent, capture_output=True, text=True, encoding="utf-8")
        n = 0
        out = nb.parent / (nb.stem + "_executed.ipynb")
        if out.exists():
            n = sum(1 for c in json.loads(out.read_text(encoding="utf-8"))["cells"] if c["cell_type"] == "code" for o in c.get("outputs", []) if o["output_type"] == "error")
        print(f"노트북 {nb.name}: 종료 코드 {r.returncode}, 오류 출력 {n}개")
        errors += (r.returncode != 0) + n
    print("노트북 오류 합계:", errors)
    rc = rc or int(errors > 0)
sys.exit(rc)
