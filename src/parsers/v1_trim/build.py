"""문서마다 목차와 빈칸 서식을 빼고, 일정표를 [작업, 기간] 표로 바꾸고, 표의 이음을 적어 파싱 버전 폴더에 저장한다. 실행 방법은 __main__.py 에 있다."""
import csv
import hashlib
import json
import os
import sys
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

from src.chunking import chunk_common as C

from .. import data_paths as P
from .from_v1 import find_drops, schedules_of, trim_page
from .same_table import Source, read_paragraphs, tables_of_lines

VERSION = "v1-trim"
DROPPED = "dropped.csv"                                           # 버리거나 남긴 목차와 서식, 바꾼 일정표의 목록
RECORD = "version.json"                                           # 무엇으로 만들었는지(입력과 결과의 해시, 코드의 커밋)
USED = (".", "../v1/hwp_reference.py", "../data_paths.py", "../../chunking/chunk_common.py")   # 결과를 정하는 코드
COLUMNS = ["문서", "종류", "이름", "제목", "첫 쪽", "끝 쪽", "처리", "이유", "글자"]
nfc = lambda s: unicodedata.normalize("NFC", s)


def trim_document(records, original):
    """한 문서의 쪽 기록을 줄인다. original: 원본 파일. 반환: (새 쪽 기록, 버린 것의 기록)"""
    pages = {r["page"]: r["text"] for r in records}
    drops, notes, log = find_drops(pages)
    tables = {}
    if original.suffix.lower() == ".hwp":                         # PDF 원본에는 표가 이어진다는 정보가 없다
        every = [(r["page"], n, line) for r in records for n, line in enumerate(r["text"].split("\n"))]
        found = tables_of_lines([line for _, _, line in every], Source(read_paragraphs(original)))
        tables = {(page, n): t for (page, n, _), t in zip(every, found)}
    out = []
    for r in records:
        kept = trim_page(r["page"], r["text"], drops, notes)
        gone = set()                                              # 통째로 빠진 표의 HTML 도 뺀다
        if any((r["page"], n) in drops for n in range(r["text"].count("\n") + 1)):
            blocks = C.blocks_of(r["text"])
            starts = [0]
            for line in r["text"].split("\n"):
                starts.append(starts[-1] + len(line) + 1)
            number = {s: n for n, s in enumerate(starts)}
            whole = {i for i, (_, lines) in enumerate(blocks) if all((r["page"], number[s]) in drops for s, _ in lines)}
            gone = {tid for tid, i, _, _ in C.table_links(r, blocks) if i in whole}
        rest = [t for t in r["tables"] if t["table_id"] not in gone]
        for tid, lines, rows, html, tasks in schedules_of(r):
            if tid in gone or any((r["page"], n) in drops for n in lines):
                continue
            kept = [x for n, line in kept for x in ([(n, row) for row in rows] if n == lines[0] else [] if n in lines else [(n, line)])]
            rest = [dict(t, n_rows=len(rows), n_cols=2, html=html) if t["table_id"] == tid else t for t in rest]
            log.append({"종류": "일정표", "이름": tid, "제목": "", "첫 쪽": r["page"], "끝 쪽": r["page"], "처리": "바꿈", "이유": f"작업 {tasks}개", "글자": ""})
        new = dict(r, text="\n".join(line for _, line in kept), tables=rest)
        if tables:
            new["line_tables"] = [tables[r["page"], n] if line.strip() and (r["page"], n) not in drops else None for n, line in kept]
        out.append(new)
    return out, log


def work(job):
    doc_id, records, original = job
    try:
        return doc_id, *trim_document(records, original), None
    except Exception as e:
        return doc_id, [], [], f"{type(e).__name__}: {e}"


def find_originals(root, folder):
    """문서 번호 -> 원본 파일. 번호표(doc_ids.csv)의 파일 이름으로 찾는다."""
    files = {nfc(p.name): p for p in folder.iterdir() if p.is_file()} if folder.is_dir() else {}
    with open(root / P.DOC_IDS, encoding="utf-8-sig", newline="") as f:
        return {"R" + r["doc_id"]: files.get(nfc(r["original_file"])) for r in csv.DictReader(f)}


def write_record(out, root, version, paths, pages):
    """방금 만든 결과의 출처를 version.json 에 쓴다. 청크의 version.json 과 같은 모양이고, 같은 입력과 코드면 기록도 같게 시각은 넣지 않는다."""
    with ThreadPoolExecutor() as pool:
        each = pool.map(C.file_sha256, [paths[d] for d in sorted(paths)])
    originals = "".join(f"{d} {digest}\n" for d, digest in zip(sorted(paths), each))
    record = {"parse_version": version, **C.code_state(Path(__file__), USED),
              "inputs": {P.FINAL_PAGES: C.file_sha256(C.final_file(root)), P.FINAL_METADATA: C.file_sha256(C.metadata_file(root)),
                         "originals": {"sha256": hashlib.sha256(originals.encode()).hexdigest(), "files": len(paths)}},
              "output": {P.FINAL_PAGES: {"sha256": C.file_sha256(out / P.FINAL_PAGES), "pages": pages}, DROPPED: {"sha256": C.file_sha256(out / DROPPED)}}}
    (out / RECORD).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def main(root, originals=None, version=VERSION):
    out = root / P.final_dir(version)
    if out.exists() and any(out.iterdir()):
        sys.exit(f"이미 있는 파싱 버전은 덮어쓰지 않는다: {out}. 다른 버전 이름을 준다.")
    docs, order = defaultdict(list), []
    with open(C.final_file(root), encoding="utf-8") as f:
        for r in map(json.loads, f):
            docs[r["doc_id"]].append(r)
            order.append((r["doc_id"], r["page"]))
    metadata = C.metadata_file(root).read_bytes()                 # 같은 문서이므로 V1 의 것을 그대로 쓴다. 없으면 여기서 멈춘다
    paths = find_originals(root, originals or root / P.ORIGINALS)
    if missing := sorted(d for d in docs if not paths.get(d)):
        sys.exit(f"원본을 찾지 못한 문서 {len(missing)}건: {', '.join(missing[:10])}. --originals 를 확인한다.")
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        done = list(pool.map(work, [(d, rs, paths[d]) for d, rs in docs.items()]))
    if failed := [(d, why) for d, _, _, why in done if why]:
        sys.exit("읽지 못한 문서: " + "; ".join(f"{d} {why}" for d, why in failed))
    new = {(r["doc_id"], r["page"]): r for _, rs, _, _ in done for r in rs}
    out.mkdir(parents=True, exist_ok=True)
    with open(out / P.FINAL_PAGES, "w", encoding="utf-8", newline="\n") as f:
        for at in order:
            f.write(json.dumps(new[at], ensure_ascii=False) + "\n")
    (out / P.FINAL_METADATA).write_bytes(metadata)
    with open(out / DROPPED, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows({"문서": d} | row for d, _, log, _ in done for row in log)
    write_record(out, root, version, {d: paths[d] for d in docs}, len(new))
    count = Counter((row["종류"], row["처리"]) for _, _, log, _ in done for row in log)
    known = Counter(t is not None for r in new.values() for t, line in zip(r.get("line_tables", ()), r["text"].split("\n")) if line.strip())
    print(f"{out}: 문서 {len(docs)}건, {len(new):,}쪽")
    print(", ".join(f"{kind} {what} {n}" for (kind, what), n in sorted(count.items())))
    print(f"HWP 의 표를 찾은 줄 {known[True]:,} / {sum(known.values()):,}")
    return out
