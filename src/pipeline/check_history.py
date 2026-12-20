"""개선 이력표(improvement/improvement_log.csv)의 '수정 후 실측값'이 지금 다시 잰 값(improvement/anomaly_measures.json)과 같은지 점검한다.

사용(프로젝트 루트에서): python -I -X utf8 src/pipeline/check_history.py [루트]
이력표의 measure_key / expected_after 가 있는 줄만 본다. 이력표는 과거 개선 기록이라 고치지 않는다.
값이 다르면 그 어긋남에 맞는 변경 기록(improvement/baseline_revisions.csv)이 있어야 설명된 것으로 본다.
  변경 기록이 인정되려면: 오류 ID·지표명이 같고, 이전 값이 이력표 값과 같고, 현재 값이 지금 잰 값과 같고, 원인 칸이 비어 있지 않고,
  chunk_sha256·override_sha256·source_sha256 이 적혀 있으면 지금 구조 기반 청크 파일·표 경계 판정 파일(boundary_overrides.csv)·파싱 최종본의 해시(앞 16자)와 같아야 한다(또 바뀌면 낡은 기록이 된다).
종료 코드: 0 = 모두 일치하거나 어긋난 곳이 전부 승인(review_status 가 APPROVED 로 시작)된 변경 기록으로 설명됨
          1 = 설명 없는 어긋남이 있음(변경 기록 없음·값 불일치·원인 없음·청크 해시 불일치)
          3 = 어긋남은 전부 설명됐으나 팀 승인 전(PENDING 등). 통과로 보지 않는다.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
log = root / "improvement" / "improvement_log.csv"
rev_path = root / "improvement" / "baseline_revisions.csv"
measures = json.loads((root / "improvement" / "anomaly_measures.json").read_text(encoding="utf-8"))
rows = list(csv.DictReader(open(log, encoding="utf-8-sig", newline="")))
revs = list(csv.DictReader(open(rev_path, encoding="utf-8-sig", newline=""))) if rev_path.exists() else []
def h16(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else None


now = {"chunk_sha256": h16(root / "chunks" / "structure_chunks.jsonl"), "override_sha256": h16(root / "chunks" / "boundary_overrides.csv"),
       "source_sha256": h16(root / "파싱_최종본" / "rfp_parsed_final.jsonl")}

bad, explained, pending, checked = [], [], [], 0
for r in rows:
    key = r.get("measure_key", "").strip()
    if not key:
        continue
    checked += 1
    want = json.loads(r["expected_after"])
    got = measures.get(key, "<없음>")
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
sys.exit(1 if bad else (3 if pending else 0))
