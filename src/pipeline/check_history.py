"""개선 이력표(improvement/improvement_log.csv)의 '수정 후 실측값'이 지금 다시 잰 값(improvement/anomaly_measures.json)과 같은지 점검한다.

사용(프로젝트 루트에서): python -I -X utf8 src/pipeline/check_history.py [루트]
이력표의 measure_key / expected_after 가 있는 줄만 본다. 다르면 어느 오류 ID 가 어긋났는지 적고 종료 코드 1 로 끝난다.
해결하지 못한 줄(상태가 '미해결'·'판단 불가')도 값이 그대로인지 같은 방법으로 본다. 값이 바뀌었는데 이력표가 그대로이면 걸린다.
"""
import csv
import json
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
log = root / "improvement" / "improvement_log.csv"
measures = json.loads((root / "improvement" / "anomaly_measures.json").read_text(encoding="utf-8"))
rows = list(csv.DictReader(open(log, encoding="utf-8-sig", newline="")))
bad, checked = [], 0
for r in rows:
    key = r.get("measure_key", "").strip()
    if not key:
        continue
    checked += 1
    want = json.loads(r["expected_after"])
    got = measures.get(key, "<없음>")
    if got != want:
        bad.append(f"{r['오류 ID']} {key}: 이력표 {want} / 지금 잰 값 {got}")
status = {}
for r in rows:
    status[r["상태"]] = status.get(r["상태"], 0) + 1
print(f"이력 {len(rows)}줄, 값 점검 {checked}개, 어긋남 {len(bad)}개, 상태별 {status}")
for b in bad:
    print("  어긋남:", b)
sys.exit(1 if bad else 0)
