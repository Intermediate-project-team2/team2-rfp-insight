"""문서 번호(doc_id) 대조표를 만들고, 산출물과 1:1로 맞는지 검사한다.

사용: python -I -X utf8 src/parsers/make_doc_ids.py <데이터 폴더>
- 이미 있는 번호는 절대 다시 매기지 않는다. 새 문서만 다음 번호를 받는다.
- 검사: 원본↔PDF↔pages↔tables 대응, 중복·누락, table_id 앞 번호 일치, 파일 내용 변경(해시).
"""
import csv
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_paths as P  # noqa: E402

FIELDS = ["doc_id", "doc", "original_file", "original_sha256", "pdf_sha256"]


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_map(path: Path) -> dict:
    """기존 대조표를 {문서 이름: 행}으로 읽는다. 없으면 빈 dict."""
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["doc"]: r for r in csv.DictReader(f)}


def assign(pdfs: dict, originals: dict, old: dict) -> tuple[list, list]:
    """PDF 마다 번호를 매긴다. pdfs·originals 는 {문서 이름: 파일 경로}, old 는 기존 대조표.

    기존 번호는 그대로 두고 새 문서만 가장 큰 번호 다음을 받는다. (대조표 행, 오류 글) 을 돌려준다."""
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
        row = {"doc_id": did, "doc": doc, "original_file": nfc(originals[doc].name),
               "original_sha256": sha(originals[doc]), "pdf_sha256": sha(pdfs[doc])}
        if prev and prev["original_sha256"] != row["original_sha256"]:
            errors.append(f"원본 내용이 바뀜: {did} {doc}")
        rows.append(row)
    errors += [f"대조표에는 있는데 PDF 없음: {d}" for d in old if d not in pdfs]
    errors += [f"PDF 없는 원본: {d}" for d in originals if d not in pdfs]
    if len({r["doc_id"] for r in rows}) != len(rows):
        errors.append("doc_id 중복")
    return rows, errors


def check_outputs(root: Path, ids: dict) -> tuple[list, int, int]:
    """쪽·표 파일이 대조표(ids: {문서 이름: 번호})와 맞는지 본다. (오류 글, 쪽이 있는 문서 수, 표 수) 를 돌려준다."""
    with open(root / P.PAGES_CLEAN, encoding="utf-8") as f:
        page_docs = {nfc(json.loads(l)["doc"]) for l in f}
    errors = [f"pages 에 없음: {d}" for d in ids if d not in page_docs]
    errors += [f"대조표에 없는 문서가 pages 에 있음: {d}" for d in page_docs if d not in ids]
    n_tab = 0
    with open(root / P.TABLES, encoding="utf-8") as f:
        for l in f:
            t = json.loads(l)
            n_tab += 1
            if ids.get(nfc(t["doc"])) != t["table_id"][:3]:
                errors.append(f"table_id 번호 불일치: {t['table_id']} {t['doc']}")
    return errors, len(page_docs), n_tab


def save_map(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["doc_id"]))


def main(root: Path) -> int:
    """대조표를 만들어 저장하고 오류가 있으면 1 을 돌려준다. 오류가 있어도 대조표는 저장한다."""
    path = root / P.DOC_IDS
    pdfs = {nfc(p.stem): p for p in (root / P.PDF).glob("*.pdf")}
    originals = {nfc(p.stem): p for p in (root / P.ORIGINALS).iterdir() if p.is_file() and not p.name.startswith(".")}   # .gitkeep 같은 숨은 파일은 원본이 아니다
    rows, errors = assign(pdfs, originals, load_map(path))
    found, n_page_docs, n_tab = check_outputs(root, {r["doc"]: r["doc_id"] for r in rows})
    errors += found
    save_map(path, rows)
    print(f"문서 {len(rows)} / 쪽 있는 문서 {n_page_docs} / 표 {n_tab} / 오류 {len(errors)}")
    for e in errors[:20]:
        print(" ", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
