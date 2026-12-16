"""파싱 최종본을 한 폴더(파싱_최종본/)에 모은다.

사용: python -I -X utf8 src/parsers/build_final.py <프로젝트 루트>
- rfp_parsed_final.jsonl : 쪽 1개 = 1줄. 정제 글(text) + 그 쪽의 HTML 표(tables)
- 나머지는 근거·검증 파일 사본
"""
import csv
import filecmp
import json
import shutil
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

root = Path(sys.argv[1])
out = root / "파싱_최종본"
out.mkdir(exist_ok=True)

tables = defaultdict(list)
n_tab = 0
with open(root / "parsed/tables.jsonl", encoding="utf-8") as f:
    for line in f:
        t = json.loads(line)
        tables[(t["doc"], t["page"])].append(
            {k: t[k] for k in ("table_id", "bbox", "n_rows", "n_cols", "html")})
        n_tab += 1

# 고정 문서 번호 (make_doc_ids.py 가 만든 대조표). 없으면 여기서 멈춘다.
with open(root / "공유자료/doc_id_대조표.csv", encoding="utf-8-sig", newline="") as f:
    doc_ids = {r["doc"]: r["doc_id"] for r in csv.DictReader(f)}

n_page = 0
docs = set()
with open(root / "parsed/pages_clean.jsonl", encoding="utf-8") as f, \
        open(out / "rfp_parsed_final.jsonl", "w", encoding="utf-8", newline="\n") as w:
    for line in f:
        p = json.loads(line)
        rec = {"doc_id": doc_ids[unicodedata.normalize("NFC", p["doc"])], "doc": p["doc"], "page": p["page"], "text": p["text"],
               "tables": tables.get((p["doc"], p["page"]), [])}
        w.write(json.dumps(rec, ensure_ascii=False) + "\n")
        n_page += 1
        docs.add(p["doc"])

# 결합 후 표 수가 그대로인지 확인
n_after = sum(len(v) for k, v in tables.items())
with open(out / "rfp_parsed_final.jsonl", encoding="utf-8") as f:
    n_tab_out = sum(len(json.loads(l)["tables"]) for l in f)
assert n_tab_out == n_tab, f"표가 쪽에 붙지 못함: 입력 {n_tab}, 출력 {n_tab_out}"

for rel in ["parsed/pages_clean.jsonl", "parsed/tables.jsonl", "parsed/검증보고서.md", "parsed/스키마검증.md",
            "parsed/OCR_적용쪽.csv", "parsed/OCR_그림쪽.csv", "parsed/정제_제거줄.csv"]:
    src = root / rel
    if src.exists():
        shutil.copy2(src, out / src.name)

rv = out / "검수용_md_pdf"
# 폴더를 지우지 않고 덮어쓴다 (VS Code 등에서 PDF를 열어 두면 삭제가 실패하므로). 내용이 같은 파일은 건너뛴다.
for src in (root / "parsed/review").rglob("*"):
    if src.is_dir():
        continue
    dst = rv / src.relative_to(root / "parsed/review")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and filecmp.cmp(src, dst, shallow=False):
        continue
    shutil.copy2(src, dst)

(out / "README.md").write_text(f"""# 파싱 최종본

| 파일 | 내용 |
|---|---|
| `rfp_parsed_final.jsonl` | **메인.** 쪽 1개 = 1줄 ({n_page:,}쪽, 문서 {len(docs)}개). 필드: doc, page, text(정제+OCR), tables(그 쪽의 HTML 표 {n_tab:,}개 합계) |
| `pages_clean.jsonl` | 정제·OCR을 마친 쪽별 글 (메인의 text 원본) |
| `tables.jsonl` | 병합 셀(rowspan/colspan)을 복원한 HTML 표 + 표 글자 |
| `검증보고서.md`, `스키마검증.md` | 검증 결과와 한계 |
| `검수용_md_pdf/` | **눈으로 검사용.** 문서마다 `NN_….pdf`(원본)와 `NN_….md`(파싱 결과) 한 쌍, `images/`에 그림 쪽 이미지 |
| `OCR_적용쪽.csv`, `OCR_그림쪽.csv`, `정제_제거줄.csv` | OCR·정제로 바뀐 곳의 기록 |

- 원본 PDF 쪽 번호(1부터)이며, 인쇄된 쪽 번호와 다를 수 있음.
- text 안의 표는 마크다운 글자 표이고, 병합 셀 구조가 필요하면 tables의 html을 쓴다.
- 코드: `src/parsers/` (extract_pdf → clean_pages → ocr_* → build_tables_html → build_final)

""", encoding="utf-8")
print(f"쪽 {n_page:,} / 문서 {len(docs)} / 표 {n_tab_out:,} -> {out}")
