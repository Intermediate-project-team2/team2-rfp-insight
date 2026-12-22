"""파싱 최종본을 한 폴더(파싱_최종본/)에 모은다.

사용: python -I -X utf8 src/parsers/build_final.py <프로젝트 루트>
- rfp_parsed_final.jsonl : 쪽 1개 = 1줄. 정제 글(text) + 그 쪽의 HTML 표(tables)
- 문서 번호는 팀 결정대로 R001 형식으로 쓴다 (대조표의 001 과 같은 번호). 표 번호도 R001_p001_t01 로 쓴다.
  parsed/ 의 중간 결과는 001 그대로 둔다
- 글이 똑같은 문서는 지우지 않고, 뒤 번호 문서의 duplicate_of 에 앞 번호를 적는다
- 나머지는 근거·검증 파일 사본
"""
import csv
import filecmp
import hashlib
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
            {"table_id": "R" + t["table_id"], **{k: t[k] for k in ("bbox", "n_rows", "n_cols", "html")}})
        n_tab += 1

# 고정 문서 번호 (make_doc_ids.py 가 만든 대조표). 없으면 여기서 멈춘다.
with open(root / "공유자료/doc_id_대조표.csv", encoding="utf-8-sig", newline="") as f:
    doc_ids = {r["doc"]: f"R{int(r['doc_id']):03d}" for r in csv.DictReader(f)}

# 글이 똑같은 문서 찾기: 빈칸을 뺀 문서 전체의 글을 견준다
digest = defaultdict(hashlib.sha256)
with open(root / "parsed/pages_clean.jsonl", encoding="utf-8") as f:
    for p in map(json.loads, f):
        digest[doc_ids[unicodedata.normalize("NFC", p["doc"])]].update("".join(p["text"].split()).encode())
first, duplicate_of = {}, {}
for doc_id in sorted(digest):
    original = first.setdefault(digest[doc_id].hexdigest(), doc_id)
    if original != doc_id:
        duplicate_of[doc_id] = original

n_page = 0
docs = set()
with open(root / "parsed/pages_clean.jsonl", encoding="utf-8") as f, \
        open(out / "rfp_parsed_final.jsonl", "w", encoding="utf-8", newline="\n") as w:
    for line in f:
        p = json.loads(line)
        doc_id = doc_ids[unicodedata.normalize("NFC", p["doc"])]
        rec = {"doc_id": doc_id, "duplicate_of": duplicate_of.get(doc_id), "doc": p["doc"], "page": p["page"], "text": p["text"],
               "tables": tables.get((p["doc"], p["page"]), [])}
        w.write(json.dumps(rec, ensure_ascii=False) + "\n")
        n_page += 1
        docs.add(p["doc"])

# 결합 후 표 수가 그대로이고, 표 번호가 붙은 쪽의 문서·쪽 번호와 같은지 확인
n_tab_out = 0
with open(out / "rfp_parsed_final.jsonl", encoding="utf-8") as f:
    for r in map(json.loads, f):
        n_tab_out += len(r["tables"])
        assert all(t["table_id"].startswith(f"{r['doc_id']}_p{r['page']:03d}_") for t in r["tables"]), (r["doc_id"], r["page"])
assert n_tab_out == n_tab, f"표가 쪽에 붙지 못함: 입력 {n_tab}, 출력 {n_tab_out}"

with open(root / "parsed/tables.jsonl", encoding="utf-8") as f, \
        open(out / "tables.jsonl", "w", encoding="utf-8", newline="\n") as w:
    for t in map(json.loads, f):
        w.write(json.dumps({**t, "table_id": "R" + t["table_id"]}, ensure_ascii=False) + "\n")

for rel in ["parsed/pages_clean.jsonl", "parsed/검증보고서.md", "parsed/스키마검증.md",
            "parsed/OCR_적용쪽.csv", "parsed/OCR_그림쪽.csv", "parsed/정제_제거줄.csv"]:
    src = root / rel
    if src.exists():
        shutil.copy(src, out / src.name)   # 수정 시각은 옮기지 않는다 (최종본을 만든 시각이 남게)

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

# restore_spacing.py 가 보정 전 글을 남겼으면 HWP 원본으로 보정한 결과다
restored = (root / "parsed/pages_clean_pdf_only.jsonl").exists()
hwp_note = ("- HWP 원본이 있는 96개 문서는 그 뒤 원본 글로 띄어쓰기와 줄을 되돌렸다. 나머지 4개(013·026·040·042)는 대조할 원본이 없어 "
            "줄 끝에서 나뉜 낱말의 띄어쓰기를 같은 낱말이나 앞뒤 글자가 HWP 문서들에 띄어·붙여 적힌 횟수로 정했고, 근거가 없는 곳은 틀릴 수 있다." if restored else
            "- HWP 원본으로 보정하지 않은, PDF만 읽은 결과다. 줄 끝에서 나뉜 낱말의 띄어쓰기가 틀릴 수 있다.")
hwp_steps = " → hwp_reference → restore_spacing → split_rows" if restored else ""

(out / "README.md").write_text(f"""# 파싱 최종본

| 파일 | 내용 |
|---|---|
| `rfp_parsed_final.jsonl` | **메인.** 쪽 1개 = 1줄 ({n_page:,}쪽, 문서 {len(docs)}개). 필드: doc_id(R001 형식), duplicate_of(글이 똑같은 앞 문서 번호, 없으면 null), doc, page, text(정제+OCR), tables(그 쪽의 HTML 표, 모두 {n_tab:,}개) |
| `pages_clean.jsonl` | 정제·OCR을 마친 쪽별 글 (메인의 text 원본) |
| `tables.jsonl` | 병합 셀(rowspan/colspan)을 복원한 HTML 표 + 표 글자. 표 번호는 `R001_p001_t01`(문서_쪽_그 쪽의 순서)로 메인과 같다 |
| `검증보고서.md`, `스키마검증.md` | 검증 결과와 한계 |
| `검수용_md_pdf/` | **눈으로 검사용.** 문서마다 `NN_….pdf`(원본)와 `NN_….md`(파싱 결과) 한 쌍, `images/`에 그림 쪽 이미지 |
| `OCR_적용쪽.csv`, `OCR_그림쪽.csv`, `정제_제거줄.csv` | OCR·정제로 바뀐 곳의 기록 |

- 글이 똑같은 문서: {", ".join(f"{a}={b}" for b, a in sorted(duplicate_of.items())) or "없음"}. 검색·집계에서는 `duplicate_of`가 null인 문서({len(docs) - len(duplicate_of)}개)만 쓴다. 메타데이터(98건)와 같은 기준이다.
- 원본 PDF 쪽 번호(1부터)이며, 인쇄된 쪽 번호와 다를 수 있음.
- text 안의 표는 마크다운 글자 표이고, 병합 셀 구조가 필요하면 tables의 html을 쓴다. 같은 표의 칸 글은 줄바꿈(<br>)까지 두 곳이 같다.
- 칸 안에 들어 있는 표는 그 칸에 `[표 안의 표]` 표시만 남기고, 바깥 표 바로 뒤에 따로 적는다(표 번호도 따로 있다). 일정표에서 색칠한 칸은 ■ 로 적는다.
- PDF에 빈칸 글자가 없이 자리만 벌어진 곳은 글자 간격을 재서 빈칸을 넣었다.
{hwp_note}
- 코드: `src/parsers/` (extract_pdf → clean_pages → ocr_empty_pages → build_tables_html → ocr_figures{hwp_steps} → build_final). 한 번에 실행: `run_all.py`

""", encoding="utf-8")
print(f"쪽 {n_page:,} / 문서 {len(docs)} / 표 {n_tab_out:,} -> {out}")
