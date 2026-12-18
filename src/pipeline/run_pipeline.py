"""파싱 → 파싱 검증 → 메타데이터 검증 → 청킹(기준·구조 기반) → 청킹 검증 → 이상 사례 추적 → 개선 이력 점검을 한 번에 돌린다.

사용(프로젝트 루트에서):
  python -I -X utf8 src/pipeline/run_pipeline.py                 # 저장된 파싱 결과를 읽고 검증·청킹·점검만 돈다(기본)
  python -I -X utf8 src/pipeline/run_pipeline.py --reparse [RapidOCR 폴더]   # 원본 HWP·PDF 전체 재추출부터(무겁다: 수십 분)
  python -I -X utf8 src/pipeline/run_pipeline.py --rebuild-metadata          # 메타데이터를 파싱 결과에서 다시 만든 뒤 검증
  python -I -X utf8 src/pipeline/run_pipeline.py --skip-chunking             # 청킹 단계를 건너뜀(파싱·메타데이터 검증만)
  python -I -X utf8 src/pipeline/run_pipeline.py --root <데이터 폴더>         # 코드 폴더와 데이터 폴더가 다를 때

실행 기록: improvement/runs/pipeline_run_<시각>.json 과 .md (단계별 입출력 경로, 시작·끝 시각, 건수, 오류 수, 결과).
단계가 실패하면 그 단계 이름과 원인 단계(파싱 / 메타데이터 / 청킹·청킹 검증 / 이상 추적 / 개선 이력)를 알리고 멈춘다.
각 단계는 이미 있는 실행 코드를 그대로 부른다(중복 구현 없음): 파싱 run_all.py·검증 코드, run_chunking.py.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]                  # <코드 폴더>/src
ap = argparse.ArgumentParser()
ap.add_argument("--root", default=str(CODE.parent), help="데이터 폴더(기본: 코드 폴더)")
ap.add_argument("--reparse", nargs="?", const="", default=None, metavar="RAPIDOCR_DIR", help="원본에서 전체 재추출(선택: RapidOCR 폴더)")
ap.add_argument("--rebuild-metadata", action="store_true")
ap.add_argument("--skip-chunking", action="store_true")
args = ap.parse_args()
ROOT = Path(args.root).resolve()
PARSE_DIR = CODE / "parsing" if (CODE / "parsing").exists() else CODE / "parsers"
FINAL = ROOT / "파싱_최종본" / "rfp_parsed_final.jsonl"
RUNS = ROOT / "improvement" / "runs"
RUNS.mkdir(parents=True, exist_ok=True)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "-"


def lines(p: Path) -> int:
    return sum(1 for _ in p.open(encoding="utf-8")) if p.exists() else 0


def run_py(script: Path, *a, logname: str) -> tuple[int, str]:
    """새 프로세스로 실행하고 출력을 logs/ 에 남긴다. -> (종료 코드, 마지막 줄들)"""
    logdir = ROOT / "logs"
    logdir.mkdir(exist_ok=True)
    log = logdir / f"pipeline_{logname}.log"
    with open(log, "w", encoding="utf-8") as lf:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), *map(str, a)], cwd=ROOT, stdout=lf, stderr=subprocess.STDOUT)
    tail = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-3:]
    return r.returncode, " / ".join(t.strip() for t in tail)


class Stage:
    def __init__(self, name, cause, inputs, outputs):
        self.name, self.cause, self.inputs, self.outputs = name, cause, inputs, outputs
        self.rec = {"stage": name, "cause_stage": cause, "inputs": [str(p.relative_to(ROOT)) for p in inputs],
                    "outputs": [str(p.relative_to(ROOT)) for p in outputs]}

    def __enter__(self):
        self.t = time.time()
        self.rec["start"] = time.strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{self.name}] 시작", flush=True)
        return self.rec

    def __exit__(self, et, ev, tb):
        self.rec["seconds"] = round(time.time() - self.t, 1)
        self.rec["end"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if et:
            self.rec.setdefault("errors", 1)
            self.rec["result"] = f"실패: {et.__name__}: {ev}"
        return False


def need(rec, code, tail, ok_msg="통과"):
    rec["return_code"] = code
    rec["errors"] = 0 if code == 0 else 1
    rec["result"] = ok_msg if code == 0 else f"실패(종료 코드 {code}): {tail}"
    rec["last_output"] = tail
    return code == 0


records, failed = [], None
started = time.strftime("%Y-%m-%d %H:%M:%S")


def execute(stage: Stage, body) -> bool:
    global failed
    with stage as rec:
        try:
            ok = body(rec)
        except Exception as e:      # 단계 코드가 예외로 끝난 경우도 단계 실패로 기록한다
            rec["errors"], rec["result"] = 1, f"실패: {type(e).__name__}: {e}"
            ok = False
    records.append(stage.rec)
    print(f"[{stage.name}] {stage.rec['result']} ({stage.rec['seconds']}초)", flush=True)
    if not ok:
        failed = stage
    return ok


def flow() -> bool:
    P = PARSE_DIR
    # 1. 파싱
    if args.reparse is not None:
        st = Stage("1 파싱(원본 전체 재추출)", "파싱", [ROOT / "원본", ROOT / "PDF"], [FINAL])
        ok = execute(st, lambda rec: need(rec, *run_py(P / "run_all.py", ROOT, *([args.reparse] if args.reparse else []), logname="reparse"), ok_msg="재추출 완료"))
    else:
        st = Stage("1 파싱(저장된 결과 읽기)", "파싱", [FINAL], [FINAL])

        def load(rec):
            n = lines(FINAL)
            rec.update(rows=n, sha256_16=sha(FINAL), errors=0 if n else 1, result=f"{n}쪽 읽음" if n else "파싱 최종본이 없거나 비어 있음")
            return n > 0
        ok = execute(st, load)
    if not ok:
        return False
    # 2. 파싱 검증
    for name, cause_out in (("validate_schema.py", "parsed/스키마검증.md"), ("validate_tables.py", "parsed/표검증.md"), ("verify_all.py", "parsed/검증보고서.md")):
        st = Stage(f"2 파싱 검증 {name}", "파싱", [FINAL], [ROOT / cause_out])
        if not execute(st, lambda rec, n=name: need(rec, *run_py(P / n, ROOT, logname=n[:-3]))):
            return False
    if (P / "test_parsed.py").exists():          # 회귀 시험(원문이 든 파일이라 저장소에는 없을 수 있다)
        st = Stage("2 파싱 회귀 시험 test_parsed.py", "파싱", [FINAL], [])
        if not execute(st, lambda rec: need(rec, *run_py(P / "test_parsed.py", ROOT, logname="test_parsed"))):
            return False
    # 3. 메타데이터
    meta_final = ROOT / "공유자료" / "최종" / "메타데이터_98건.csv"
    if args.rebuild_metadata:
        for n in ("build_metadata.py", "apply_team_decisions.py"):
            st = Stage(f"3 메타데이터 만들기 {n}", "메타데이터", [FINAL], [meta_final])
            if not execute(st, lambda rec, n=n: need(rec, *run_py(P / n, ROOT, logname=n[:-3]), ok_msg="완료")):
                return False
    for n in ("test_build_metadata.py", "audit_metadata.py"):
        if (P / n).exists():
            st = Stage(f"3 메타데이터 검증 {n}", "메타데이터", [meta_final], [])
            if not execute(st, lambda rec, n=n: need(rec, *run_py(P / n, ROOT, logname=n[:-3]))):
                return False
    # 4. 청킹(기준선 → 구조 기반) + 청킹 검증은 run_chunking.py 가 한 번에 한다
    if not args.skip_chunking:
        outs = [ROOT / "chunks" / "baseline_1000_200.jsonl", ROOT / "chunks" / "structure_chunks.jsonl"]
        st = Stage("4 청킹(기준선·구조 기반)과 청킹 검증 run_chunking.py", "청킹·청킹 검증", [FINAL], outs)

        def chunk(rec):
            ok = need(rec, *run_py(CODE / "chunking" / "run_chunking.py", logname="run_chunking"))
            rec["chunks"] = {p.name: lines(p) for p in outs}
            rec["sha256_16"] = {p.name: sha(p) for p in outs}
            return ok
        if not execute(st, chunk):
            return False
    # 5. 이상 사례 추적(원인 단계 분류)
    st = Stage("5 이상 사례 추적 trace_anomalies.py", "이상 추적", [ROOT / "chunks"], [ROOT / "improvement" / "anomaly_measures.json"])
    if not execute(st, lambda rec: need(rec, *run_py(CODE / "pipeline" / "trace_anomalies.py", ROOT, logname="trace_anomalies"))):
        return False
    # 6. 개선 이력 점검: 이력표의 '수정 후 실측값'이 지금 다시 잰 값과 같은지
    st = Stage("6 개선 이력 점검 check_history.py", "개선 이력", [ROOT / "improvement" / "improvement_log.csv"], [])
    return execute(st, lambda rec: need(rec, *run_py(CODE / "pipeline" / "check_history.py", ROOT, logname="check_history")))


ok = flow()
ended = time.strftime("%Y-%m-%d %H:%M:%S")
total_err = sum(r.get("errors", 0) for r in records)
summary = {"started": started, "ended": ended, "root": "<data root>", "options": {"reparse": args.reparse is not None, "rebuild_metadata": args.rebuild_metadata,
           "skip_chunking": args.skip_chunking}, "success": ok, "failed_stage": failed.name if failed else None,
           "failed_cause_stage": failed.cause if failed else None, "total_errors": total_err, "stages": records}
stamp = time.strftime("%Y%m%d_%H%M%S")
(RUNS / f"pipeline_run_{stamp}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
md = [f"# 파이프라인 실행 기록 {started} ~ {ended}", "",
      f"결과: {'성공' if ok else '실패 — 단계 ' + failed.name + ' (원인 단계: ' + failed.cause + ')'} · 단계 {len(records)}개 · 오류 {total_err}건", "",
      "| 단계 | 원인 단계 | 시작 | 초 | 건수 | 오류 | 결과 |", "|---|---|---|---|---|---|---|"]
for r in records:
    cnt = r.get("chunks") or ({"쪽": r["rows"]} if "rows" in r else "")
    md.append(f"| {r['stage']} | {r['cause_stage']} | {r['start'][11:]} | {r['seconds']} | {cnt} | {r.get('errors', 0)} | {str(r['result'])[:80]} |")
(RUNS / f"pipeline_run_{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("\n".join(md[:4]))
if not ok:
    print(f"\n실패한 단계: {failed.name}\n원인 단계: {failed.cause}\n자세한 출력: logs/pipeline_*.log", file=sys.stderr)
sys.exit(0 if ok else 1)
