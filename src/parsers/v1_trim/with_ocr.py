"""v1-trim 의 쪽에서 V1 이 그림에서 읽은 글(OCR)을, 모델이 새로 읽은 글로 바꿔 새 파싱 버전으로 저장한다.

사용(저장소 루트에서, v1-trim 을 만든 뒤에):
  python -X utf8 -m src.parsers.v1_trim.with_ocr --root <데이터 폴더>          # -> data/parsed/v1-trim-ocr/
  --originals <폴더>      원본 HWP 가 있는 폴더. 생략하면 data/raw/originals
  --base-version <이름>   읽을 v1_trim 파싱본. data/parsed/<이름>/ 에서 읽는다. 생략하면 v1-trim
  --parse-version <이름>  결과를 data/parsed/<이름>/ 에 쓴다. 생략하면 v1-trim-ocr

- 첨부물의 그림은 모두 읽고, 본문의 그림은 표일 때만 읽는다. 표가 아닌 본문 그림에서 V1 이 읽은 글은 뺀다.
- 그 글밖에 없는 쪽이거나 모델이 읽지 못한 그림이 있는 쪽은 V1 의 글을 그대로 둔다.
- 읽은 글은 data/parsed/picture_readings.jsonl 에 쌓는다. 중간에 멈춰도 이어서 읽고, 모두 읽은 뒤에는 모델 없이 다시 만들 수 있다.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pymupdf

from src.chunking import chunk_common as C

from .. import data_paths as P
from . import picture_model
from .build import RECORD, USED, find_originals, nfc
from .build import VERSION as BASE
from .forms import drop_forms
from .from_v1 import FIGURE, blocks_of_pages
from .picture_areas import find_pictures

VERSION = "v1-trim-ocr"
WHOLE = "[OCR]"                                                   # 글자가 거의 없는 쪽을 V1 이 통째로 읽은 글 앞에 적는 표시
PICTURES = "pictures.csv"                                         # 읽은 그림과 바꾼 쪽의 목록
COLUMNS = ["문서", "쪽", "종류", "처리", "그림", "그림 출처", "읽은 방법", "V1 글자", "새 글자"]
PAGE_NUMBER = re.compile(r"\s*[-–]?\s*\d+\s*[-–]?\s*")
letters = lambda s: "".join(c for c in s if c.isalnum())


def has_ocr(text):
    return text.startswith(WHOLE) or FIGURE in text


def kinds_of(v1, trimmed):
    """한 문서에서 그림을 볼 쪽과 그 종류. v1, trimmed: {쪽: 글}. v1_trim 이 그림의 글을 이미 버린 쪽은 뺀다."""
    blocks, _, _ = drop_forms(blocks_of_pages(v1), (), len(v1), drop=False)
    attached = {page for b in blocks if b.get("attached") for page in b["pages"]}
    return {page: "첨부물" if page in attached else "그림뿐인 쪽" if text.startswith(WHOLE) else "본문"
            for page, text in trimmed.items() if has_ocr(text) or not has_ocr(v1[page])}


def new_text(text, printed, texts):
    """쪽의 새 글과 한 일. printed: PDF 에 글자로 적힌 줄들, texts: 읽은 그림의 글(못 읽었으면 None). 반환: (글, V1 에서 그대로인 줄의 수, 한 일)"""
    same = text.count("\n") + 1
    if any(t is None for t in texts):
        return text, same, "그대로(못 읽음)"
    found = "\n\n".join(filter(None, texts))
    if text.startswith(WHOLE):
        if not found:
            return text, same, "그대로(그림뿐인 쪽)"
        title = [line for line in printed if letters(line) and letters(line) not in letters(found)]   # 그림 위에 글자로 적힌 제목
        return "\n".join([*title, *[""] * bool(title), FIGURE, found]), 0, "바꿈"
    body, mark, _ = text.partition(FIGURE)
    body = body.rstrip("\n") if mark else text
    if not found:
        return (body, body.count("\n") + 1, "V1 의 글을 뺌") if mark and body.strip() else (text, same, "그대로")
    return f"{body}\n\n{FIGURE}\n{found}", body.count("\n") + 1, "바꿈" if mark else "더함"


def search(job):
    """한 문서의 그림을 찾는다. 반환: (문서 번호, {쪽: 그림들}, {쪽: PDF 에 글자로 적힌 줄들})"""
    doc_id, pdf, original, kinds = job
    found = find_pictures(pdf, original if original.suffix.lower() == ".hwp" else None, kinds)
    with pymupdf.open(pdf) as document:
        printed = {page: [line.strip() for line in document[page - 1].get_text().split("\n") if line.strip() and not PAGE_NUMBER.fullmatch(line)]
                   for page in found if kinds[page] != "본문"}
    return doc_id, found, printed


def key_of(picture):
    """같은 모델로 읽은 같은 그림의 글을 다시 쓰기 위한 이름. picture_model.py 의 읽는 방법을 바꾸면 쌓아 둔 파일을 치우고 다시 읽는다"""
    image = picture["image"]
    return hashlib.sha256(f"{picture_model.REVISION} {image.size}".encode() + image.tobytes()).hexdigest()


def read_all(pictures, path, model=None):
    """그림마다 모델이 쓴 글. 이미 읽은 것은 path 에서 가져오고, 새로 읽은 것은 곧바로 path 에 덧붙인다. 반환: {이름: {text, how}}"""
    done = {r["key"]: r for r in map(json.loads, open(path, encoding="utf-8"))} if path.exists() else {}
    todo = {k: p for p in pictures if (k := key_of(p)) not in done}
    if todo:
        model = model or picture_model.Model()
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            for n, (key, p) in enumerate(todo.items(), 1):
                text, how = picture_model.read(model, p["image"])
                done[key] = {"key": key, "text": text, "how": how}
                f.write(json.dumps(done[key], ensure_ascii=False) + "\n")
                f.flush()
                print(f"그림 {n}/{len(todo)} {how}", flush=True)
    return done


def main(root, originals=None, version=VERSION, model=None, base_version=BASE):
    out = root / P.final_dir(version)
    if out.exists() and any(out.iterdir()):
        sys.exit(f"이미 있는 파싱 버전은 덮어쓰지 않는다: {out}. 다른 버전 이름을 준다.")
    base = C.final_file(root, base_version)
    if not base.exists():
        sys.exit(f"{base} 가 없다. python -m src.parsers.v1_trim --parse-version {base_version} 을 먼저 실행한다.")
    rows = [json.loads(line) for line in open(base, encoding="utf-8")]
    v1, trimmed = defaultdict(dict), defaultdict(dict)
    for r in map(json.loads, open(C.final_file(root), encoding="utf-8")):
        v1[r["doc_id"]][r["page"]] = r["text"]
    names = {r["doc_id"]: r["doc"] for r in rows if not r["duplicate_of"]}   # 글이 같은 문서는 청킹이 읽지 않으므로 그대로 둔다
    for r in rows:
        trimmed[r["doc_id"]][r["page"]] = r["text"]
    files = {nfc(p.stem): p for p in (root / P.PDF).glob("*.pdf")}
    pdfs = {d: files.get(nfc(doc)) or files.get(nfc(f"{d}_{doc}")) for d, doc in names.items()}   # 앞에 문서 번호를 붙여 둔 폴더도 읽는다
    paths = find_originals(root, originals or root / P.ORIGINALS)
    if missing := sorted(d for d in names if not pdfs[d] or not paths.get(d)):
        sys.exit(f"PDF 나 원본을 찾지 못한 문서 {len(missing)}건: {', '.join(missing[:10])}")
    kinds = {d: kinds_of(v1[d], trimmed[d]) for d in names}
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        found = {d: rest for d, *rest in pool.map(search, [(d, pdfs[d], paths[d], kinds[d]) for d in names])}
    store = root / P.PICTURE_READINGS
    read = read_all([p for pages, _ in found.values() for ps in pages.values() for p in ps], store, model)

    log = []
    for r in rows:
        pages, printed = found.get(r["doc_id"], ({}, {}))
        if r["page"] not in pages:
            continue
        pictures = pages[r["page"]]
        got = [read[key_of(p)] for p in pictures]
        old = r["text"]
        r["text"], same, done = new_text(old, printed.get(r["page"], []), [g["text"] and picture_model.lines_of(g["text"]) for g in got])
        if "line_tables" in r and r["text"] != old:
            r["line_tables"] = r["line_tables"][:same] + [None] * (r["text"].count("\n") + 1 - same)
        if pictures or r["text"] != old:
            log.append(dict(zip(COLUMNS, [r["doc_id"], r["page"], kinds[r["doc_id"]][r["page"]], done, len(pictures), " ".join(p["source"] for p in pictures),
                                          " ".join(g["how"] for g in got), len(letters(old)), len(letters(r["text"]))])))
    out.mkdir(parents=True, exist_ok=True)
    with open(out / P.FINAL_PAGES, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (out / P.FINAL_METADATA).write_bytes(C.metadata_file(root, base_version).read_bytes())
    with open(out / PICTURES, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(log)
    used = "".join(json.dumps(read[k], ensure_ascii=False, sort_keys=True) for k in sorted({key_of(p) for ps, _ in found.values() for q in ps.values() for p in q}))
    record = {"parse_version": version, **C.code_state(Path(__file__), USED), "model": {"name": picture_model.NAME, "revision": picture_model.REVISION},
              "inputs": {base_version: C.file_sha256(base), "readings": hashlib.sha256(used.encode()).hexdigest()},
              "output": {P.FINAL_PAGES: {"sha256": C.file_sha256(out / P.FINAL_PAGES), "pages": len(rows)}, PICTURES: {"sha256": C.file_sha256(out / PICTURES)}}}
    (out / RECORD).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{out}: 문서 {len(names)}건, {len(rows):,}쪽")
    print(", ".join(f"{what} {n}쪽" for what, n in Counter(x["처리"] for x in log).most_common()))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--originals", type=Path)
    ap.add_argument("--base-version", default=BASE)
    ap.add_argument("--parse-version", default=VERSION)
    a = ap.parse_args()
    main(a.root, a.originals, a.parse_version, base_version=a.base_version)
