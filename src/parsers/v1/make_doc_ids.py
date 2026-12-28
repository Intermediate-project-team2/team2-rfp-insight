"""문서 번호표(data/raw/doc_ids.csv)를 읽고, 검사하고, 새 문서에 번호를 준다.

번호표는 데이터 담당자가 만들어 공유하는 입력이다. 평가 정답과 서버 DB 가 이 번호로 문서를 찾으므로, 파싱은 번호를 매기지 않고 읽기만 한다.

사용:
  python -I -X utf8 src/parsers/v1/make_doc_ids.py <데이터 폴더> --check   쪽·표 파일의 번호가 번호표와 맞는지 본다(파싱 단계). 아무것도 쓰지 않는다
  python -I -X utf8 src/parsers/v1/make_doc_ids.py <데이터 폴더>           담당자가 문서를 추가할 때. 원본과 PDF 를 폴더에 넣고 실행한다
- 이미 있는 번호는 다시 매기지 않는다. 새 문서만 가장 큰 번호 다음을 받는다.
- 오류가 하나라도 있으면 번호표를 고치지 않는다.
- 추가한 뒤에는 새 번호표를 공유하고, 찍힌 해시를 data_paths.py 의 DOC_IDS_SHA256 에 적는다.
"""
import csv
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402

FIELDS = ["doc_id", "doc", "original_file", "original_sha256"]


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows(root: Path) -> list[dict]:
    """번호표의 행. 번호표가 없으면 멈춘다: 여기서 새로 매기면 폴더에 있는 파일에 따라 번호가 달라진다."""
    path = root / P.DOC_IDS
    if not path.exists():
        sys.exit(f"문서 번호표가 없다: {P.DOC_IDS}. 데이터 담당자가 공유한 파일을 받아 둔다.")
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{**r, "doc_id": r["doc_id"].zfill(3), "doc": nfc(r["doc"])} for r in csv.DictReader(f)]


def read_numbers(root: Path, docs=()) -> dict[str, str]:
    """{문서 이름: 번호 세 자리}. docs = 번호가 있어야 하는 문서들. 번호표에 없는 문서가 있으면 멈춘다."""
    numbers = {r["doc"]: r["doc_id"] for r in read_rows(root)}
    unknown = sorted(set(docs) - set(numbers))
    if unknown:
        sys.exit(f"문서 번호표({P.DOC_IDS})에 없는 문서 {len(unknown)}건: {', '.join(unknown[:5])}")
    return numbers


def raw_files(root: Path) -> tuple[dict, dict]:
    """(PDF, 원본)을 각각 {문서 이름: 파일 경로} 로. .gitkeep 같은 숨은 파일은 원본이 아니다."""
    pdfs = {nfc(p.stem): p for p in (root / P.PDF).glob("*.pdf")}
    originals = {nfc(p.stem): p for p in (root / P.ORIGINALS).iterdir() if p.is_file() and not p.name.startswith(".")}
    return pdfs, originals


def compare_files(rows: list, pdfs: dict, originals: dict) -> list[str]:
    """번호표에 있는 문서의 파일이 모두 있고 원본이 그때 그 파일인지 본다. -> 문제 목록
    PDF 는 있는지만 본다. 각자 변환한 PDF 는 같은 문서라도 바이트가 다를 수 있다."""
    problems = []
    for r in rows:
        name = f"{r['doc_id']} {r['doc']}"
        if r["doc"] not in pdfs:
            problems.append(f"PDF 없음: {name}")
        if r["doc"] not in originals:
            problems.append(f"원본 없음: {name}")
        elif sha(originals[r["doc"]]) != r["original_sha256"]:
            problems.append(f"원본 내용이 번호표와 다름: {name}")
    return problems


def table_problems(root: Path) -> list[str]:
    """번호표가 팀이 정한 그 파일인지 본다. -> 문제 목록(없으면 빈 목록)"""
    path = root / P.DOC_IDS
    if not path.exists():
        return [f"문서 번호표가 없음: {P.DOC_IDS}. 데이터 담당자가 공유한 파일을 받아 둔다"]
    if sha(path) != P.DOC_IDS_SHA256:
        return [f"문서 번호표가 팀이 정한 것과 다름: {P.DOC_IDS}(해시 {sha(path)[:16]}, 정한 값 {P.DOC_IDS_SHA256[:16]}). 공유본을 다시 받는다"]
    return []


def input_problems(root: Path) -> list[str]:
    """다시 파싱하기 전에 볼 것: 팀이 정한 번호표인지, 폴더의 파일이 번호표와 1:1 인지. -> 문제 목록(없으면 빈 목록)"""
    if problems := table_problems(root):
        return problems
    rows = read_rows(root)
    pdfs, originals = raw_files(root)
    known = {r["doc"] for r in rows}
    extra = [f"번호표에 없는 {what}: {d}" for what, found in (("PDF", pdfs), ("원본", originals)) for d in sorted(found) if d not in known]
    return compare_files(rows, pdfs, originals) + extra


def assign(rows: list, pdfs: dict, originals: dict) -> tuple[list, list]:
    """번호표(rows)에 없는 문서에 가장 큰 번호 다음을 준다. 있던 행은 그대로 둔다. -> (번호표의 행, 문제 목록)"""
    problems = compare_files(rows, pdfs, originals)
    known = {r["doc"] for r in rows}
    last = max((int(r["doc_id"]) for r in rows), default=0)
    added = []
    for doc in sorted(set(pdfs) | set(originals)):
        if doc in known:
            continue
        if doc not in pdfs or doc not in originals:
            problems.append(f"새 문서의 {'PDF' if doc not in pdfs else '원본'} 없음: {doc}")
            continue
        added.append({"doc_id": f"{last + len(added) + 1:03d}", "doc": doc, "original_file": nfc(originals[doc].name),
                      "original_sha256": sha(originals[doc])})
    return rows + added, problems


def check_outputs(root: Path, ids: dict) -> tuple[list, int, int]:
    """쪽·표 파일이 번호표(ids: {문서 이름: 번호})와 맞는지 본다. (오류 글, 쪽이 있는 문서 수, 표 수) 를 돌려준다."""
    with open(root / P.PAGES_CLEAN, encoding="utf-8") as f:
        page_docs = {nfc(json.loads(l)["doc"]) for l in f}
    errors = [f"pages 에 없음: {d}" for d in ids if d not in page_docs]
    errors += [f"번호표에 없는 문서가 pages 에 있음: {d}" for d in page_docs if d not in ids]
    n_tab = 0
    with open(root / P.TABLES, encoding="utf-8") as f:
        for l in f:
            t = json.loads(l)
            n_tab += 1
            if ids.get(nfc(t["doc"])) != t["table_id"][:3]:
                errors.append(f"table_id 번호 불일치: {t['table_id']} {t['doc']}")
    return errors, len(page_docs), n_tab


def save_rows(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["doc_id"]))


def report(errors: list) -> int:
    for e in errors[:20]:
        print(" ", e)
    return 1 if errors else 0


def check(root: Path) -> int:
    """파싱이 만든 쪽·표 파일을 번호표와 대조한다. 어긋난 곳이 있으면 1."""
    ids = read_numbers(root)
    errors, n_page_docs, n_tab = check_outputs(root, ids)
    print(f"문서 {len(ids)} / 쪽 있는 문서 {n_page_docs} / 표 {n_tab} / 오류 {len(errors)}")
    return report(errors)


def add_documents(root: Path) -> int:
    """새 문서에 번호를 주고 번호표를 고쳐 쓴다. 문제가 있으면 쓰지 않고 1.
    옛 번호표에 더하면 이미 쓴 번호를 다시 주게 되므로 팀이 정한 번호표에만 더한다."""
    problems = table_problems(root)
    if not problems:
        old = read_rows(root)
        rows, problems = assign(old, *raw_files(root))
    if problems:
        print(f"문제 {len(problems)}건. 번호표를 고치지 않았다.")
        return report(problems)
    if len(rows) == len(old):
        print(f"새 문서가 없다. 번호표를 그대로 두었다(문서 {len(old)}건).")
        return 0
    save_rows(root / P.DOC_IDS, rows)
    print(f"새 문서 {len(rows) - len(old)}건에 번호를 주었다: {', '.join(r['doc_id'] for r in rows[len(old):])}")
    print(f"번호표를 공유하고 data_paths.py 의 DOC_IDS_SHA256 을 고친다: {sha(root / P.DOC_IDS)}")
    return 0


if __name__ == "__main__":
    sys.exit((check if "--check" in sys.argv[2:] else add_documents)(Path(sys.argv[1])))
