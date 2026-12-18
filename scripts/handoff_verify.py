"""인계 문서의 수치·스키마·함수 동작을 실제 파일로 다시 확인한다. 읽기만 하며 아무 파일도 쓰지 않는다(API 호출 없음).

사용(저장소 루트에서):
    python -I -X utf8 scripts/handoff_verify.py <데이터 폴더>
데이터 폴더에는 파싱_최종본/, chunks/, 공유자료/최종/ 이 있어야 한다. 원문은 출력하지 않고 개수·ID만 출력한다.
확인 항목: 1) 파일·레코드 수  2) JSON Schema 적합성  3) 청크 불변식  4) 표 ID 연결  5) 저장소 코드로 청크 재생성  6) 메타데이터 연결
           7) embedding_input 함수 실행  8) 토큰 길이(cl100k_base, 예비값)
"""
import csv
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src" / "chunking"))
import chunk_baseline as B  # noqa: E402
import chunk_common as C  # noqa: E402
import chunk_structure as S  # noqa: E402
import embedding_input as E  # noqa: E402

SCHEMAS = REPO / "docs" / "handoff" / "schemas"


FAILS = []  # 필수 검증 실패 목록(비어 있어야 종료 코드 0)


def rd(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def schema_check(label, recs, name):
    from jsonschema import Draft202012Validator
    v = Draft202012Validator(json.loads((SCHEMAS / name).read_text(encoding="utf-8")))
    bad = [i for i, r in enumerate(recs) if next(v.iter_errors(r), None) is not None]
    print(f"  {label}: {len(recs):,}건 중 스키마 위반 {len(bad)}건 ({name})" + (f", 첫 위반 줄 {bad[0] + 1}" if bad else ""))
    if bad: FAILS.append(f"스키마 위반 {label} {len(bad)}건")
    return bad


def meta_rows(root):
    """CSV 문자열을 document_metadata.schema.json 의 형식으로 바꾼다."""
    ints = {"budget_krw", "budget_page", "duration_days", "duration_page", "deadline_page", "g2b_budget_krw"}
    lists = {"domain", "tech_tags", "keywords"}
    out = []
    with open(root / "공유자료/최종/메타데이터_98건.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            d = {}
            for k, v in r.items():
                if v.strip() == "":
                    d[k] = None
                elif k in ints:
                    d[k] = int(v)
                elif k == "vat_included":
                    d[k] = {"true": True, "false": False}[v]
                elif k in lists:
                    d[k] = [x.strip() for x in v.split(";") if x.strip()]
                else:
                    d[k] = v
            out.append(d)
    return out


def main(root):
    import hashlib
    t0 = time.time()
    root = Path(root)
    pages = rd(root / "파싱_최종본/rfp_parsed_final.jsonl")
    tables = rd(root / "파싱_최종본/tables.jsonl")
    sc = rd(root / "chunks/structure_chunks.jsonl")
    bc = rd(root / "chunks/baseline_1000_200.jsonl")

    print("[0] 입력 파일 sha256 앞 16자")
    for rel in ("파싱_최종본/rfp_parsed_final.jsonl", "파싱_최종본/tables.jsonl", "chunks/structure_chunks.jsonl", "chunks/baseline_1000_200.jsonl", "공유자료/최종/메타데이터_98건.csv"):
        print(f"  {rel}: {hashlib.sha256((root / rel).read_bytes()).hexdigest()[:16]}")
    print("[1] 파일·레코드 수")
    dup = {p["doc_id"]: p["duplicate_of"] for p in pages if p["duplicate_of"]}
    live = [p for p in pages if not p["duplicate_of"]]
    print(f"  쪽 줄 {len(pages):,}, 문서 {len({p['doc_id'] for p in pages})}, 중복 문서 {dup}, 청킹 대상 {len({p['doc_id'] for p in live})}개 문서·{len(live):,}쪽")
    print(f"  표 {len(tables):,} (쪽 안 표 합계 {sum(len(p['tables']) for p in pages):,}), 표 ID 유일 {len({t['table_id'] for t in tables}):,}")
    print(f"  구조 기반 청크 {len(sc):,}, 기준 청크 {len(bc):,}")
    print(f"  쪽 글자 합(중복 문서 포함) {sum(len(p['text']) for p in pages):,}, 청킹 대상 {sum(len(p['text']) for p in live):,}")

    print("[2] JSON Schema 적합성 (docs/handoff/schemas)")
    schema_check("쪽", pages, "page_record.schema.json")
    schema_check("표", tables, "table_record.schema.json")
    schema_check("구조 기반 청크", sc, "chunk_structure.schema.json")
    schema_check("기준 청크", bc, "chunk_baseline.schema.json")
    meta = meta_rows(root)
    schema_check("메타데이터 98건(변환 후)", meta, "document_metadata.schema.json")

    print("[3] 청크 불변식")
    page_set = defaultdict(set)
    for p in pages:
        page_set[p["doc_id"]].add(p["page"])
    tid_all = {t["table_id"] for t in tables}
    for name, ch in (("구조 기반", sc), ("기준", bc)):
        n = [c["n_chars"] for c in ch]
        ids = Counter(c["chunk_id"] for c in ch)
        print(f"  {name}: chunk_id 중복 {sum(v > 1 for v in ids.values())}, 빈 text {sum(not c['text'].strip() for c in ch)}, "
              f"n_chars!=len(text) {sum(c['n_chars'] != len(c['text']) for c in ch)}, 본문 외 쪽 번호 {sum(not set(c['pages']) <= page_set[c['doc_id']] for c in ch)}, "
              f"없는 표 ID {sum(t not in tid_all for c in ch for t in c['table_ids'])}")
        print(f"    길이 평균 {statistics.mean(n):.1f}, 중앙값 {statistics.median(n)}, 최소 {min(n)}, 최대 {max(n)}, 1000자 초과 {sum(x > 1000 for x in n)}, 1800자 초과 {sum(x > 1800 for x in n)}, "
              f"n_chars<200 {sum(x < 200 for x in n)}, 문서 안 text 완전 일치 쌍 {sum(v - 1 for v in Counter((c['doc_id'], c['text']) for c in ch).values() if v > 1)}")
        print(f"    pages==range(page_start,page_end+1)인 청크 {sum(c['pages'] == list(range(c['page_start'], c['page_end'] + 1)) for c in ch):,}/{len(ch):,}, 청크 있는 표 ID {len({t for c in ch for t in c['table_ids']}):,}")
    body = [len(c["text"].split("\n", 1)[1]) for c in sc]
    print(f"  구조 기반 머리말 뗀 본문 200자 미만 {sum(x < 200 for x in body)}, 유형 {dict(Counter(c['chunk_type'] for c in sc))}")
    over = [c for c in sc if c["n_chars"] > 1000]
    print(f"  구조 기반 1000자 초과 {len(over)}개 중 requirement {sum(c['chunk_type'] == 'requirement' for c in over)}개")
    par = defaultdict(list)
    for c in sc:
        if c["parent_id"]:
            par[c["parent_id"]].append(c)
    split = {k: g for k, g in par.items() if any(x["part"] for x in g)}
    bad_par = sum(1 for g in split.values() if sorted(x["part"] or 0 for x in g) != list(range(1, len(g) + 1)) or {x["n_parts"] for x in g} != {len(g)})
    if bad_par: FAILS.append(f"나뉜 묶음 조각 번호 오류 {bad_par}")
    print(f"  parent_id 있는 청크 {sum(len(g) for g in par.values()):,}개/묶음 {len(par):,}개 중, 나뉜 묶음(part 있음) {len(split):,}개(조각 {sum(len(g) for g in split.values()):,}개), part가 1..n_parts로 이어지지 않는 나뉜 묶음 {bad_par}, part·n_parts 한쪽만 있는 청크 {sum(1 for c in sc if bool(c['part']) != bool(c['n_parts']))}")
    print(f"  parent_id 있으나 part 없는 청크(요구사항 1개짜리) {sum(1 for c in sc if c['parent_id'] and not c['part'])}, 제목 경로 빈 청크 {sum(not c['heading_path'] for c in sc)}, 번호 있는 requirement {sum(bool(c['req_codes']) for c in sc if c['chunk_type'] == 'requirement')}/{sum(c['chunk_type'] == 'requirement' for c in sc)}")
    print(f"  duplicate_doc_ids가 있는 청크 {sum(bool(c['duplicate_doc_ids']) for c in sc)} (문서 {sorted({c['doc_id'] for c in sc if c['duplicate_doc_ids']})})")
    hdr = sum(c["text"].startswith(f"[{c['doc_id']} | ") for c in sc)
    print(f"  머리말 '[doc_id | …]'로 시작하는 구조 기반 청크 {hdr:,}/{len(sc):,}; 기준 청크 중 '['+doc_id로 시작 {sum(c['text'].startswith('[' + c['doc_id']) for c in bc)}")

    pg_by_doc = defaultdict(dict)
    for p in live:
        pg_by_doc[p["doc_id"]][p["page"]] = p
    bad_s = sum(c["text"] != S.header({"doc_id": c["doc_id"], "org": c["org"], "biz": c["biz"]}, c["heading_path"], c["req_codes"]) + "\n" + C.render(pg_by_doc[c["doc_id"]], c["spans"]) for c in sc)
    bad_b = sum(c["text"] != C.render(pg_by_doc[c["doc_id"]], c["spans"]) for c in bc)
    if bad_s or bad_b: FAILS.append(f"text 재구성 불일치 구조 {bad_s}, 기준 {bad_b}")
    print(f"  text 재구성: 구조 기반 text != header()+'\\n'+render(spans) 인 청크 {bad_s}, 기준 text != render(spans) 인 청크 {bad_b}")
    print(f"  pages가 page_start..page_end의 연속 범위가 아닌 청크: 구조 기반 {sum(c['pages'] != list(range(c['page_start'], c['page_end'] + 1)) for c in sc)}, 기준 {sum(c['pages'] != list(range(c['page_start'], c['page_end'] + 1)) for c in bc)}; spans의 쪽 집합 == pages 인 청크: 구조 기반 {sum(sorted({x[1] for x in c['spans']}) == c['pages'] for c in sc):,}, 기준 {sum(sorted({x[1] for x in c['spans']}) == c['pages'] for c in bc):,}")

    print("[4] 표 ID 연결(chunk_common.table_links 를 쪽마다 다시 계산)")
    tot = tie = exact = lt9 = lt8 = weak = weak_same_count = 0
    for p in live:
        blocks = C.blocks_of(p["text"])
        links = C.table_links(p, blocks)
        n_md = sum(1 for k, _ in blocks if k == "table")
        for n, (_, best, score, t) in enumerate(links):
            tot += 1
            tie += t
            exact += score == 1.0
            lt9 += score < 0.9
            lt8 += score < 0.8
            if score < 0.9 or t:
                weak += 1
    print(f"  연결 {tot:,}개: 일치도 1.0 {exact:,}, 0.9 미만 {lt9}, 0.8 미만 {lt8}, 1·2위 동점 {tie}, 0.9 미만이거나 동점(check_rules의 '약한 연결') {weak}")

    print("[5] 저장소 코드(src/chunking)로 청크를 다시 만들어 저장된 파일과 비교 (메모리 안에서만, 파일 쓰기 없음)")
    stored_s, stored_b = defaultdict(list), defaultdict(list)
    for c in sc:
        stored_s[c["doc_id"]].append(c)
    for c in bc:
        stored_b[c["doc_id"]].append(c)
    docs = C.load(root)
    S.OVERRIDES.clear()
    ds = sum(S.chunk_doc(i, p) != stored_s[i["doc_id"]] for i, p in docs)
    db = sum(B.chunk_doc(i, p, 1000, 200) != stored_b[i["doc_id"]] for i, p in docs)
    print(f"  경계 판정 파일(boundary_overrides.csv) 없이: 구조 기반 다른 문서 {ds}/{len(docs)}, 기준 다른 문서 {db}/{len(docs)} (S.OVERRIDE_FILE={S.OVERRIDE_FILE.relative_to(REPO).as_posix()}, 존재 {S.OVERRIDE_FILE.exists()})")
    ov_path = REPO / "docs" / "chunking" / "boundary_overrides.csv"
    if ov_path.exists():
        S.OVERRIDES.update(S.load_overrides(ov_path))
        ds2 = sum(S.chunk_doc(i, p) != stored_s[i["doc_id"]] for i, p in docs)
        print(f"  docs/chunking/boundary_overrides.csv({len(S.OVERRIDES)}건)를 읽히면: 구조 기반 다른 문서 {ds2}/{len(docs)}")

    print("[6] 메타데이터 연결")
    ids_m = {m["doc_id"] for m in meta}
    ids_c = {c["doc_id"] for c in sc}
    print(f"  청크 문서 {len(ids_c)}, 메타데이터 98건 문서 {len(ids_m)}, 차집합 {sorted(ids_c ^ ids_m)}")
    mm = {m["doc_id"]: m for m in meta}
    print(f"  청크의 org/biz/file_name이 메타데이터 agency/project_name/file_name과 다른 청크 {sum(c['org'] != mm[c['doc_id']]['agency'] or c['biz'] != mm[c['doc_id']]['project_name'] or c['file_name'] != mm[c['doc_id']]['file_name'] for c in sc)}")
    for name in ("공유자료/메타데이터_100건.csv", "공유자료/최종/메타데이터_100건.csv", "공유자료/최종/메타데이터_98건.csv"):
        with open(root / name, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        print(f"  {name}: {len(rows)}행, 열 {len(rows[0])}, doc_id 예 {rows[0]['doc_id']}~{rows[-1]['doc_id']}, 청크와 같은 R형식 {all(r['doc_id'].startswith('R') for r in rows)}")
    print("  채움 수(98건):", {k: sum(m[k] not in (None, []) for m in meta) for k in meta[0]})

    print("[7] embedding_input 실행")
    ch = E.read_chunks(root / "chunks/structure_chunks.jsonl")
    rec = E.to_records(ch)
    if not ch or not rec: FAILS.append("임베딩 검증 대상 레코드 없음"); print("  레코드 없음"); return
    bt = list(E.batches(rec, 100))
    pg = E.parent_group(ch)
    print(f"  read_chunks {len(ch):,}, to_records {len(rec):,}(키 {sorted(rec[0])}, metadata 키 {len(rec[0]['metadata'])}개), batches(100) {len(bt)}묶음(마지막 {len(bt[-1])}개), parent_group {len(pg):,}묶음")
    print(f"  metadata에 없는 청크 항목: {sorted(set(ch[0]) - set(E.META_KEYS))}")
    print(f"  metadata 값이 list인 키: {[k for k in E.META_KEYS if isinstance(rec[0]['metadata'][k], list)]}")
    print(f"  to_records(기준 파일) metadata의 구조 기반 전용 키 값: {[(k, v) for k, v in E.to_records(E.read_chunks(root / 'chunks/baseline_1000_200.jsonl'))[0]['metadata'].items() if k in ('chunk_type', 'heading_path', 'req_codes', 'parent_id', 'part', 'n_parts')]}")

    print("[8] 토큰 길이 (tiktoken cl100k_base, 예비값)")
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        for name, chs in (("구조 기반", sc), ("기준", bc)):
            tk = sorted(len(enc.encode_ordinary(c["text"])) for c in chs)
            pct = lambda q: tk[min(len(tk) - 1, int(round(q * (len(tk) - 1))))]
            print(f"  {name}: 평균 {statistics.mean(tk):.1f}, 중앙값 {int(statistics.median(tk))}, 최대 {tk[-1]}, P95 {pct(.95)}, P99 {pct(.99)}, 합계 {sum(tk):,}, 8191 초과 {sum(x > 8191 for x in tk)}")
    except ImportError:
        print("  tiktoken 미설치로 건너뜀")
    print(f"완료 {time.time() - t0:.0f}초")


if __name__ == "__main__":
    main(sys.argv[1])
    print("필수 검증 실패:", FAILS or "없음")
    raise SystemExit(1 if FAILS else 0)
