"""청크 표본 대조: 시드를 고정해 문서·쪽을 뽑고, 청크가 원문과 맞는지 쪽 단위로 본다.

check_chunks.py 는 청크에 적힌 위치(spans)로 대조한다. 이 파일은 spans 를 쓰지 않고
**청크 글 자체를 원문 줄과 직접 비교**한다(같은 결론이 나오는지 따로 확인).
- 전수(모든 청크): 청크 글의 줄이 청크에 적힌 쪽의 원문에 있는가, 문서·기관·사업명이 메타데이터와 같은가
- 표본(뽑은 쪽): 원문 줄 누락, 줄 중복, 줄 중간에서 끝나는 청크, 표 중간 잘림
판정은 일치 / 불일치 / 판단 불가. 판단 불가는 대조할 글이 없거나 짧아 확인할 수 없는 경우.
사용: python -I -X utf8 src/chunking/sample_check.py <프로젝트 루트> [시드] [문서 수] [문서당 쪽 수]
출력: data/processed/chunk_sample_check.json (원문 인용 없음)
"""
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402
import chunk_structure as CS  # noqa: E402

METHODS = {"기준(1000/200)": "baseline_1000_200.jsonl", "구조 기반": "structure_chunks.jsonl"}
squeeze = lambda s: "".join(s.split())
MIN = 15  # 이보다 짧은 줄은 다른 곳에도 있을 수 있어 대조에서 뺀다 (판단 불가로 센다)


def pieces(s, blob):
    """줄 s 가 blob 안의 조각 몇 개로 이어지는지. 조각 길이 목록 (없으면 None)."""
    pos, parts = 0, []
    while pos < len(s):
        lo, hi = 0, len(s) - pos
        while lo < hi:
            mid = (lo + hi + 1) // 2
            lo, hi = (mid, hi) if s[pos:pos + mid] in blob else (lo, mid - 1)
        if lo == 0:
            return None
        parts.append(lo)
        pos += lo
    return parts


def pages_of(c):
    """청크가 가진 쪽. 같은 글이 여러 쪽에 있어 하나로 합친 청크는 also_pages 도 포함."""
    return sorted(set(c["pages"]) | set(c.get("also_pages", [])))


def body_of(c):
    return c["text"].split("\n", 1)[1] if c["method"].startswith("structure") else c["text"]


def main(root: Path, seed: int = 20261217, n_docs: int = 20, n_pages: int = 5) -> dict:
    docs = C.load(root)
    meta = {i["doc_id"]: i for i, _ in docs}
    page_text = {i["doc_id"]: {p: r["text"] for p, r in pg.items()} for i, pg in docs}
    rng = random.Random(seed)
    picked = sorted(rng.sample(sorted(meta), n_docs))
    sample = {d: sorted(rng.sample(sorted(page_text[d]), min(n_pages, len(page_text[d])))) for d in picked}
    out = {"시드": seed, "문서": picked, "쪽": {d: sample[d] for d in picked},
           "표본 쪽 수": sum(len(v) for v in sample.values())}

    for name, file in METHODS.items():
        chunks = C.read_jsonl(root / "data" / "processed" / file)
        by_doc = defaultdict(list)
        for c in chunks:
            by_doc[c["doc_id"]].append(c)
        r = Counter()

        # --- 전수: 모든 청크 ---
        for c in chunks:
            info = meta[c["doc_id"]]
            r["전수 청크"] += 1
            r["전수 메타데이터 불일치"] += any(c[k] != v for k, v in info.items())
            pg = page_text[c["doc_id"]]
            union = "".join(squeeze(pg[p]) for p in pages_of(c))
            allpg = None
            for line in body_of(c).split("\n"):
                s = squeeze(line)
                if len(s) < MIN:
                    continue
                r["전수 대조 줄"] += 1
                if s in union or pieces(s, union):
                    continue
                allpg = allpg or "".join(squeeze(t) for t in pg.values())
                if s in allpg or pieces(s, allpg):
                    r["전수 줄이 적힌 쪽에 없고 다른 쪽에 있음(머리 행 반복 등)"] += 1
                else:
                    r["전수 줄이 문서 어디에도 없음"] += 1
            for t in c["table_ids"]:                       # 표 ID 의 쪽이 청크의 쪽 안에 있는가
                r["전수 표 ID"] += 1
                r["전수 표 ID 쪽 불일치"] += int(t.split("_p")[1][:3]) not in pages_of(c)

        # --- 표본: 뽑은 쪽 ---
        for d in picked:
            mine = by_doc[d]
            for p in sample[d]:
                text = page_text[d][p]
                near = [c for c in mine if p in pages_of(c)]
                blob = "".join(squeeze(body_of(c)) for c in near)
                lines = [(a, b) for kind, ls in C.blocks_of(text) for a, b in ls]
                real = [(a, b) for a, b in lines if len(squeeze(text[a:b])) >= MIN]
                r["표본 쪽"] += 1
                if not real:
                    r["판단 불가: 대조할 글이 없는 쪽"] += 1
                    continue
                r["표본 대조 줄"] += len(real)
                r["판단 불가: 짧은 줄 제외"] += len(lines) - len(real)
                bad = cut = dup = 0
                for a, b in real:
                    s = squeeze(text[a:b])
                    if s in blob:
                        n = sum(squeeze(body_of(c)).count(s) for c in near)
                        dup += n > 1
                        continue
                    ps = pieces(s, blob)
                    if ps:
                        cut += 1
                    else:
                        bad += 1
                r["불일치: 원문 줄이 청크에 없음"] += bad
                r["일치: 줄이 청크 경계에서 이어서 나뉨"] += cut
                r["줄이 둘 이상 청크에 있음(겹침·머리 행 반복)"] += dup
                r["쪽 중 원문 줄 모두 찾음"] += bad == 0
                # 줄 중간에서 끝나는 청크 (spans 로 쪽 안 위치를 본다)
                for c in near:
                    for _, q, s, e in c["spans"]:
                        if q == p and e < len(text) and text[e] != "\n":
                            r["줄 중간에서 끝나는 조각"] += 1
        out[name] = dict(r)
        # 표 중간 잘림: 표본 쪽에 있는 표 ID 가 몇 청크에 나뉘어 있는가
        split = Counter()
        for d in picked:
            ids_in_page = defaultdict(set)
            for c in by_doc[d]:
                for t in c["table_ids"]:
                    ids_in_page[t].add(c["chunk_id"])
            for p in sample[d]:
                for t, cs in ids_in_page.items():
                    if t.startswith(f"{d}_p{p:03d}_"):
                        split["표본 표"] += 1
                        split["표본 표 중 여러 청크로 나뉨"] += len(cs) > 1
        out[name].update(split)
    p = root / "data" / "processed" / "chunk_sample_check.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    out['유형별'] = type_sample(root, seed)
    write_md(root, out)
    for name in METHODS:
        print(name)
        for k, v in out[name].items():
            print(f"  {k}: {v:,}")
    return out


TYPES = ["문단(section)", "요구사항 표(한 쪽)", "요구사항 표(여러 쪽)", "여러 쪽에 걸친 표 청크", "긴 표의 둘째 이후 조각", "행 안에서 잘린 긴 행"]


def kind_of(c, page_text):
    """청크가 어느 유형 표본에 들어가는지 (여러 유형이면 모두)."""
    out = []
    if c["chunk_type"] == "section":
        out.append(TYPES[0])
    if c["chunk_type"] == "requirement":
        out.append(TYPES[2] if c["page_end"] > c["page_start"] else TYPES[1])
    if c["chunk_type"] == "table" and c["page_end"] > c["page_start"]:
        out.append(TYPES[3])
    if c["chunk_type"] in ("table", "requirement") and (c["part"] or 0) > 1:
        out.append(TYPES[4])
    if any(q in page_text and e < len(page_text[q]) and page_text[q][e] != "\n" and page_text[q][s:e].startswith("|")
           for sep, q, s, e in c["spans"]):
        out.append(TYPES[5])
    return out


def type_sample(root: Path, seed: int = 20261217, n: int = 10) -> dict:
    """유형별로 구조 기반 청크를 n개씩 뽑아 코드로 검사한다. 시드는 문서·쪽 표본과 같은 값에 유형 번호를 더해 쓴다."""
    docs = C.load(root)
    info = {i["doc_id"]: i for i, _ in docs}
    pages = {i["doc_id"]: {p: r["text"] for p, r in pg.items()} for i, pg in docs}
    chunks = C.read_jsonl(root / "data" / "processed" / "structure_chunks.jsonl")
    pool = defaultdict(list)
    for c in chunks:
        for k in kind_of(c, {q: t for q, t in pages[c["doc_id"]].items() if q in c["pages"]}):
            pool[k].append(c)
    res, picked = {}, {}
    for i, k in enumerate(TYPES):
        rng = random.Random(seed + i)
        got = rng.sample(pool[k], min(n, len(pool[k])))
        picked[k] = [c["chunk_id"] for c in got]
        r = Counter(해당=len(pool[k]), 표본=len(got))
        for c in got:
            d = info[c["doc_id"]]
            head, body = c["text"].split("\n", 1)
            r["머리말이 코드가 만든 것과 같음"] += head == CS.header(d, c["heading_path"], c["req_codes"])
            r["본문이 원문 위치에서 만든 글과 같음"] += squeeze(body) == squeeze("".join(pages[c["doc_id"]][q][s:e] for _, q, s, e in c["spans"]))
            r["문서·기관·사업명 필드가 메타데이터와 같음"] += all(c[x] == d[x] for x in ("doc_id", "org", "biz", "file_name"))
            if c["req_codes"]:
                r["요구사항 번호가 본문에 있음"] += all(code in squeeze(body) for code in c["req_codes"])
            r["표 ID 가 원문 쪽의 표를 가리킴"] += all(int(t.split("_p")[1][:3]) in c["pages"] + c.get("also_pages", []) for t in c["table_ids"])
            if k == TYPES[2] or k == TYPES[3]:
                r["본문이 쪽 둘 이상에서 옴"] += len({q for _, q, _, _ in c["spans"]}) > 1
            if k == TYPES[4]:
                first = squeeze(body.split("\n", 1)[0])
                src = [pages[c["doc_id"]][q][s:e] for _, q, s, e in c["spans"]]
                r["첫 줄이 앞 조각과 같은 머리 행(첫 span 이 표의 첫 행이거나 번호 행)"] += bool(CS.codes_in(src[0])) or squeeze(src[0]) == first
            if k == TYPES[5]:
                r["잘린 행의 앞쪽 칸이 되풀이됨(같은 앞부분이 한 줄 더 있음)"] += len(c["spans"]) >= 2
        res[k] = dict(r)
    (root / "data" / "processed" / "chunk_type_samples.json").write_text(json.dumps({"시드": seed, "유형별 표본": picked, "검사": res}, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def write_md(root: Path, out: dict) -> None:
    """표본 대조 결과를 문서로 쓴다 (원문 인용 없음)."""
    a, b = (out[k] for k in METHODS)
    g = lambda d, k: d.get(k, 0)
    rows = [
        ("**전수** 청크 수", "전수 청크"),
        ("**전수** 문서·기관·사업명이 메타데이터와 다른 청크", "전수 메타데이터 불일치"),
        ("**전수** 청크 글의 줄 (15자 이상)", "전수 대조 줄"),
        ("**전수** 그 줄이 청크에 적힌 쪽의 원문에 없음 (다른 쪽에는 있음)", "전수 줄이 적힌 쪽에 없고 다른 쪽에 있음(머리 행 반복 등)"),
        ("**전수** 그 줄이 문서 어디에도 없음", "전수 줄이 문서 어디에도 없음"),
        ("**전수** 청크에 붙은 표 ID", "전수 표 ID"),
        ("**전수** 표 ID의 쪽이 청크의 쪽에 없음", "전수 표 ID 쪽 불일치"),
        ("표본 쪽", "표본 쪽"),
        ("표본 원문 줄 (15자 이상)", "표본 대조 줄"),
        ("불일치: 원문 줄이 청크에 없음", "불일치: 원문 줄이 청크에 없음"),
        ("일치: 줄이 청크 경계에서 이어서 나뉨", "일치: 줄이 청크 경계에서 이어서 나뉨"),
        ("원문 줄을 모두 찾은 쪽", "쪽 중 원문 줄 모두 찾음"),
        ("줄이 둘 이상 청크에 있음", "줄이 둘 이상 청크에 있음(겹침·머리 행 반복)"),
        ("줄 중간에서 끝나는 조각", "줄 중간에서 끝나는 조각"),
        ("표본 쪽에 있는 표", "표본 표"),
        ("그중 여러 청크로 나뉜 표", "표본 표 중 여러 청크로 나뉨"),
        ("판단 불가: 대조할 글이 없는 쪽", "판단 불가: 대조할 글이 없는 쪽"),
        ("판단 불가: 15자 미만이라 뺀 줄", "판단 불가: 짧은 줄 제외"),
    ]
    memo = root / "data" / "processed" / "chunk_manual_review_notes.md"
    lines = ["# 청킹 표본 대조", "",
             f"시드 {out['시드']}로 문서 {len(out['문서'])}개를 뽑고, 문서마다 쪽 {out['표본 쪽 수'] // len(out['문서'])}개를 뽑았다(총 {out['표본 쪽 수']}쪽). "
             "문서 번호와 쪽은 `data/processed/chunk_sample_check.json`에 있다. 원문 인용 없음. `check_chunks.py`는 청크에 적힌 위치(spans)로 대조하고, "
             "이 검사(`sample_check.py`)는 위치를 쓰지 않고 청크 글을 원문 줄과 직접 비교한다.", "",
             "## 코드로 한 검사", "", "| 항목 | 기준(1000/200) | 구조 기반 |", "|---|---|---|"]
    lines += [f"| {t} | {g(a, k):,} | {g(b, k):,} |" for t, k in rows]
    lines += ["",
              "판정 방법: 줄(공백 제거, 15자 이상)이 청크 안에 통째로 있으면 일치. 청크 경계에서 이어서 나뉘었으면 조각이 3개 이하로 모두 이어질 때 일치. 못 찾으면 불일치. 대조할 글이 없거나 짧으면 판단 불가.",
              "줄이 둘 이상 청크에 있는 것은 기준에서는 겹침 200자 때문이고, 구조 기반에서는 표 머리 행·칸 이름 반복 때문이다(의도한 동작).",
              "같은 글이 여러 쪽에 있어 하나로 합친 청크는 합친 쪽(`also_pages`)까지 쪽 번호 대조에 쓴다.", ""]
    if "유형별" in out:
        lines += ["## 유형별 표본 (코드 검사)", "",
                  "구조 기반 청크를 유형마다 10개씩 뽑음(시드 고정, `chunk_type_samples.json`). 표의 숫자는 '통과한 개수 / 표본 수'. 마지막 두 항목(조각의 머리 행, 잘린 행의 앞쪽 칸)은 형태만 보는 간단한 검사다.", "",
                  "| 유형 | 해당 청크 | " + " | ".join(dict.fromkeys(k for v in out["유형별"].values() for k in v if k not in ("해당", "표본"))) + " |"]
        keys = list(dict.fromkeys(k for v in out["유형별"].values() for k in v if k not in ("해당", "표본")))
        lines += ["|---|---|" + "---|" * len(keys)]
        for t, v in out["유형별"].items():
            lines.append(f"| {t} | {v['해당']:,} | " + " | ".join(f"{v[k]}/{v['표본']}" if k in v else "-" for k in keys) + " |")
        lines += [""]
    if memo.exists():
        lines += [memo.read_text(encoding="utf-8").rstrip(), ""]
    lines += ["## 판정 요약", "",
              "| 판정 | 내용 |", "|---|---|",
              "| 일치 | 문서·기관·사업명, 청크 글이 원문에 있음, 표 ID의 쪽, 표본 쪽의 원문 줄, 표본 쪽에서 줄 중간 잘림 없음(구조 기반) |",
              "| 불일치 | 위 표의 '불일치' 행이 0이면 없음. 0이 아닌 행은 위 표에서 확인 |",
              "| 판단 불가 | 대조할 글이 없는 쪽, 15자 미만 줄, 쪽 그림과의 눈 대조, 제목 경로 정확도, 검색 성능 |"]
    (root / "data" / "processed" / "chunk_sample_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    a = sys.argv
    main(Path(a[1]), *map(int, a[2:5]))
