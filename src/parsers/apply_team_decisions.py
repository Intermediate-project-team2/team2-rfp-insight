"""팀 결정(2026-12-16 노션 토론)을 메타데이터 공유본에 반영한다.

사용: python -I -X utf8 src/parsers/apply_team_decisions.py <프로젝트 루트>
- 입력: 공유자료/메타데이터_100건.csv (build_metadata.py 결과, 고치지 않는다)
- 출력: 공유자료/최종/메타데이터_98건.csv, .xlsx
- 결정: doc_id 는 R023 형식 / 같은 문서(006=075, 017=098)는 한 줄로 합침 / 사업기간은 일 단위
- 기간 환산: 1개월=30일, 1년=365일 (원문 표현은 duration_text 에 그대로 남는다)
"""
import csv
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

DUPLICATES = {"075": "006", "098": "017"}   # 없앨 번호 -> 남길 번호 (공백 뺀 본문이 같음)
DAYS = {"일": 1, "개월": 30, "년": 365}
INTS = {"budget_krw", "budget_page", "duration_days", "duration_page", "deadline_page", "g2b_budget_krw"}

root = Path(sys.argv[1])
src = list(csv.DictReader(open(root / "공유자료/메타데이터_100건.csv", encoding="utf-8-sig", newline="")))
by_id = {r["doc_id"]: r for r in src}

cols = []
for c in src[0]:
    if c in ("duration_unit", "deadline_time"):   # deadline_time 은 bid_deadline 에 시각이 있어 중복
        continue
    cols.append("duration_days" if c == "duration_value" else c)
    if c == "doc_id":
        cols += ["duplicate_doc_ids", "duplicate_file_names"]

rows, differences = [], []
for r in src:
    did = r["doc_id"]
    if did in DUPLICATES:
        continue
    value, unit = r["duration_value"], r["duration_unit"]
    out = {c: r.get(c, "") for c in cols}
    out["duration_days"] = int(value) * DAYS[unit] if value else ""
    out["doc_id"] = f"R{did}"
    for gone, keep in DUPLICATES.items():
        if keep != did:
            continue
        other = by_id[gone]
        out["duplicate_doc_ids"] = f"R{gone}"
        out["duplicate_file_names"] = other["file_name"]
        for c in r:
            if c not in ("doc_id", "file_name") and r[c] != other[c]:
                differences.append((did, gone, c, r[c][:50], other[c][:50]))
                if not r[c] and c in out:
                    out[c] = other[c]
        # 006 의 사업명 "(2차)"는 본문에 없고, 본문 표현은 075 쪽이다 (문서 기준)
        if did == "006":
            out["project_name"] = other["project_name"]
    rows.append(out)

dest = root / "공유자료/최종"
dest.mkdir(parents=True, exist_ok=True)


def save(name, header, data):
    with open(dest / f"{name}.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(data)
    wb = Workbook()
    ws = wb.active
    ws.title = name
    ws.append(header)
    for r in data:
        ws.append([int(r[c]) if c in INTS and str(r[c]).isdigit() else r[c] for c in header])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        ws.column_dimensions[cell.column_letter].width = 18
    for line in ws.iter_rows(min_row=2):
        for cell in line:
            cell.alignment = Alignment(vertical="top")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(dest / f"{name}.xlsx")


# 문서 100개 전부: 합친 줄은 그대로 쓰고, 합쳐서 빠졌던 문서는 자기 값으로 되살린다
cols_all = [c for c in cols if c not in ("duplicate_doc_ids", "duplicate_file_names")]
cols_all.insert(1, "duplicate_of")
kept = {r["doc_id"]: r for r in rows}
all_rows = []
for r in src:
    did = r["doc_id"]
    if did in DUPLICATES:
        value, unit = r["duration_value"], r["duration_unit"]
        out = {c: r.get(c, "") for c in cols_all}
        out["duration_days"] = int(value) * DAYS[unit] if value else ""
        out["doc_id"] = f"R{did}"
        out["duplicate_of"] = f"R{DUPLICATES[did]}"
    else:
        out = {c: kept[f"R{did}"].get(c, "") for c in cols_all}
    all_rows.append(out)

save("메타데이터_98건", cols, rows)
save("메타데이터_100건", cols_all, all_rows)
print(f"전체 {len(all_rows)}행 / doc_id 중복 {len(all_rows) - len({r['doc_id'] for r in all_rows})}")

print(f"행 {len(rows)} / 열 {len(cols)} / 기간(일) 채움 {sum(1 for r in rows if r['duration_days'] != '')}")
print(f"doc_id 중복 {len(rows) - len({r['doc_id'] for r in rows})}")
print(f"합친 문서끼리 다른 값 {len(differences)}")
for d in differences:
    print("  ", *d, sep=" | ")
