"""문서 번호(doc_id) 대조표를 만들고, 산출물과 1:1로 맞는지 검사한다.

사용: python -I -X utf8 src/parsers/make_doc_ids.py <프로젝트 루트>
- 이미 있는 번호는 절대 다시 매기지 않는다. 새 문서만 다음 번호를 받는다.
- 검사: 원본↔PDF↔pages↔tables 대응, 중복·누락, table_id 앞 번호 일치, 파일 내용 변경(해시).
"""
import csv
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

root = Path(sys.argv[1])
MAP = root / "공유자료" / "doc_id_대조표.csv"
NFC = lambda s: unicodedata.normalize("NFC", s)
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()

pdfs = {NFC(p.stem): p for p in (root / "PDF").glob("*.pdf")}
originals = {NFC(p.stem): p for p in (root / "원본").iterdir() if p.is_file()}
old = {}
if MAP.exists():
    with open(MAP, encoding="utf-8-sig", newline="") as f:
        old = {r["doc"]: r for r in csv.DictReader(f)}

errors = []
nxt = max((int(r["doc_id"]) for r in old.values()), default=0)
rows = []
for doc in sorted(pdfs):
    if doc not in originals:
        errors.append(f"원본 없음: {doc}")
        continue
    prev = old.get(doc)
    if prev:
        did = prev["doc_id"]
    else:
        nxt += 1
        did = f"{nxt:03d}"
    row = {"doc_id": did, "doc": doc, "original_file": NFC(originals[doc].name),
           "original_sha256": sha(originals[doc]), "pdf_sha256": sha(pdfs[doc])}
    if prev and prev["original_sha256"] != row["original_sha256"]:
        errors.append(f"원본 내용이 바뀜: {did} {doc}")
    rows.append(row)
errors += [f"대조표에는 있는데 PDF 없음: {d}" for d in old if d not in pdfs]
errors += [f"PDF 없는 원본: {d}" for d in originals if d not in pdfs]

ids = {r["doc"]: r["doc_id"] for r in rows}
if len(set(ids.values())) != len(rows):
    errors.append("doc_id 중복")

page_docs = {NFC(json.loads(l)["doc"]) for l in open(root / "parsed/pages_clean.jsonl", encoding="utf-8")}
errors += [f"pages 에 없음: {d}" for d in ids if d not in page_docs]
errors += [f"대조표에 없는 문서가 pages 에 있음: {d}" for d in page_docs if d not in ids]
n_tab = 0
for l in open(root / "parsed/tables.jsonl", encoding="utf-8"):
    t = json.loads(l)
    n_tab += 1
    if ids.get(NFC(t["doc"])) != t["table_id"][:3]:
        errors.append(f"table_id 번호 불일치: {t['table_id']} {t['doc']}")

MAP.parent.mkdir(exist_ok=True)
with open(MAP, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["doc_id", "doc", "original_file", "original_sha256", "pdf_sha256"])
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: r["doc_id"]))

print(f"문서 {len(rows)} / 쪽 있는 문서 {len(page_docs)} / 표 {n_tab} / 오류 {len(errors)}")
for e in errors[:20]:
    print(" ", e)
sys.exit(1 if errors else 0)
