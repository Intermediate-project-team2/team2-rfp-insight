"""기준선 청킹: 고정 길이 1000자, 겹침 200자 (비교의 기준선).

- 문단(빈 줄) 단위로 모아 SIZE 글자까지 채운다. 청크 길이는 항상 SIZE 이하다.
- 다음 청크는 앞 청크 끝을 최대 OVERLAP 만큼 겹쳐 시작한다(다음 본문이 들어갈 자리를 먼저 확보).
- 긴 문단은 줄 > <br> > 빈칸 경계에서 자른다.
- 표를 따로 다루지 않는다. 표가 잘리는 정도는 check_chunks.py 가 잰다. (비교용이며 검색에는 structure_chunks.jsonl 을 쓴다)

사용: python -I -X utf8 src/chunking/chunk_baseline.py <데이터 폴더> [SIZE] [OVERLAP] [--parse-version 이름] [--chunk-version 이름]
출력: data/processed/baseline_<SIZE>_<OVERLAP>.jsonl (--chunk-version 을 주면 data/processed/chunks/<버전>/)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

SEP = "\n\n"
SIZE = 1000                                             # 청크 길이 상한
OVERLAP = 200                                           # 앞 청크와 겹치는 길이의 상한


def tail(pages: dict, segs: list, n: int) -> list:
    """segs 끝에서 n 글자 이내를 span 그대로 돌려준다. 조각 중간이면 빈칸 뒤에서 시작한다."""
    out, need = [], n
    for _, p, s, e in reversed(segs):
        if need <= 0:
            break
        if e - s + len(SEP) <= need:
            out.append((SEP, p, s, e))
            need -= e - s + len(SEP)
            continue
        text, k = pages[p]["text"], max(e - need, s)  # 조각 시작보다 앞으로 가지 않게
        while k < e and not text[k - 1].isspace():
            k += 1
        while k < e and text[k].isspace():
            k += 1
        if k < e:
            out.append((SEP, p, k, e))
        break
    return out[::-1]


def chunk_doc(info: dict, pages: dict, limit: int, overlap: int) -> list:
    units, tables = [], {}
    for p, page in pages.items():
        blocks = C.blocks_of(page["text"])
        ids = C.table_ids(page, blocks)
        for i, (_, lines) in enumerate(blocks):
            s, e = lines[0][0], lines[-1][1]
            if i in ids:
                tables.setdefault(p, []).append((s, e, ids[i]))
            units += [(SEP, p, a, b) for a, b in C.cut_span(page["text"], s, e, limit)]

    out, cur, new = [], [], 0

    def flush():
        if not new:
            return
        tids = sorted({t for _, p, s, e in cur for a, b, ts in tables.get(p, []) if s < b and a < e for t in ts})
        body = C.render(pages, cur)
        out.append((body, C.record(info, pages, cur, {"table_ids": tids, "text": body, "n_chars": len(body),
                                                      "method": "baseline_1000_200_v2"})))

    for u in units:
        length = u[3] - u[2]
        if cur and C.size(cur) + len(SEP) + length > limit:
            flush()
            cur = tail(pages, cur, min(overlap, max(limit - length - len(SEP), 0)))
            new = 0
        cur.append(u)
        new += 1
    flush()
    chunks = C.dedup(out)
    for i, c in enumerate(chunks):
        c["chunk_id"] = f"{info['doc_id']}#{i:04d}"
    return chunks


def main(root: Path, limit: int = SIZE, overlap: int = OVERLAP, parse_version: str | None = None, chunk_version: str | None = None) -> Path:
    """parse_version = 읽을 파싱본, chunk_version = 쓸 버전 폴더. 생략하면 기준 최종본을 읽어 data/processed 에 쓴다."""
    path = C.out_dir(root, parse_version, chunk_version) / f"baseline_{limit}_{overlap}.jsonl"       # 기본값이면 data_paths 의 BASELINE_CHUNKS
    C.keep_existing(path, chunk_version)
    print(C.write(path, [c for info, pages in C.load(root, parse_version) for c in chunk_doc(info, pages, limit, overlap)]))
    return path


if __name__ == "__main__":
    a = C.arguments(__doc__, "limit", "overlap")
    main(a.root, *C.given(a.limit, a.overlap), parse_version=a.parse_version, chunk_version=a.chunk_version)
