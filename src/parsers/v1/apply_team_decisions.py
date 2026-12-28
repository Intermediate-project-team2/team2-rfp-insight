"""팀 결정(2026-12-16 노션 토론)을 메타데이터 공유본에 반영한다.

사용: python -I -X utf8 src/parsers/v1/apply_team_decisions.py <데이터 폴더> [최종본 폴더]
- 최종본 폴더를 주면 그 폴더의 초안을 읽고 그 폴더에 쓴다(build_final.py 와 같은 인자). 생략하면 기준
- 입력: data/parsed/metadata_draft.csv (build_metadata.py 결과, 고치지 않는다)
- 출력: data/parsed/final/metadata_98.csv, metadata_100.csv 와 같은 내용의 .xlsx
- 결정: doc_id 는 R023 형식 / 같은 문서(006=075, 017=098)는 한 줄로 합침 / 사업기간은 일 단위
- 기간 환산: 1개월=30일, 1년=365일 (원문 표현은 duration_text 에 그대로 남는다)
"""
import csv
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402
from build_final import DUPLICATES  # noqa: E402    없앨 번호 -> 남길 번호. 최종본(build_final)과 같은 목록을 쓴다

DAYS = {"일": 1, "개월": 30, "년": 365}
INTS = {"budget_krw", "budget_page", "duration_days", "duration_page", "deadline_page", "g2b_budget_krw"}
MERGED_ONLY = ("duplicate_doc_ids", "duplicate_file_names")   # 합친 98건에만 있는 열


def columns(first: dict) -> list:
    """공유본의 열 이름. 기간 값·단위 두 열을 일 단위 한 열로 바꾸고, doc_id 뒤에 합친 문서 열을 넣는다."""
    cols = []
    for c in first:
        if c in ("duration_unit", "deadline_time"):   # deadline_time 은 bid_deadline 에 시각이 있어 중복
            continue
        cols.append("duration_days" if c == "duration_value" else c)
        if c == "doc_id":
            cols += list(MERGED_ONLY)
    return cols


def days(r: dict):
    """사업기간을 일 단위로. 값이 없으면 빈 글."""
    value, unit = r["duration_value"], r["duration_unit"]
    return int(value) * DAYS[unit] if value else ""


def merged_rows(src: list, cols: list) -> tuple[list, list]:
    """같은 문서를 한 줄로 합친 행. (행, 합친 문서끼리 달랐던 값의 기록) 을 돌려준다."""
    by_id = {r["doc_id"]: r for r in src}
    rows, differences = [], []
    for r in src:
        did = r["doc_id"]
        if did in DUPLICATES:
            continue
        out = {c: r.get(c, "") for c in cols}
        out["duration_days"] = days(r)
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
    return rows, differences


def all_rows(src: list, rows: list, cols: list) -> tuple[list, list]:
    """문서 100개 전부: 합친 줄은 그대로 쓰고, 합쳐서 빠졌던 문서는 자기 값으로 되살린다. (열 이름, 행) 을 돌려준다."""
    cols_all = [c for c in cols if c not in MERGED_ONLY]
    cols_all.insert(1, "duplicate_of")
    kept = {r["doc_id"]: r for r in rows}
    out_rows = []
    for r in src:
        did = r["doc_id"]
        if did in DUPLICATES:
            out = {c: r.get(c, "") for c in cols_all}
            out["duration_days"] = days(r)
            out["doc_id"] = f"R{did}"
            out["duplicate_of"] = f"R{DUPLICATES[did]}"
        else:
            out = {c: kept[f"R{did}"].get(c, "") for c in cols_all}
        out_rows.append(out)
    return cols_all, out_rows


def save(dest: Path, name: str, header: list, data: list) -> None:
    """같은 내용을 CSV 와 엑셀로 쓴다."""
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


def main(root: Path, final: Path | None = None) -> None:
    with open(P.metadata_draft(root, final), encoding="utf-8-sig", newline="") as f:
        src = list(csv.DictReader(f))
    cols = columns(src[0])
    rows, differences = merged_rows(src, cols)
    dest = root / (final or P.FINAL)
    dest.mkdir(parents=True, exist_ok=True)
    cols_all, everything = all_rows(src, rows, cols)
    save(dest, Path(P.FINAL_METADATA).stem, cols, rows)
    save(dest, Path(P.FINAL_METADATA_ALL).stem, cols_all, everything)
    print(f"전체 {len(everything)}행 / doc_id 중복 {len(everything) - len({r['doc_id'] for r in everything})}")

    print(f"행 {len(rows)} / 열 {len(cols)} / 기간(일) 채움 {sum(1 for r in rows if r['duration_days'] != '')}")
    print(f"doc_id 중복 {len(rows) - len({r['doc_id'] for r in rows})}")
    print(f"합친 문서끼리 다른 값 {len(differences)}")
    for d in differences:
        print("  ", *d, sep=" | ")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
