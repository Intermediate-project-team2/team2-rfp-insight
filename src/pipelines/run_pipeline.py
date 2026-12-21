"""파싱 → 파싱 검증 → 메타데이터 검증 → 청킹(기준·구조 기반) → 청킹 검증 → 이상 사례 추적 → 개선 이력 점검을 한 번에 돌린다.

사용(프로젝트 루트에서):
  python -I -X utf8 src/pipelines/run_pipeline.py                 # 저장된 파싱 결과를 읽고 검증·청킹·점검만 돈다(기본)
  python -I -X utf8 src/pipelines/run_pipeline.py --reparse [RapidOCR 폴더]   # 원본 HWP·PDF 전체 재추출부터(무겁다: 수십 분)
  python -I -X utf8 src/pipelines/run_pipeline.py --rebuild-metadata          # 메타데이터를 파싱 결과에서 다시 만든 뒤 검증
  python -I -X utf8 src/pipelines/run_pipeline.py --skip-chunking             # 청킹 단계와 청킹 결과에 기대는 단계(이상 추적·개선 이력)를 건너뜀
  python -I -X utf8 src/pipelines/run_pipeline.py --root <데이터 폴더>         # 코드 폴더와 데이터 폴더가 다를 때

실행 목적(--mode, 기본 reproduce = 위 기본 동작 그대로):
  reproduce  저장된 파싱 결과로 확정 산출물을 다시 만든다. 개선 이력표의 건수·값 고정 대조(check_history)까지 한다.
  validate   저장된 파싱 결과에 스키마·표·품질·참조 검증과 청킹만 한다. 고정 건수·해시 대조(check_history)는 하지 않는다.
  full       원본 PDF·HWP부터 전부 다시 만든다(--ocr-lib 로 OCR 폴더 지정). --reparse·--rebuild-metadata 를 함께 켠다
             (--reparse 를 따로 줘도 메타데이터 재생성은 켜진다). check_history 는 하지 않고, 원본 폴더·파일 수와 원본 무결성(전후 해시)을 확인한다.
필수 단계가 하나라도 실패하면 종료 코드 1이다. 필수 검증 스크립트나 단계 산출물 파일이 없으면 '건너뜀'이 아니라 실패다.
저장소에 없는 선택 검증(원문이 든 파일이라 공개 저장소에는 두지 않는 test_parsed.py·test_build_metadata.py·audit_metadata.py)은 SKIPPED 로 기록에 남기고 실패로 세지 않는다.

실행 기록: improvement/runs/pipeline_run_<시각>_<모드>.json 과 .md (단계별 입출력 경로, 시작·끝 시각, 건수, 오류 수, 상태 PASS/FAIL/SKIPPED, 결과).
하위 프로그램 출력은 logs/pipeline_<시각>_<모드>_<이름>.log 에 전부 남기고, 기록에는 마지막 3줄만(줄당 100자, 경로는 가림) 싣는다.
단계가 실패하면 그 단계 이름과 원인 단계(파싱 / 메타데이터 / 청킹·청킹 검증 / 이상 추적 / 개선 이력)를 알리고 멈춘다.
각 단계는 이미 있는 실행 코드를 그대로 부른다(중복 구현 없음): 파싱 run_all.py·검증 코드, run_chunking.py, trace_anomalies.py, check_history.py.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]                  # <코드 폴더>/src
PARSE_DIR = CODE / "parsing" if (CODE / "parsing").exists() else CODE / "parsers"
ROOT = FINAL = RUNS = None
args = None
STAMP = ""
records, failed = [], None


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="파싱·청킹·검증 파이프라인(자세한 설명은 이 파일 맨 위)")
    ap.add_argument("--root", default=str(CODE.parent), help="데이터 폴더(기본: 코드 폴더)")
    ap.add_argument("--reparse", nargs="?", const="", default=None, metavar="RAPIDOCR_DIR", help="원본에서 전체 재추출(선택: RapidOCR 폴더)")
    ap.add_argument("--rebuild-metadata", action="store_true")
    ap.add_argument("--skip-chunking", action="store_true")
    ap.add_argument("--mode", choices=("reproduce", "validate", "full"), default="reproduce", help="실행 목적(기본 reproduce)")
    ap.add_argument("--ocr-lib", default="", help="--mode full 에서 쓸 RapidOCR 라이브러리 폴더")
    a = ap.parse_args(argv)
    if a.mode == "full":
        a.reparse = a.reparse or a.ocr_lib          # --reparse 로 준 OCR 폴더가 있으면 그것, 없으면 --ocr-lib. 둘 다 없으면 "" (OCR 폴더 없이)
        a.rebuild_metadata = True                   # full 은 어떤 조합이어도 메타데이터를 다시 만든다
    return a


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "-"


def lines(p: Path) -> int:
    return sum(1 for _ in p.open(encoding="utf-8")) if p.exists() else 0


def tree_sha(paths, suffixes=None) -> str:
    """파일 이름·크기·내용 해시를 합친 디렉터리 해시(앞 16자). 원본 무결성과 코드 버전 기록에 쓴다."""
    h = hashlib.sha256()
    for base in paths:
        for f in sorted(x for x in base.rglob("*") if x.is_file() and "__pycache__" not in x.parts and (suffixes is None or x.suffix in suffixes)):
            h.update(f.relative_to(base).as_posix().encode("utf-8"))
            h.update(f.read_bytes().replace(b"\r\n", b"\n") if suffixes else f.read_bytes())
    return h.hexdigest()[:16]


def safe_tail(text: str, n: int = 3, width: int = 100) -> str:
    """실행 기록에 싣는 하위 프로그램 출력: 마지막 n줄, 줄당 width 자, 경로는 가린다(본문 인용이 기록에 실리는 것을 줄인다)."""
    for raw, mask in ((str(ROOT), "<data root>"), (str(ROOT).replace("\\", "/"), "<data root>"), (str(CODE), "<code>"), (str(CODE).replace("\\", "/"), "<code>"),
                      (str(Path.home()), "<home>"), (str(Path.home()).replace("\\", "/"), "<home>")):
        text = text.replace(raw, mask)
    return " / ".join(t.strip()[:width] for t in text.strip().splitlines()[-n:])


def run_py(script: Path, *a, logname: str) -> tuple[int, str]:
    """새 프로세스로 실행하고 출력을 logs/ 에 남긴다. -> (종료 코드, 마지막 줄들)"""
    logdir = ROOT / "logs"
    logdir.mkdir(exist_ok=True)
    log = logdir / f"pipeline_{STAMP}_{args.mode}_{logname}.log"
    with open(log, "w", encoding="utf-8") as lf:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(script), *map(str, a)], cwd=ROOT, stdout=lf, stderr=subprocess.STDOUT)
    return r.returncode, safe_tail(log.read_text(encoding="utf-8", errors="replace"))


class Stage:
    def __init__(self, name, cause, inputs, outputs):
        self.name, self.cause, self.inputs, self.outputs = name, cause, inputs, outputs
        rel = lambda p: str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name
        self.rec = {"stage": name, "cause_stage": cause, "inputs": [rel(p) for p in inputs], "outputs": [rel(p) for p in outputs]}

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
            self.rec["result"] = f"실패: {et.__name__}: {safe_tail(str(ev), 1)}"
        return False


def need(rec, code, tail, ok_msg="통과", stage=None):
    """하위 프로그램 결과를 기록한다. 종료 코드가 0이어도 기대한 산출물 파일이 없거나 이번 실행에서 갱신되지 않았으면 실패다."""
    problems = []
    if code != 0:
        problems.append(f"종료 코드 {code}")
    if code == 0 and stage is not None:
        gone = [p.name for p in stage.outputs if not p.exists() or p.stat().st_size == 0]
        stale = [p.name for p in stage.outputs if p.exists() and p.stat().st_size and p.stat().st_mtime < stage.t - 2]
        if gone:
            problems.append("산출물 없음 또는 빈 파일: " + ", ".join(gone))
        if stale:
            problems.append("산출물이 이번 실행에서 갱신되지 않음: " + ", ".join(stale))
    rec["return_code"] = code
    rec["errors"] = 1 if problems else 0
    rec["status"] = "FAIL" if problems else "PASS"
    rec["result"] = ok_msg if not problems else f"실패({'; '.join(problems)}): {tail}"
    rec["last_output"] = tail
    return not problems


def execute(stage: Stage, body) -> bool:
    global failed
    with stage as rec:
        try:
            ok = body(rec)
        except Exception as e:      # 단계 코드가 예외로 끝난 경우도 단계 실패로 기록한다
            rec["errors"], rec["result"] = 1, f"실패: {type(e).__name__}: {safe_tail(str(e), 1)}"
            ok = False
    stage.rec.setdefault("status", "PASS" if ok else "FAIL")
    records.append(stage.rec)
    print(f"[{stage.name}] {stage.rec['result']} ({stage.rec['seconds']}초)", flush=True)
    if not ok:
        failed = stage
    return ok


def skipped(name, cause, why, optional=False):
    """건너뛴 단계를 기록에 남긴다(오류로 세지 않는다). 필수 파일이 없어서 건너뛰는 일은 만들지 않는다(그 경우는 실패)."""
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    records.append({"stage": name, "cause_stage": cause, "inputs": [], "outputs": [], "start": now, "end": now, "seconds": 0.0, "errors": 0,
                    "status": "SKIPPED", "optional": optional, "result": f"SKIPPED: {why}"})
    print(f"[{name}] SKIPPED: {why}", flush=True)


def script_stage(name, cause, script, inputs, outputs, logname, *a, ok_msg="통과", optional=False):
    """검증·생성 스크립트 한 단계. 필수 스크립트가 없으면 실패(optional=True 인 것만 SKIPPED 로 남기고 넘어간다)."""
    if not script.exists():
        if optional:
            skipped(name, cause, f"{script.name} 이 이 저장소에 없음(원문이 든 선택 검증)", optional=True)
            return True
        st = Stage(name, cause, inputs, outputs)
        return execute(st, lambda rec: (rec.update(errors=1, status="FAIL", result=f"실패: 필수 스크립트 없음: {script.name}"), False)[1])
    st = Stage(name, cause, inputs, outputs)
    return execute(st, lambda rec: need(rec, *run_py(script, *a, logname=logname), ok_msg=ok_msg, stage=st))


def check_full_inputs(rec):
    """full 모드: 원본 PDF·HWP 폴더가 있고 파일이 들어 있는지 확인한다(폴더만 있고 비어 있어도 실패)."""
    counts, problems = {}, []
    for d, exts in (("PDF", {".pdf"}), ("원본", {".hwp", ".hwpx"})):
        folder = ROOT / d
        if not folder.is_dir():
            problems.append(f"{d} 폴더 없음")
            continue
        counts[d] = sum(1 for f in folder.rglob("*") if f.is_file() and f.suffix.lower() in exts)
        if counts[d] == 0:
            problems.append(f"{d} 폴더에 {'/'.join(sorted(exts))} 파일이 없음")
    rec["input_counts"] = {("PDF 파일" if k == "PDF" else "HWP 파일"): v for k, v in counts.items()}
    rec["errors"], rec["status"] = (1, "FAIL") if problems else (0, "PASS")
    rec["result"] = ("실패: " + "; ".join(problems)) if problems else f"PDF {counts['PDF']}개, HWP {counts['원본']}개 확인"
    return not problems


def flow() -> bool:
    P = PARSE_DIR
    meta_final = ROOT / "공유자료" / "최종" / "메타데이터_98건.csv"
    if args.mode == "full":
        if not execute(Stage("0 원본 입력 확인(PDF·HWP 폴더와 파일 수)", "원본", [ROOT / "PDF", ROOT / "원본"], []), check_full_inputs):
            return False
    # 1. 파싱
    if args.reparse is not None:
        st = Stage("1 파싱(원본 전체 재추출)", "파싱", [ROOT / "원본", ROOT / "PDF"], [FINAL, ROOT / "파싱_최종본" / "tables.jsonl"])
        ok = execute(st, lambda rec: need(rec, *run_py(P / "run_all.py", ROOT, *([args.reparse] if args.reparse else []), logname="reparse"), ok_msg="재추출 완료", stage=st))
    else:
        st = Stage("1 파싱(저장된 결과 읽기)", "파싱", [FINAL], [FINAL])

        def load(rec):
            n = lines(FINAL)
            rec.update(rows=n, sha256_16=sha(FINAL), errors=0 if n else 1, result=f"{n}쪽 읽음" if n else "파싱 최종본이 없거나 비어 있음")
            return n > 0
        ok = execute(st, load)
    if not ok:
        return False
    # 2. 파싱 검증(필수)
    parsed = [ROOT / "parsed" / n for n in ("pages.jsonl", "pages_clean.jsonl", "tables.jsonl")]
    if not execute(Stage("2 파싱 검증 입력 확인(parsed/ 와 최종본 대조)", "파싱", parsed + [ROOT / "PDF", FINAL], []), check_parsed):
        return False
    for name, cause_out in (("validate_schema.py", "parsed/스키마검증.md"), ("validate_tables.py", "parsed/표검증.md"), ("verify_all.py", "parsed/검증보고서.md")):
        if not script_stage(f"2 파싱 검증 {name}", "파싱", P / name, parsed, [ROOT / cause_out], name[:-3], ROOT):
            return False
    if not script_stage("2 파싱 회귀 시험 test_parsed.py", "파싱", P / "test_parsed.py", [FINAL], [], "test_parsed", ROOT, optional=True):
        return False
    # 3. 메타데이터
    if args.rebuild_metadata:
        for n, out in (("build_metadata.py", ROOT / "공유자료" / "메타데이터_100건.csv"), ("apply_team_decisions.py", meta_final)):
            if not script_stage(f"3 메타데이터 만들기 {n}", "메타데이터", P / n, [FINAL], [out], n[:-3], ROOT, ok_msg="완료"):
                return False
    for n in ("test_build_metadata.py", "audit_metadata.py"):
        if not script_stage(f"3 메타데이터 검증 {n}", "메타데이터", P / n, [meta_final], [], n[:-3], ROOT, optional=True):
            return False
    # 4. 청킹(기준선 → 구조 기반) + 청킹 검증은 run_chunking.py 가 한 번에 한다
    if args.skip_chunking:
        for nm, cause in (("4 청킹(기준선·구조 기반)과 청킹 검증", "청킹·청킹 검증"), ("5 이상 사례 추적", "이상 추적"), ("6 개선 이력 점검", "개선 이력")):
            skipped(nm, cause, "--skip-chunking: 청킹 결과에 기대는 단계라 건너뜀")
        return True
    outs = [ROOT / "data" / "processed" / "baseline_1000_200.jsonl", ROOT / "data" / "processed" / "structure_chunks.jsonl"]
    st = Stage("4 청킹(기준선·구조 기반)과 청킹 검증 run_chunking.py", "청킹·청킹 검증", [FINAL], outs + [ROOT / "data" / "processed" / "chunk_validation.md"])

    def chunk(rec):
        ok = need(rec, *run_py(CODE / "chunking" / "run_chunking.py", ROOT, logname="run_chunking"), stage=st)
        rec["chunks"] = {p.name: lines(p) for p in outs}
        rec["sha256_16"] = {p.name: sha(p) for p in outs}
        return ok
    if not execute(st, chunk):
        return False
    # 5. 이상 사례 추적(원인 단계 분류)
    if not script_stage("5 이상 사례 추적 trace_anomalies.py", "이상 추적", CODE / "pipelines" / "trace_anomalies.py", [ROOT / "data" / "processed"], [ROOT / "improvement" / "anomaly_measures.json"], "trace_anomalies", ROOT):
        return False
    # 6. 개선 이력 점검: 이력표의 '수정 후 실측값'이 지금 다시 잰 값과 같은지(건수·값 고정 대조라 reproduce 에서만 한다)
    if args.mode != "reproduce":
        skipped("6 개선 이력 점검 check_history.py", "개선 이력", f"--mode {args.mode}: 고정 건수·값 대조는 reproduce 에서만 함")
        return True
    return script_stage("6 개선 이력 점검 check_history.py", "개선 이력", CODE / "pipelines" / "check_history.py", [CODE.parent / "docs" / "pipeline" / "improvement_log.csv"], [], "check_history", ROOT)


def override_sha():
    sys.path[:0] = [str(CODE.parent), str(CODE / "chunking")]
    from chunk_structure import find_override_file
    from src.config import load_override_file
    try:
        path = find_override_file(load_override_file())
    except FileNotFoundError:      # 지정한 파일이 없어 실패한 실행도 기록은 남긴다
        return None
    return sha(path) if path else None


def table_key(t):
    return hash(json.dumps([t.get(k) for k in ("bbox", "n_rows", "n_cols", "html")], ensure_ascii=False))


def check_parsed(rec):
    """2단계 검증은 parsed/ 의 중간 파일과 PDF 를 읽는다. 없으면 알려 주고, 청커가 쓰는 최종본과 내용이 다르면 실패한다."""
    final_dir = ROOT / "파싱_최종본"
    missing = [n for n in ("parsed/pages.jsonl", "parsed/pages_clean.jsonl", "parsed/tables.jsonl", "PDF") if not (ROOT / n).exists()]

    def each(path):
        with open(path, encoding="utf-8") as f:
            yield from map(json.loads, f)

    problems = [f"입력 없음: {', '.join(missing)}"] if missing else []
    if not missing:
        pages, tables = {}, {}
        for r in each(final_dir / "rfp_parsed_final.jsonl"):
            pages[r["doc"], r["page"]] = hash(r["text"])
            tables.update({t["table_id"]: table_key(t) for t in r["tables"]})
        if pages != {(r["doc"], r["page"]): hash(r["text"]) for r in each(ROOT / "parsed" / "pages_clean.jsonl")}:
            problems.append("parsed/pages_clean.jsonl 의 쪽·본문이 파싱 최종본과 다름")
        if tables != {"R" + t["table_id"]: table_key(t) for t in each(ROOT / "parsed" / "tables.jsonl")}:
            problems.append("parsed/tables.jsonl 의 표가 파싱 최종본과 다름")
    rec["errors"], rec["status"] = (len(problems), "FAIL") if problems else (0, "PASS")
    rec["result"] = ("실패: " + "; ".join(problems)) if problems else "parsed/ 가 파싱 최종본과 같음"
    return not problems


def write_records(started, ended, ok, integrity):
    total_err = sum(r.get("errors", 0) for r in records)
    summary = {"started": started, "ended": ended, "root": "<data root>",
               "options": {"reparse": args.reparse is not None, "rebuild_metadata": args.rebuild_metadata, "skip_chunking": args.skip_chunking,
                           "mode": args.mode, "ocr_lib_given": bool(args.ocr_lib or args.reparse)},
               "mode": args.mode, "code_sha256_16": tree_sha([CODE], {".py"}), "raw_integrity": integrity,
               "output_sha256_16": {n: sha(ROOT / n) for n in ("파싱_최종본/rfp_parsed_final.jsonl", "파싱_최종본/tables.jsonl", "data/processed/baseline_1000_200.jsonl",
                                                              "data/processed/structure_chunks.jsonl")}
                                | {"data/processed/boundary_overrides.csv": override_sha()},   # 청커가 실제로 읽는 판정 파일
               "metadata_sha256_16": {n: sha(ROOT / n) for n in ("공유자료/최종/메타데이터_98건.csv",)},
               "success": ok, "failed_stage": failed.name if failed else None, "failed_cause_stage": failed.cause if failed else None,
               "total_errors": total_err, "stages": records}
    base = f"pipeline_run_{STAMP}_{args.mode}"
    n = 1
    while (RUNS / f"{base}.json").exists() or (RUNS / f"{base}.md").exists():      # 같은 초에 두 번 돌려도 덮어쓰지 않는다
        n += 1
        base = f"pipeline_run_{STAMP}_{args.mode}_{n}"
    (RUNS / f"{base}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 파이프라인 실행 기록 {started} ~ {ended} (모드 {args.mode})", "",
          f"결과: {'성공' if ok else '실패 — 단계 ' + failed.name + ' (원인 단계: ' + failed.cause + ')'} · 단계 {len(records)}개 · 오류 {total_err}건", "",
          "| 단계 | 원인 단계 | 시작 | 초 | 건수 | 상태 | 오류 | 결과 |", "|---|---|---|---|---|---|---|---|"]
    for r in records:
        cnt = r.get("chunks") or ({"쪽": r["rows"]} if "rows" in r else r.get("input_counts", ""))
        md.append(f"| {r['stage']} | {r['cause_stage']} | {r['start'][11:]} | {r['seconds']} | {cnt} | {r.get('status', '')} | {r.get('errors', 0)} | {str(r['result'])[:80]} |")
    (RUNS / f"{base}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:4]))


def main(argv=None) -> int:
    global args, ROOT, FINAL, RUNS, STAMP, records, failed
    args = parse_args(argv)
    ROOT = Path(args.root).resolve()
    FINAL = ROOT / "파싱_최종본" / "rfp_parsed_final.jsonl"
    RUNS = ROOT / "improvement" / "runs"
    RUNS.mkdir(parents=True, exist_ok=True)
    STAMP = time.strftime("%Y%m%d_%H%M%S")
    records, failed = [], None
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    raw_dirs = [ROOT / d for d in ("PDF", "원본") if (ROOT / d).exists()]
    raw_before = tree_sha(raw_dirs) if args.mode == "full" else None
    ok = flow()
    integrity = None
    if raw_before is not None:               # 원본 PDF·HWP가 실행 전후로 같은지(쓰기 방지가 아니라 사후 확인)
        raw_after = tree_sha(raw_dirs)
        integrity = {"before": raw_before, "after": raw_after, "unchanged": raw_before == raw_after}
        print("원본 PDF·HWP 무결성(전후 해시):", "같음" if integrity["unchanged"] else "바뀜!", flush=True)
        if not integrity["unchanged"]:
            ok = False
            if failed is None:
                failed = Stage("원본 무결성(전후 해시)", "원본", [], [])
    if not ok and failed is None:           # 실패인데 실패 단계가 정해지지 않은 경우에도 기록이 만들어지게 한다
        failed = Stage("알 수 없는 단계", "알 수 없음", [], [])
    write_records(started, time.strftime("%Y-%m-%d %H:%M:%S"), ok, integrity)
    if not ok:
        print(f"\n실패한 단계: {failed.name}\n원인 단계: {failed.cause}\n자세한 출력: logs/pipeline_*.log", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
