"""개선 이력표(docs/pipeline/improvement_log.csv)의 '수정 후 실측값'이 지금 다시 잰 값(<데이터 폴더>/improvement/anomaly_measures.json)과 같은지 점검한다.

사용(프로젝트 루트에서): python -I -X utf8 src/pipelines/check_history.py [데이터 폴더] [--strict]
이력표의 measure_key / expected_after 가 있는 줄만 본다. 이력표는 과거 개선 기록이라 고치지 않는다.
값이 다르면 그 어긋남에 맞는 변경 기록(src/pipelines/baseline_revisions.csv)이 있어야 설명된 것으로 본다.
  변경 기록이 인정되려면: 오류 ID·지표명이 같고, 이전 값이 이력표 값과 같고, 현재 값이 지금 잰 값과 같고, 원인 칸이 비어 있지 않고,
  chunk_sha256·override_sha256·source_sha256 이 적혀 있으면 지금 파일의 해시(앞 16자)와 같아야 한다(또 바뀌면 낡은 기록이 된다).
종료 코드: 0 = 설명 없는 어긋남이 없음(팀 확인 전 기록은 경고로 알린다)
          1 = 설명 없는 어긋남이 있음(변경 기록 없음·값 불일치·원인 없음·해시 불일치)
          3 = --strict 를 줬고 팀 확인 전 기록이 있음
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

argv = [a for a in sys.argv[1:] if a != "--strict"]
strict = "--strict" in sys.argv                      # 팀 확인 전 기록도 실패(종료 코드 3)로 볼 때
root = Path(argv[0]).resolve() if argv else Path.cwd()
repo = Path(__file__).resolve().parents[2]
log = repo / "docs" / "pipeline" / "improvement_log.csv"
rev_path = repo / "src" / "pipelines" / "baseline_revisions.csv"
sys.path[:0] = [str(repo), str(repo / "src" / "chunking")]
from chunk_structure import find_override_file  # noqa: E402
from src.config import load_override_file  # noqa: E402


def unmeasurable(key: str) -> bool:
    """잴 때 필요한 파일이 이 데이터 폴더에 없는 값. 비교 기준(improvement/before/)이나 표 경계 읽기 결과가 있는 곳에서만 잰다."""
    if key == "chunk_files_identical_to_before":
        return not (root / "improvement" / "before" / "manifest_before.json").exists()
    if key.startswith("notice_") or key.endswith("_hwp_only"):      # HWP 원본과 견주는 값(HWP 참조 파일은 Windows 에서만 생긴다)
        return not (root / "parsed" / "hwp_reference.jsonl").exists()
    return key.startswith("boundary_") and not (root / "data" / "processed" / "chunk_boundary_reading_input.json").exists()

measures = json.loads((root / "improvement" / "anomaly_measures.json").read_text(encoding="utf-8"))
rows = list(csv.DictReader(open(log, encoding="utf-8-sig", newline="")))
revs = list(csv.DictReader(open(rev_path, encoding="utf-8-sig", newline=""))) if rev_path.exists() else []
def h16(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p and p.exists() else None


now = {"chunk_sha256": h16(root / "data" / "processed" / "structure_chunks.jsonl"), "override_sha256": h16(find_override_file(load_override_file())),   # 청커가 실제로 읽는 판정 파일
       "source_sha256": h16(root / "파싱_최종본" / "rfp_parsed_final.jsonl")}

bad, explained, pending, unmeasured, checked = [], [], [], [], 0
for r in rows:
    key = r.get("measure_key", "").strip()
    if not key:
        continue
    checked += 1
    want = json.loads(r["expected_after"])
    got = measures.get(key, "<없음>")
    if unmeasurable(key):
        unmeasured.append(f"{r['오류 ID']} {key}")
        continue
    if got == want:
        continue
    line = f"{r['오류 ID']} {key}: 이력표 {want} / 지금 잰 값 {got}"
    rec = [x for x in revs if x["issue_id"] == r["오류 ID"] and x["metric_name"] == key]
    ok = False
    if len(rec) == 1:
        x = rec[0]
        ok = (json.loads(x["previous_value"]) == want and json.loads(x["current_value"]) == got and bool(x["reason"].strip())
              and all(not (x.get(k) or "").strip() or x[k].strip() == now[k] for k in now))
    if not ok:
        bad.append(line)
    elif rec[0]["review_status"].strip().upper().startswith("APPROVED"):
        explained.append(line)
    else:
        pending.append(line + f" [변경 기록 있음, 검토 상태 {rec[0]['review_status']}]")
status = {}
for r in rows:
    status[r["상태"]] = status.get(r["상태"], 0) + 1
print(f"이력 {len(rows)}줄, 값 점검 {checked}개, 설명 없는 어긋남 {len(bad)}개, 승인된 변경 {len(explained)}개, 승인 대기 {len(pending)}개, 상태별 {status}")
for b in bad:
    print("  어긋남(설명 없음):", b)
for b in explained:
    print("  어긋남(승인된 변경):", b)
for b in pending:
    print("  어긋남(승인 대기):", b)
for b in unmeasured:
    print("  측정 못 함(필요한 파일 없음):", b)
if pending:
    print(f"경고: 팀 확인 전 변경 기록 {len(pending)}건(통과로 처리, --strict 면 종료 코드 3)")
sys.exit(1 if bad else (3 if pending and strict else 0))
