"""청킹 공통 부분: 입력 읽기, 문서 선택, 표 ID 연결, 원문 위치(span) 다루기, 저장.

- 입력: data/parsed/final/ 의 rfp_parsed_final.jsonl, metadata_98.csv. 출력: data/processed/
  폴더·파일 이름은 src/parsers/data_paths.py 에서 읽는다(P). 여기에 경로를 따로 적지 않는다.
- 다른 파싱본을 읽거나 청크를 버전 폴더에 쓰려면 --parse-version, --chunk-version (arguments). 버전 이름이 어느 폴더가 되는지는 data_paths 가 정한다.
- duplicate_of 가 있는 문서(R075, R098)는 청크를 만들지 않고, 원본 문서의 청크에 중복 번호·파일명을 남긴다.
- 구조 기반 청크를 만들면 같은 폴더의 version.json 에 출처를 남긴다(write_record). 검사는 그 기록과 지금 입력이 같은지부터 본다(record_problems).
- 청크 글은 원문 조각(span)을 이어 붙여 만든다. span = (앞 구분자, 쪽, 시작, 끝)
  그래서 검사 스크립트가 청크 글이 원문 어디에서 왔는지 그대로 확인할 수 있다.
"""
import argparse
import csv
import hashlib
import json
import re
import statistics
import subprocess
from difflib import SequenceMatcher
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
import data_paths as P  # noqa: E402  (데이터 폴더 안의 이름. 파싱·실행기와 같은 파일을 읽는다)

INPUT = f"{P.FINAL}/{P.FINAL_PAGES}"                    # 기준 최종본
META = P.METADATA_98                                    # 기준 메타데이터
META_COLUMNS = ("doc_id", "file_name", "agency", "project_name", "duplicate_file_names")     # load 가 읽는 열
# 출처 기록의 항목 이름. 기준 청크 기록(docs/chunking/baseline.json)과 버전 기록(version.json)이 같은 이름을 쓴다
PAGES, METADATA, OVERRIDES, CHUNKS = "parsed_pages", "metadata_columns", "boundary_overrides", "structure_chunks"


def final_file(root: Path, parse_version: str | None = None) -> Path:
    """읽을 파싱 최종본 파일. 파싱 버전을 주지 않으면 기준 최종본."""
    return root / P.final_dir(parse_version) / P.FINAL_PAGES


def metadata_file(root: Path, parse_version: str | None = None) -> Path:
    """최종본과 같은 폴더에 있는 문서 목록. 파싱 버전을 주지 않으면 기준 메타데이터."""
    return root / P.final_dir(parse_version) / P.FINAL_METADATA


def out_dir(root: Path, parse_version: str | None = None, chunk_version: str | None = None) -> Path:
    """청크와 검사 결과를 쓸 폴더. 버전을 주지 않으면 기준 폴더(data/processed)."""
    return root / P.chunk_dir(parse_version, chunk_version)


def arguments(usage: str, *numbers: str) -> argparse.Namespace:
    """청킹 스크립트가 함께 쓰는 명령줄 인자: <데이터 폴더> [숫자 …] [--parse-version 이름] [--chunk-version 이름].
    numbers = 데이터 폴더 뒤에 차례로 받는 정수 인자의 이름. 주지 않은 값은 None. 실행기(run_pipeline.py)의 두 인자와 이름·뜻이 같다."""
    ap = argparse.ArgumentParser(description=usage, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", type=Path, help="데이터 폴더")
    for name in numbers:
        ap.add_argument(name, type=int, nargs="?")
    ap.add_argument("--parse-version", help=f"읽을 파싱본의 버전. 생략하면 기준({P.FINAL})")
    ap.add_argument("--chunk-version", help=f"청크를 쓸 버전 폴더({P.CHUNK_VERSIONS}/ 아래). 생략하면 기준({P.CHUNKS})")
    a = ap.parse_args()
    try:
        P.chunk_dir(a.parse_version, a.chunk_version)             # 버전 이름과 조합을 먼저 본다
    except ValueError as e:
        ap.error(str(e))
    return a


def keep_existing(path: Path, chunk_version: str | None) -> None:
    """버전 폴더에 쓸 파일이 이미 있으면 멈춘다: 버전은 한 번 만들면 바꾸지 않는다. 기준 자리(버전 없음)는 다시 만들 수 있다.
    폴더가 아니라 파일을 본다. 같은 버전 폴더에 청킹 스크립트 둘이 차례로 쓰기 때문이다."""
    if chunk_version and path.exists():
        sys.exit(f"이미 있는 청크 버전은 덮어쓰지 않는다: {path}. 다른 버전 이름을 준다.")


def given(*values) -> list:
    """명령줄에서 준 값만. 주지 않은 숫자 인자(None)는 함수의 기본값이 쓰이게 뺀다."""
    return [v for v in values if v is not None]


def load(root: Path, parse_version: str | None = None):
    """[(문서 정보, {쪽: 쪽 기록})] — 중복 문서는 뺀다.

    parse_version = 읽을 파싱본의 버전(없으면 기준 최종본). 메타데이터(기관명·사업명·파일 이름)도 같은 폴더의 것을 읽는다."""
    with open(metadata_file(root, parse_version), encoding="utf-8-sig", newline="") as f:
        meta = {r["doc_id"]: r for r in csv.DictReader(f)}
    docs, alias = {}, {}
    with open(final_file(root, parse_version), encoding="utf-8") as f:
        for r in map(json.loads, f):
            if r.get("duplicate_of"):
                alias.setdefault(r["duplicate_of"], {})[r["doc_id"]] = r["doc"]
            else:
                docs.setdefault(r["doc_id"], {})[r["page"]] = r
    out = []
    for doc_id, pages in sorted(docs.items()):
        m = meta[doc_id]                                   # 메타데이터에 없는 문서가 있으면 멈춘다
        dup = alias.get(doc_id, {})
        names = [x.strip() for x in m["duplicate_file_names"].split(";") if x.strip()]
        info = {"doc_id": doc_id, "doc": next(iter(pages.values()))["doc"], "file_name": m["file_name"],
                "org": m["agency"], "biz": m["project_name"],
                "duplicate_doc_ids": sorted(dup), "duplicate_file_names": names or [dup[k] for k in sorted(dup)]}
        out.append((info, dict(sorted(pages.items()))))
    return out


# ---------- 출처 기록 (version.json) ----------

def file_sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def text_sha256(path: Path) -> str:
    """줄바꿈을 LF 로 맞춘 글의 해시. 저장소 파일은 내려받는 컴퓨터에 따라 줄바꿈이 달라질 수 있다."""
    text = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(text).hexdigest()


def metadata_digest(path: Path) -> str:
    """메타데이터에서 청킹이 읽는 열만의 해시. 예산·기간 같은 다른 열이 바뀌어도 청크는 그대로이므로 넣지 않는다."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = sorted([r[c] for c in META_COLUMNS] for r in csv.DictReader(f))
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()


def input_digests(root: Path, parse_version: str | None, override_file: Path | None) -> dict:
    """구조 기반 청크의 내용을 정하는 입력 셋의 해시. 판정 파일 없이 만들었으면 그 값은 None."""
    return {PAGES: file_sha256(final_file(root, parse_version)),
            METADATA: metadata_digest(metadata_file(root, parse_version)),
            OVERRIDES: text_sha256(override_file) if override_file else None}


def code_state(file: Path = Path(__file__), used: tuple = (".", "../parsers/data_paths.py")) -> dict:
    """코드의 커밋과, 커밋하지 않은 수정이 있는지. 저장소 밖으로 복사한 코드이거나 git 이 없으면 둘 다 None.
    file: 결과를 만든 코드 파일, used: 그 폴더에서 본 수정을 살필 경로. 생략하면 청킹 코드."""
    def git(*args) -> str | None:
        try:
            done = subprocess.run(["git", *args], cwd=file.resolve().parent, capture_output=True, encoding="utf-8")
        except OSError:
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    if git("ls-files", "--error-unmatch", file.name) is None:
        return {"commit": None, "uncommitted_changes": None}
    changed = git("status", "--porcelain", "--", *used)
    return {"commit": git("rev-parse", "HEAD"), "uncommitted_changes": None if changed is None else bool(changed)}


def write_record(path: Path, chunks: list, root: Path, parse_version: str | None, chunk_version: str | None,
                 sizes: dict, override_file: Path | None) -> Path:
    """방금 만든 구조 기반 청크(path)의 출처를 같은 폴더의 version.json 에 쓴다. inputs, output 은 baseline.json 과 같은 모양이다.
    만든 시각은 넣지 않는다: 같은 입력과 코드로 다시 만들면 기록도 같아야 한다."""
    record = {"parse_version": parse_version, "chunk_version": chunk_version, "method": chunks[0]["method"], **sizes, **code_state(),
              "inputs": input_digests(root, parse_version, override_file),
              "output": {CHUNKS: {"sha256": file_sha256(path), "chunks": len(chunks)}}}
    out = path.parent / P.CHUNK_RECORD
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return out


def record_problems(folder: Path, root: Path, parse_version: str | None, sizes: dict, override_file: Path | None) -> list[str]:
    """청크 폴더의 기록과 지금 주어진 것이 다른 곳. 같거나, 기록이 생기기 전에 만든 폴더면 빈 목록. 코드(commit)는 달라도 검사할 수 있어 견주지 않는다."""
    path = folder / P.CHUNK_RECORD
    if not path.exists():
        return []
    made = json.loads(path.read_text(encoding="utf-8"))
    was = {"parse_version": made["parse_version"], **{k: made[k] for k in sizes}, **made["inputs"], CHUNKS: made["output"][CHUNKS]["sha256"]}
    now = {"parse_version": parse_version, **sizes, **input_digests(root, parse_version, override_file),
           CHUNKS: file_sha256(folder / P.STRUCTURE_CHUNKS)}
    return [f"{k}: 만들 때 {str(was[k])[:24]}, 지금 {str(now[k])[:24]}" for k in now if was[k] != now[k]]


# ---------- 쪽 글의 덩어리와 표 ID ----------

def blocks_of(text: str):
    """쪽 글 -> [(종류, [(시작, 끝) 줄 …])]. 연속한 '|' 줄은 표 1개, 그 밖은 빈 줄로 나눈 문단."""
    out, cur, kind, pos = [], [], None, 0
    for line in text.split("\n"):
        k = None if not line.strip() else ("table" if line.startswith("|") else "text")
        if k != kind and cur:
            out.append((kind, cur))
            cur = []
        kind = k
        if k:
            cur.append((pos, pos + len(line)))
        pos += len(line) + 1
    if cur:
        out.append((kind, cur))
    return out


def bare(s: str) -> Counter:
    return Counter(c for c in s if c.isalnum())


def ordered(s: str) -> str:
    return "".join(c for c in s if c.isalnum())


def table_links(page: dict, blocks: list) -> list[tuple[str, int, float, bool]]:
    """[(표 ID, 이은 덩어리 번호, 일치도, 동점 여부)]. HTML 표의 글자가 가장 많이 들어 있는 마크다운 표에 잇는다.
    일치도 = HTML 표 글자(글자·숫자) 중 그 마크다운 표에 있는 비율. 맞은 글자 수(정수)가 같으면 글자 순서가 더 비슷한 쪽(SequenceMatcher), 그래도 같으면 순서가 가까운 쪽을 고른다.
    동점 여부 = 맞은 글자 수가 같고 글자 순서의 비슷함도 0.01 이내로 같아 순서로만 정한 연결."""
    where = [i for i, (k, _) in enumerate(blocks) if k == "table"]
    if not where:
        return []
    texts = {i: " ".join(page["text"][s:e] for s, e in blocks[i][1]).replace("<br>", " ") for i in where}
    have = {i: bare(texts[i]) for i in where}
    out = []
    for n, t in enumerate(page["tables"]):
        html = re.sub(r"<[^>]+>", " ", t["html"])
        want = bare(html)
        total = sum(want.values()) or 1
        hit = {i: sum((have[i] & want).values()) for i in where}   # 같은 HTML 표에서는 분모가 같으므로 맞은 글자 수(정수)로 비교한다
        top = max(hit.values())
        close = [i for i in where if hit[i] == top]
        seq = {i: 0.0 for i in close}
        if len(close) > 1:
            w = ordered(html)
            seq = {i: SequenceMatcher(None, w, ordered(texts[i]), autojunk=False).ratio() for i in close}
        best = max(close, key=lambda i: (round(seq[i], 2), -abs(where.index(i) - n)))
        tie = len(close) > 1 and sum(seq[i] >= seq[best] - 0.01 for i in close) > 1
        out.append((t["table_id"], best, round(hit[best] / total, 3), tie))   # 반올림은 출력할 때만
    return out


def table_ids(page: dict, blocks: list) -> dict[int, list[str]]:
    """덩어리 번호 -> 표 ID 목록 (table_links 의 결과를 덩어리별로 모은 것)."""
    out: dict[int, list[str]] = {}
    for tid, best, _, _ in table_links(page, blocks):
        out.setdefault(best, []).append(tid)
    return out


# ---------- span ----------

def size(segs: list) -> int:
    return sum(len(sep) + e - s for sep, _, s, e in segs) - (len(segs[0][0]) if segs else 0)


def render(pages: dict, segs: list) -> str:
    return "".join((sep if i else "") + pages[p]["text"][s:e] for i, (sep, p, s, e) in enumerate(segs))


def cut_span(text: str, s: int, e: int, limit: int, even: bool = False, small: int = 200) -> list[tuple[int, int]]:
    """[s, e) 를 limit 이하 조각으로 나눈다. 줄바꿈 > <br> > 빈칸 > 글자 수 순으로 자를 곳을 고른다.
    even=True 이면 앞에서 채우는 방식의 마지막 조각이 small 보다 짧을 때, 같은 조각 수 안에서 한도를 낮춰 마지막 조각이 짧지 않도록 다시 자른다."""
    def cut_all(lim: int) -> list[tuple[int, int]]:
        out, a = [], s
        while e - a > lim:
            cut = -1
            for mark in ("\n", "<br>", " "):
                k = text.rfind(mark, a + lim // 2, a + lim)
                if k > a:
                    cut = k
                    break
            if cut < 0:
                cut = a + lim
            out.append((a, cut))
            a = cut
            while a < e and text[a].isspace():
                a += 1
        if e > a:
            out.append((a, e))
        return out

    out = cut_all(limit)
    if even and len(out) >= 2 and out[-1][1] - out[-1][0] < small:
        n = len(out)
        for lim in range(limit - 10, -(-(e - s) // n) - 1, -10):       # 같은 조각 수를 지키는 가장 큰 한도부터 낮춰 본다
            cand = cut_all(lim)
            if len(cand) == n and cand[-1][1] - cand[-1][0] >= small:
                return cand
    return out


def record(info: dict, pages: dict, segs: list, extra: dict) -> dict:
    used = sorted({p for _, p, _, _ in segs})
    return {**info, "page_start": used[0], "page_end": used[-1], "pages": used, **extra,
            "spans": [[sep, p, s, e] for sep, p, s, e in segs]}


def dedup(chunks: list) -> list:
    """문서 안에서 본문과 맥락(제목 경로·요구사항 번호)이 똑같은 청크만(나뉜 표·요구사항의 조각은 제외) 하나로 합치고, 나온 쪽과 위치를 남긴다.
    본문이 같아도 제목 경로나 요구사항 번호가 다르면 합치지 않는다(맥락이 사라지지 않게). chunks = [(본문, 기록)]"""
    seen: dict[tuple, dict] = {}
    for body, c in chunks:
        key = ("".join(body.split()), tuple(c.get("heading_path", ())), tuple(c.get("req_codes", ())),
               c.get("parent_id"), c.get("part"), c.get("n_parts"))        # 나뉜 조각은 합치지 않아 조각 번호가 끊기지 않는다
        first = seen.get(key)
        if first is None:
            seen[key] = c
            continue
        first["also_pages"] = sorted({*first.get("also_pages", ()), *c["pages"]})
        first["also_spans"] = first.get("also_spans", []) + c["spans"]
        first["table_ids"] = sorted({*first["table_ids"], *c["table_ids"]})
    return list(seen.values())


def read_jsonl(path: Path) -> list:
    """jsonl 파일을 읽어 줄마다 dict 로 돌려준다 (파일을 바로 닫는다)."""
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def write(path: Path, chunks: list) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    # 줄바꿈을 CRLF 로 고정한다: 이미 넘긴 청크 파일(윈도우에서 만듦)과 리눅스에서 만든 파일이 바이트까지 같아야 색인이 같은 입력으로 본다
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    n = [c["n_chars"] for c in chunks]
    return (f"{path.name}: 청크 {len(n):,}개 | 길이 평균 {statistics.mean(n):.0f}, 중앙값 {statistics.median(n):.0f}, "
            f"최소 {min(n)}, 최대 {max(n)}")
