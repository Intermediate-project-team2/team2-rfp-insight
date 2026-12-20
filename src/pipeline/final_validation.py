"""최종 검증 모음: 기준선 대조(이력 보존), 재현 지표 4종, 임베딩 입력 전수 검증, 메타데이터 연결 검증.

실제 임베딩 API는 호출하지 않는다. 함수는 읽기 전용(결과는 반환값으로만 돌려주고, 파일은 쓰지 않는다).
사용: 노트북에서 import 해서 쓰거나, 파이프라인 단계로 `python -I -X utf8 src/pipeline/final_validation.py <데이터 루트>`
(임베딩 입력 전수 검증 → improvement/embedding_input_validation.json 에 건수만 적고, 통과하지 못하면 종료 코드 1).
"""
import csv
import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path


def sha(p, n=16):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:n]


def read_jsonl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


# 1. 기준선 대조 ---------------------------------------------------------------------------
HASH_FIELDS = ("chunk_sha256", "override_sha256", "source_sha256")   # 변경 기록이 적어 둔 입력·산출물 해시(앞 16자)


def compare_metrics(log_rows, measures, revisions, current_hashes=None):
    """이력표 기대값과 지금 잰 값을 견준다. 어긋난 줄마다 변경 기록(revisions)이 있어야 '설명됨'이다.

    반환: 일치 수, 설명된 어긋남 목록, 설명 없는 어긋남 목록. 이력표는 고치지 않는다.
    기록은 (오류 ID, measure_key, previous_value, current_value)가 어긋남과 같아야 인정한다.
    current_hashes: {"chunk_sha256": 지금 구조 청크 해시, "override_sha256": 지금 판정 파일 해시, "source_sha256": 지금 파싱 최종본 해시}(앞 16자).
    변경 기록에 해시가 적혀 있으면 지금 값과 같아야 인정한다(청크·판정이 또 바뀌었으면 낡은 기록). 지금 값을 주지 않았는데 기록에 해시가 있으면 확인할 수 없으므로 인정하지 않는다.
    """
    current_hashes = current_hashes or {}
    explained, unexplained, ok = [], [], 0
    rv = {(r["issue_id"], r["metric_name"]): r for r in revisions}
    for r in log_rows:
        key = r.get("measure_key", "").strip()
        if not key:
            continue
        want = json.loads(r["expected_after"])
        got = measures.get(key, "<없음>")
        if got == want:
            ok += 1
            continue
        rec = rv.get((r["오류 ID"], key))
        item = {"issue_id": r["오류 ID"], "metric": key, "previous_value": want, "current_value": got}
        hash_ok = bool(rec) and all(not (rec.get(h) or "").strip() or rec[h].strip() == current_hashes.get(h) for h in HASH_FIELDS)
        if rec and hash_ok and json.loads(rec["previous_value"]) == want and json.loads(rec["current_value"]) == got and rec["reason"].strip():
            item["review_status"] = rec["review_status"]
            item["reason_type"] = rec["reason_type"]
            explained.append(item)
        else:
            unexplained.append(item)
    return {"matched": ok, "explained": explained, "unexplained": unexplained}


# 2. 재현 지표 4종 -------------------------------------------------------------------------
def reproduction_indicators(work, confirmed, before_hashes):
    """비교 목적별로 나눈 동일 여부. work=이번 실행 루트, confirmed=확정본 루트, before_hashes=수정 전 해시(전체 64자)."""
    def full(p):
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    out = {}
    for name, rel in (("baseline_reproduction_identical", "chunks/baseline_1000_200.jsonl"),
                      ("structure_reproduction_identical", "chunks/structure_chunks.jsonl"),
                      ("parsed_source_identical", "파싱_최종본/rfp_parsed_final.jsonl")):
        a, b = full(Path(work) / rel), full(Path(confirmed) / rel)
        out[name] = {"identical": a == b, "this_run_sha256_16": a[:16], "confirmed_sha256_16": b[:16], "file": rel}
    for name, f in (("before_after_baseline_identical", "baseline_1000_200.jsonl"), ("before_after_structure_identical", "structure_chunks.jsonl")):
        a = full(Path(work) / "chunks" / f)
        out[name] = {"identical": a == before_hashes.get(f), "after_sha256_16": a[:16], "before_sha256_16": (before_hashes.get(f) or "")[:16], "file": f}
    return out


# 3. 임베딩 입력 전수 검증 ------------------------------------------------------------------
def load_embedding_input(path):
    spec = importlib.util.spec_from_file_location("embedding_input", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _table_doc(tid, valid_table_ids):
    """표 ID 가 속한 문서. valid_table_ids 가 {표 ID: 문서}이면 그 값, 집합이면 ID 앞머리('R001_p005_t01' → 'R001')."""
    if isinstance(valid_table_ids, dict):
        return valid_table_ids.get(tid)
    return tid.split("_")[0] if isinstance(tid, str) and "_" in tid else None


def validate_embedding_inputs(records, chunks, ei, valid_doc_ids, valid_table_ids, page_counts, limit_tokens=8191):
    """embedding_input.to_records 결과(id/text/metadata)를 원본 청크와 맞춰 전수 검사한다. API 호출 없음.

    검사: 필수 키 · id(비어 있지 않음·중복 없음·원본 청크에 있음) · 원본 청크가 레코드에 빠짐없이 있음(공백뿐인 청크 제외)
          · 본문이 원본 청크 text 와 같음 · 메타데이터 키·doc_id(메타데이터 98건에 있음, 청크와 같음)
          · pages 가 1 이상의 정수 목록이고 page_start/page_end 와 맞음 · spans 모양 · 표 ID 가 있고 같은 문서 소속
          · part·n_parts 가 1 이상의 정수이고 part ≤ n_parts · 같은 parent_id 조각의 n_parts 가 조각 수·part 번호(1..n)와 같음.
    valid_table_ids: 표 ID 집합 또는 {표 ID: 문서 ID}. 집합이면 ID 앞머리(R001_…)로 문서를 가린다.
    ready_for_embedding 은 오류 0건 · 입력이 비어 있지 않음 · 토큰 한도 초과 0건일 때만 True 다.
    token_check 는 'MEASURED'(tiktoken 실측) 또는 'ESTIMATED'(라이브러리가 없어 글자 수×3 상한으로 추정)이며, 추정 통과는 실측 통과와 같지 않다.
    입력이 비어 있어도 예외를 내지 않고 ready_for_embedding False 와 reasons 를 돌려준다."""
    ids, bad = Counter(), Counter()
    meta_keys = set(ei.META_KEYS)
    chunk_by_id = {c.get("chunk_id"): c for c in chunks if isinstance(c, dict)}
    reasons = []
    if not records:
        reasons.append("임베딩 입력 레코드가 비어 있음")
    if not chunks:
        reasons.append("원본 청크가 비어 있음")
    group = {}                                   # parent_id -> [(part, n_parts)]
    for r in records:
        if not isinstance(r, dict) or not {"id", "text", "metadata"} <= set(r):
            bad["missing_fields"] += 1
            continue
        i, t, m = r["id"], r["text"], r["metadata"]
        if not isinstance(i, str) or not i.strip():
            bad["invalid_id"] += 1
        else:
            ids[i] += 1
        if not isinstance(t, str) or not t.strip():
            bad["invalid_text"] += 1
        c = chunk_by_id.get(i) if isinstance(i, str) else None
        if c is None:
            bad["id_not_in_chunks"] += 1
        elif isinstance(t, str) and c.get("text") != t:
            bad["text_mismatch"] += 1
        if not isinstance(m, dict):
            bad["invalid_metadata"] += 1
            continue
        if set(m) != meta_keys:
            bad["metadata_key_mismatch"] += 1
        doc = m.get("doc_id")
        if doc not in valid_doc_ids:
            bad["doc_id_not_in_metadata"] += 1
        if c is not None and c.get("doc_id") != doc:
            bad["doc_id_mismatch_chunk"] += 1
        pages = m.get("pages")
        if not isinstance(pages, list) or not pages:
            bad["pages_missing"] += 1
        elif not all(_is_int(p) and p >= 1 for p in pages):
            bad["pages_invalid_element"] += 1          # 0쪽·음수·실수·문자열
        else:
            if m.get("page_start") != min(pages) or m.get("page_end") != max(pages):
                bad["page_range_mismatch"] += 1
            if page_counts and max(pages) > page_counts.get(doc, 10**9):
                bad["page_out_of_doc"] += 1
        if c is not None:
            sp = c.get("spans")
            if not isinstance(sp, list) or not sp:
                bad["spans_missing"] += 1
            elif any(not (isinstance(s, list) and len(s) == 4) for s in sp):
                bad["spans_malformed"] += 1
        for tid in (m.get("table_ids") or []):
            if tid not in valid_table_ids:
                bad["table_id_not_found"] += 1
            elif _table_doc(tid, valid_table_ids) != doc:
                bad["table_id_other_doc"] += 1
        part, n_parts = m.get("part"), m.get("n_parts")
        if (part is not None and not (_is_int(part) and part >= 1)) or (n_parts is not None and not (_is_int(n_parts) and n_parts >= 1)):
            bad["part_invalid"] += 1
        elif part is not None and n_parts is not None and part > n_parts:
            bad["part_over_n_parts"] += 1
        elif (part is None) != (n_parts is None):
            bad["part_n_parts_pair_missing"] += 1
        if m.get("parent_id"):
            group.setdefault(m["parent_id"], []).append((part, n_parts))
    # 같은 parent_id 조각: n_parts 가 모두 같고 조각 수와 같으며 part 가 1..n 을 한 번씩 갖는다
    for pid, items in group.items():
        if all(p is None and n is None for p, n in items):      # 나뉘지 않은 청크: 같은 parent_id 가 하나뿐이어야 한다
            if len(items) != 1:
                bad["parent_group_inconsistent"] += 1
            continue
        ns = {n for _, n in items}
        parts = sorted(p for p, _ in items if _is_int(p))
        if len(ns) != 1 or next(iter(ns)) != len(items) or parts != list(range(1, len(items) + 1)):
            bad["parent_group_inconsistent"] += 1
    # 원본 청크가 레코드에 빠졌는가(공백뿐인 text 는 to_records 가 일부러 건너뛴다)
    rec_ids = set(ids)
    missing = sum(1 for cid, c in chunk_by_id.items() if isinstance(c.get("text"), str) and c["text"].strip() and cid not in rec_ids)
    if missing:
        bad["chunk_missing_in_records"] += missing
    dup = sum(n - 1 for n in ids.values() if n > 1)
    texts = [r["text"] for r in records if isinstance(r, dict) and isinstance(r.get("text"), str)]
    nchar = [len(x) for x in texts]
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        tok = [len(enc.encode(x)) for x in texts]
        tok_mode, tok_check = "tiktoken cl100k_base", "MEASURED"
    except Exception:
        tok = [n * 3 for n in nchar]          # 글자당 최대 3토큰으로 보는 상한 추정
        tok_mode, tok_check = "글자 수×3 상한 추정(토큰 라이브러리 없음)", "ESTIMATED"
    over = sum(x > limit_tokens for x in tok)
    errors = sum(bad.values()) + dup
    if errors:
        reasons.append(f"검사 오류 {errors}건")
    if over:
        reasons.append(f"토큰 한도({limit_tokens}) 초과 {over}건")
    ready = bool(records) and bool(chunks) and errors == 0 and over == 0
    return {"total_records": len(records), "unique_ids": len(ids), "duplicate_ids": dup, "errors_by_type": dict(bad),
            "text_chars_min": min(nchar) if nchar else None, "text_chars_max": max(nchar) if nchar else None,
            "token_mode": tok_mode, "token_check": tok_check, "token_max": max(tok) if tok else None,
            "token_over_limit": over, "token_limit": limit_tokens, "parent_groups": len(group),
            "ready_for_embedding": ready, "ready_status": "FAIL" if not ready else ("PASS" if tok_check == "MEASURED" else "ESTIMATED_PASS"),
            "reasons": reasons}


def embedding_check(root, out_json=None):
    """데이터 루트의 구조 기반·기준 청크를 임베딩 입력으로 바꿔 validate_embedding_inputs 로 검사한다(파이프라인 단계용).

    필요한 입력: chunks/*.jsonl, 파싱_최종본/rfp_parsed_final.jsonl·tables.jsonl, 공유자료/최종/메타데이터_98건.csv.
    out_json 을 주면 건수·판정만(본문 없음) 그 파일에 적는다. 반환: {청크 파일 이름: 검증 결과}. 입력 파일이 없으면 FileNotFoundError."""
    root = Path(root)
    ei = load_embedding_input(Path(__file__).resolve().parents[1] / "chunking" / "embedding_input.py")
    page_max = {}
    for d in read_jsonl(root / "파싱_최종본" / "rfp_parsed_final.jsonl"):
        page_max[d["doc_id"]] = max(page_max.get(d["doc_id"], 0), int(d["page"]))
    tables = {t["table_id"]: t["table_id"].split("_")[0] for t in read_jsonl(root / "파싱_최종본" / "tables.jsonl")}
    with open(root / "공유자료" / "최종" / "메타데이터_98건.csv", encoding="utf-8-sig", newline="") as f:
        doc_ids = {r["doc_id"] for r in csv.DictReader(f)}
    res = {}
    for name in ("structure_chunks", "baseline_1000_200"):
        chunks = ei.read_chunks(root / "chunks" / f"{name}.jsonl")
        res[name] = validate_embedding_inputs(ei.to_records(chunks), chunks, ei, doc_ids, tables, page_max)
    if out_json:
        Path(out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(out_json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


# 4. 메타데이터 연결 검증 ------------------------------------------------------------------
def validate_metadata_links(meta_rows, chunks, name, id_table):
    """메타데이터 doc_id 와 청크 doc_id 의 연결. 중복 제외 문서(duplicate_doc_ids)는 대표 문서에 묶인다."""
    meta_ids = [r["doc_id"] for r in meta_rows]
    dup_of = {}
    for r in meta_rows:
        for d in filter(None, r["duplicate_doc_ids"].split(";")):
            dup_of[d] = r["doc_id"]
    chunk_docs = Counter(c["doc_id"] for c in chunks)
    linked = [d for d in meta_ids if chunk_docs.get(d)]
    missing = [d for d in meta_ids if not chunk_docs.get(d)]
    orphan = sorted(set(chunk_docs) - set(meta_ids))
    # 청크 안의 duplicate_doc_ids 가 메타데이터와 같은가
    by_meta = {r["doc_id"]: r["duplicate_doc_ids"] for r in meta_rows}
    dup_mismatch = sorted({c["doc_id"] for c in chunks if (c.get("duplicate_doc_ids") or "") != by_meta.get(c["doc_id"], "")
                           and not (isinstance(c.get("duplicate_doc_ids"), list) and ";".join(c["duplicate_doc_ids"]) == by_meta.get(c["doc_id"], ""))})
    # 001 ↔ R001 정규화
    norm = lambda x: "R" + str(x).strip().lstrip("R").zfill(3)
    table_ids = [norm(r["doc_id"]) for r in id_table]
    covered = set(meta_ids) | set(dup_of)
    unresolved = sorted(set(table_ids) - covered)
    norm_ok = not unresolved and len(set(table_ids)) == len(table_ids)      # 대조표의 숫자 ID가 모두 R-ID 로 바뀌어 메타데이터(대표·중복)에 닿는가
    n_chunks_with_dup = sum(1 for c in chunks if c.get("duplicate_doc_ids"))
    return {"chunk_file": name, "chunks": len(chunks), "meta_rows": len(meta_ids), "linked": len(linked), "link_failed": len(missing),
            "link_rate": round(len(linked) / len(meta_ids), 4), "missing_docs": missing, "chunk_docs_not_in_meta": orphan,
            "duplicate_excluded": dup_of, "id_table_rows": len(id_table), "id_table_ids_covered": len(set(table_ids) & covered),
            "id_table_ids_unresolved": unresolved, "id_normalization_ok": norm_ok, "chunks_carrying_duplicate_ids": n_chunks_with_dup,
            "duplicate_field_mismatch_docs": dup_mismatch}


# ===== 이하: 미해결 항목 분석(읽기 전용, 원문은 반환하지 않고 건수·위치만 돌려준다) ======================
import re
import unicodedata

_N = lambda s: unicodedata.normalize("NFC", s)
IMPORTANT = {
    "money": re.compile(r"사업비|예산|금액|부가세|VAT|\d\s*원\b"),
    "date": re.compile(r"\d{4}\s*[년./-]\s*\d{1,2}\s*[월./-]"),
    "req_code": re.compile(r"\b[A-Z]{2,5}[-_]\d{2,5}\b"),
    "duty": re.compile(r"필수|하여야|해야|준수|제출|금지"),
    "eval": re.compile(r"평가|배점|점수"),
}


def load_pages(path):
    """{(문서(NFC), 쪽): 글} — 정제 전·후·최종 어느 파일이든 같은 모양으로 읽는다."""
    out = {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        out[(_N(r["doc"]), int(r["page"]))] = r["text"]
    return out


def audit_deleted_lines(deleted_csv, pre_pages, final_pages, norm):
    """정제 단계가 지운 줄(정제_삭제상세.csv)이 머리말·꼬리말인지 줄 단위로 가른다.

    norm: clean_pages.norm (삭제 때 쓴 것과 같은 정규화). 반환: 분류별 건수, 사람이 볼 줄의 위치 목록(원문 없음).
    """
    rows = list(csv.DictReader(open(deleted_csv, encoding="utf-8-sig", newline="")))
    by_doc = {}
    for (d, p), t in pre_pages.items():
        by_doc.setdefault(d, {})[p] = t
    n_pages = {d: len(v) for d, v in by_doc.items()}
    counts, review = Counter(), []
    survives = 0
    for r in rows:
        d, p, ln, nl, text = _N(r["문서"]), int(r["쪽"]), int(r["줄 번호"]), int(r["쪽 전체 줄 수"]), r["삭제한 줄"]
        key = norm(text)
        rep = sum(1 for t in by_doc[d].values() if any(norm(x) == key for x in t.splitlines()))
        ratio = rep / n_pages[d]
        edge = ln <= 3 or ln > nl - 3
        hit = [k for k, rx in IMPORTANT.items() if rx.search(text)]
        left = re.sub(r"\s+", "", text) in re.sub(r"\s+", "", final_pages.get((d, p), ""))
        survives += left
        if re.fullmatch(r"\s*[-–]?\s*\d+\s*[-–]?\s*", text):
            cls = "PAGE_NUMBER"
        elif hit:
            cls = "HIGH_PRIORITY_REVIEW"
        elif ratio >= 0.30 and edge:
            cls = "HEADER_FOOTER_CONFIRMED_BY_RULE"
        else:
            cls = "MANUAL_REVIEW"
        counts[cls] += 1
        if cls in ("HIGH_PRIORITY_REVIEW", "MANUAL_REVIEW"):
            review.append({"doc": d, "page": p, "line_no": ln, "chars": len(text), "repeat_pages": rep, "repeat_ratio": round(ratio, 2), "edge": edge, "hits": hit, "also_kept_on_page": left})
    return {"total": len(rows), "chars": sum(len(r["삭제한 줄"]) for r in rows), "docs": len({r["문서"] for r in rows}),
            "pages": len({(r["문서"], r["쪽"]) for r in rows}), "classes": dict(counts), "kept_elsewhere_on_page": survives, "review": review}


def decompose_char_delta(stages):
    """단계 스냅샷(이름→{(문서,쪽):글})을 순서대로 견주어 총 글자·공백·공백 제외 변화를 나눈다."""
    names = list(stages)
    tot = lambda d: sum(map(len, d.values()))
    non = lambda d: sum(len(re.sub(r"\s", "", t)) for t in d.values())
    out = []
    for a, b in zip(names, names[1:]):
        A, B = stages[a], stages[b]
        assert set(A) == set(B), "쪽 구성이 다름"
        dt, dn = tot(B) - tot(A), non(B) - non(A)
        out.append({"from": a, "to": b, "total": dt, "nonspace": dn, "whitespace": dt - dn, "changed_pages": sum(1 for k in A if A[k] != B[k])})
    return out


def compare_chunk_content(before, after):
    """청크 ID(문서별 순번)가 밀려도 비교되도록 (문서, 글) 다중집합으로 견준다."""
    ms = lambda cs: Counter((c["doc_id"], c["text"]) for c in cs)
    A, B = ms(before), ms(after)
    gone, new = A - B, B - A
    docs = Counter(d for (d, _t) in gone.elements()) + Counter(d for (d, _t) in new.elements())
    return {"before": len(before), "after": len(after), "net": len(after) - len(before), "content_gone": sum(gone.values()),
            "content_new": sum(new.values()), "docs_touched": len(docs)}


def classify_embedding_changes(before, after):
    """임베딩 입력 레코드({id, text, metadata}, embedding_input.to_records 결과) 두 판을 본문 해시로 견준다.
    청크 ID 가 아니라 text 의 SHA-256 으로 같은 본문을 찾으므로 ID 만 밀린 청크는 '본문 변경'으로 세지 않는다.
    분류: unchanged(ID·본문·메타 같음) / meta_only(ID·본문 같고 메타만 다름) / id_only(본문 같고 ID 만 다름, 옛 ID 는 새 판에 없음)
          / body_changed(같은 ID 인데 본문 다름) / added(옛 판에 없는 본문·ID) / deleted(새 판에 쓰이지 않은 옛 레코드).
    new_unique_embeddings = 새 판의 본문 가운데 옛 판에 없는 서로 다른 본문 수(같은 본문은 한 번만 임베딩).
    ID 가 비었거나 str 이 아니거나 한 판 안에서 겹치면 ValueError, text 가 str 이 아니면 TypeError."""
    def index(recs, name):
        out = {}
        for i, r in enumerate(recs):
            cid, text = r.get("id"), r.get("text")
            if not isinstance(cid, str) or not cid.strip():
                raise ValueError(f"{name} {i}번째 레코드: id 가 비어 있거나 str 이 아님")
            if not isinstance(text, str):
                raise TypeError(f"{name} {i}번째 레코드: text 는 str 이어야 함")
            if cid in out:
                raise ValueError(f"{name}: id 중복 {cid}")
            out[cid] = (hashlib.sha256(text.encode("utf-8")).hexdigest(), r.get("metadata"))
        return out
    A, B = index(before, "before"), index(after, "after")
    pool = {}                                     # 본문 해시 -> 그 본문을 가진 옛 ID(아직 짝이 없는 것)
    for c, (h, _m) in A.items():
        pool.setdefault(h, []).append(c)
    labels, claimed = {}, set()
    for cid, (h, meta) in B.items():              # 1순위: 같은 ID 이면서 본문이 같은 옛 레코드
        if cid in pool.get(h, []):
            pool[h].remove(cid)
            claimed.add(cid)
            labels[cid] = "unchanged" if A[cid][1] == meta else "meta_only"
    for cid, (h, meta) in B.items():              # 2순위: 본문만 같은 옛 레코드(ID 가 바뀜), 그 밖에는 본문 변경·추가
        if cid in labels:
            continue
        if pool.get(h):
            claimed.add(pool[h].pop(0))
            labels[cid] = "id_only"
        else:
            labels[cid] = "body_changed" if cid in A else "added"
    counts = Counter(labels.values())
    new_unique = len({h for h, _ in B.values()} - {h for h, _ in A.values()})
    return {"before": len(A), "after": len(B), "labels": labels,
            "counts": {k: counts.get(k, 0) for k in ("unchanged", "meta_only", "id_only", "body_changed", "added")},
            "deleted": len(A) - len(claimed), "new_unique_embeddings": new_unique}


def missing_metadata_audit(meta_rows, chunks, plist_by_doc, budget_fn, deadline_fn, field_budget="budget_krw", field_deadline="bid_deadline"):
    """메타데이터 결측 문서와 그 문서에 딸린 청크 수. 결측 문서에서 기존 추출 함수를 다시 돌려 후보를 찾는다(값은 반환하지 않음)."""
    cnt = Counter(c["doc_id"] for c in chunks)
    out = {}
    for f, fn in ((field_budget, budget_fn), (field_deadline, deadline_fn)):
        miss = [r["doc_id"] for r in meta_rows if not r[f].strip()]
        refound = []
        for d in miss:
            res = fn(plist_by_doc.get(d, []))
            if res and (res[0] if isinstance(res, tuple) else res):
                refound.append(d)
        out[f] = {"missing_docs": len(miss), "doc_ids": miss, "affected_chunks": sum(cnt[d] for d in miss), "refound_by_existing_function": refound}
    return out


def page_coverage(pdf_text, parsed_text):
    """PDF 텍스트층의 서로 다른 낱말이 파싱 글에 들어 있는지 본다. 쪽 번호·줄표만 남으면 '쪽 번호만'으로 가른다.
    PDF 글이 파싱보다 훨씬 길어도 같은 글이 겹쳐 들어 있는 경우(글자층 중복)가 있어 글자 수 비교만으로는 빠짐을 말할 수 없다."""
    kt = lambda s: re.sub(r"\s+", "", s)
    words = {w for w in re.split(r"\s+", pdf_text) if w}
    gone = [w for w in words if kt(w) not in kt(parsed_text)]
    gone_real = [w for w in gone if re.search(r"[가-힣A-Za-z]", w) or re.fullmatch(r"\d{3,}", w)]
    only_num_or_dash = [w for w in gone if w not in gone_real]
    n_all, n_uni = len(kt(pdf_text)), len(kt("".join(sorted(words))))
    if not words:
        cls = "NO_TEXT_LAYER"
    elif not gone_real and not only_num_or_dash:
        cls = "COVERED"
    elif not gone_real:
        cls = "COVERED_EXCEPT_PAGE_NUMBER_OR_DASH"
    else:
        cls = "REVIEW_WORDS_MISSING"
    return {"class": cls, "pdf_chars": n_all, "pdf_unique_word_chars": n_uni, "parsed_chars": len(kt(parsed_text)),
            "distinct_words": len(words), "words_not_found": len(gone), "real_words_not_found": len(gone_real)}


def weak_table_links(C, docs, chunks):
    """표 ID 연결 중 일치도 0.9 미만이거나 1·2위 동점인 연결(약한 연결)을 하나씩 다시 검증한다.

    C: chunk_common, docs: C.load() 결과, chunks: 구조 기반 청크. 각 약한 연결마다
    ① n번째 HTML 표 ↔ n번째 마크다운 표(쪽 안 순서)와 같은가 ② 동점 후보끼리 HTML 표 글이 같은가(같으면 어느 ID여도 청크 글은 같다)
    ③ 그 ID가 실제 청크의 table_ids 에 들어 있는가를 본다. 값(본문)은 반환하지 않는다."""
    in_chunk = {tid for c in chunks for tid in (c.get("table_ids") or [])}
    out = []
    for info, pages in docs:
        for pno, page in pages.items():
            blocks = C.blocks_of(page["text"])
            order = [i for i, (k, _) in enumerate(blocks) if k == "table"]
            lk = C.table_links(page, blocks)
            for n, (tid, best, score, tie) in enumerate(lk):
                if not (score < 0.9 or tie):
                    continue
                html = lambda t: re.sub(r"\s+", "", re.sub(r"<[^>]+>", " ", t["html"]))
                same_count = len(order) == len(page["tables"])
                by_order = n < len(order) and order[n] == best
                twin_ids = [t["table_id"] for k, t in enumerate(page["tables"]) if k != n and html(t) == html(page["tables"][n])]
                out.append({"doc": info["doc_id"], "page": pno, "table_id": tid, "score": score, "tie": tie, "same_table_count": same_count,
                            "consistent_with_page_order": bool(by_order), "identical_twin_tables": twin_ids, "table_id_in_chunks": tid in in_chunk})
    return out


def weak_table_links_latin_excluded(C, docs, chunks, min_left=5):
    """표 ID 연결 점수에서 영문 글자를 뺀 보조 지표(청크·연결 대상은 바꾸지 않고 검증 점수만 다시 잰다).

    표 글자 점수는 'HTML 표 글자(글자·숫자) 중 마크다운 표에 있는 비율'인데, 영문 글자는 변환 과정에서 표기가 달라져 점수를 낮춘다(연결은 맞음).
    그래서 영문을 뺀 글자로 점수를 다시 재고, 뺀 뒤 남는 글자가 min_left 개 미만인 표는 원래 점수를 쓴다(예외).
    반환: 현행 약한 연결 수, 영문 제외 점수의 약한 연결 수, 동점 아닌 약한 연결 수(현행→영문 제외), 연결 대상이 바뀐 표 수, 예외로 원래 점수를 쓴 표 수, 전체 연결 수."""
    import re
    from collections import Counter
    from difflib import SequenceMatcher
    keep = lambda c: c.isalnum() and not (c.isascii() and c.isalpha())
    res = Counter()
    for info, pages in docs:
        for pno, page in pages.items():
            blocks = C.blocks_of(page["text"])
            where = [i for i, (k, _) in enumerate(blocks) if k == "table"]
            if not where:
                continue
            cur = C.table_links(page, blocks)
            texts = {i: " ".join(page["text"][s:e] for s, e in blocks[i][1]).replace("<br>", " ") for i in where}
            have = {i: Counter(c for c in texts[i] if keep(c)) for i in where}
            for n, t in enumerate(page["tables"]):
                html = re.sub(r"<[^>]+>", " ", t["html"])
                want = Counter(c for c in html if keep(c))
                total = sum(want.values())
                tid, best0, score0, tie0 = cur[n]
                res["links"] += 1
                res["weak_current"] += score0 < 0.9 or tie0
                res["weak_current_not_tie"] += score0 < 0.9 and not tie0
                if total < min_left:
                    res["exception_original_score"] += 1
                    res["weak_latin_excluded"] += score0 < 0.9 or tie0
                    res["weak_latin_excluded_not_tie"] += score0 < 0.9 and not tie0
                    continue
                hit = {i: sum((have[i] & want).values()) for i in where}
                top = max(hit.values())
                close = [i for i in where if hit[i] == top]
                seq = {i: 0.0 for i in close}
                if len(close) > 1:
                    w = "".join(c for c in html if keep(c))
                    seq = {i: SequenceMatcher(None, w, "".join(c for c in texts[i] if keep(c)), autojunk=False).ratio() for i in close}
                best = max(close, key=lambda i: (round(seq[i], 2), -abs(where.index(i) - n)))
                tie = len(close) > 1 and sum(seq[i] >= seq[best] - 0.01 for i in close) > 1
                score = round(hit[best] / total, 3)
                res["weak_latin_excluded"] += score < 0.9 or tie
                res["weak_latin_excluded_not_tie"] += score < 0.9 and not tie
                res["link_target_changed"] += best != best0
    return dict(res)


def boundary_evidence(pending_rows, table_by_id, boundary_rows):
    """표 경계 대기 목록(규칙 판정과 근거가 갈리거나 미정인 곳)마다 표 HTML의 열 구조를 견준다. 판정은 하지 않는다.

    cols_prev_last_row·cols_next_first_row 는 _html_cols 가 돌려주는 (첫 행, 마지막 행) 중 각각 마지막 행·첫 행 열 수다.
    열 수가 같고 머리 행이 반복되지 않는 곳은 '이어짐'과 '같은 열 구성의 새 대분류 표' 둘 다 가능하다(보고서가 적은 정의 문제)."""
    by_key = {(r["문서"], r["앞 쪽"], r["다음 쪽"]): r for r in boundary_rows}
    out = []
    for r in pending_rows:
        b = by_key.get((r["문서"], r["앞 쪽"], r["다음 쪽"]))
        a_id, n_id = (b["앞 표 ID"], b["다음 표 ID"]) if b else (None, None)
        ca = cb = None
        if a_id in table_by_id and n_id in table_by_id:
            fa, la = _html_cols(table_by_id[a_id]["html"]) or (None, None)
            fb, lb = _html_cols(table_by_id[n_id]["html"]) or (None, None)
            ca, cb = la, fb                      # 앞 표의 마지막 행 열 수 ↔ 다음 표의 첫 행 열 수
        out.append({"doc": r["문서"], "from_page": int(r["앞 쪽"]), "to_page": int(r["다음 쪽"]), "rule": r["자동 판정"], "evidence": r["근거 종합"],
                    "text_read": r["글 읽기"], "image_read": r["그림 읽기"], "hwp": r["HWP 대응"], "header_repeated": r["머리 행 반복"],
                    "cols_prev_last_row": ca, "cols_next_first_row": cb, "same_cols": (ca == cb) if ca and cb else None})
    return out


def _html_cols(html):
    """HTML 표의 (첫 행 열 수, 마지막 행 열 수)를 돌려준다. colspan 은 칸 수만큼, rowspan 은 아래 행에도 그 칸을 세어 푼다.
    바깥 표만 보고(안쪽에 든 표의 행은 세지 않는다) 행이 없으면 None. 쪽 경계에서 앞 표의 마지막 행과 다음 표의 첫 행 열 수를 견주는 데 쓴다."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.depth, self.widths, self.cur, self.pending = 0, [], None, []   # pending: [남은 행 수, colspan]

        def handle_starttag(self, tag, attrs):
            if tag == "table":
                self.depth += 1
            elif self.depth <= 1 and tag == "tr":
                self.cur = sum(cs for rem, cs in self.pending if rem > 0)
                self._old = [x for x in self.pending if x[0] > 0]
                self._new = []
            elif self.depth <= 1 and tag in ("td", "th") and self.cur is not None:
                a = dict(attrs)
                num = lambda v: max(1, int(v)) if str(v or "").strip().isdigit() else 1
                cs, rs = num(a.get("colspan")), num(a.get("rowspan"))
                self.cur += cs
                if rs > 1:
                    self._new.append([rs - 1, cs])

        def handle_endtag(self, tag):
            if tag == "table":
                self.depth = max(0, self.depth - 1)
            elif self.depth <= 1 and tag == "tr" and self.cur is not None:
                self.widths.append(self.cur)
                for x in self._old:
                    x[0] -= 1
                self.pending = [x for x in self.pending if x[0] > 0] + self._new
                self.cur = None

    p = P()
    p.feed(html)
    p.close()
    return (p.widths[0], p.widths[-1]) if p.widths else None


_MONEY_LOOSE = re.compile(r"(사업\s*비|예\s*산|금\s*액|추정\s*가격|계약\s*금액|소요\s*경비)[^\n]{0,60}?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(억|백만|천만|만|천)?\s*원")
_DATE_LOOSE = re.compile(r"(20\d\d)\s*[.년/-]\s*(\d{1,2})\s*[.월/-]\s*(\d{1,2})")
_DL_WORD = re.compile(r"마\s*감|제\s*출\s*기\s*한|접\s*수\s*기\s*간|입\s*찰\s*서\s*제\s*출|제안서\s*제출|제\s*출\s*일")


def loose_candidates(plist, kind):
    """기존 추출 함수가 못 찾은 문서에서 느슨한 조건으로 후보를 찾는다. 후보일 뿐 값으로 확정하지 않는다(쪽·위치만 반환)."""
    out = []
    for pg, t in plist:
        if kind == "budget":
            for m in _MONEY_LOOSE.finditer(t):
                out.append({"page": pg, "pos": m.start(), "label": re.sub(r"\s+", "", m.group(1))})
        else:
            for w in _DL_WORD.finditer(t):
                seg = t[w.start(): w.start() + 120]
                if _DATE_LOOSE.search(seg):
                    out.append({"page": pg, "pos": w.start(), "label": re.sub(r"\s+", "", w.group(0))})
    return out


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    root = Path(argv[0]) if argv else Path.cwd()
    try:
        res = embedding_check(root, root / "improvement" / "embedding_input_validation.json")
    except FileNotFoundError as e:
        print(f"BLOCKED: 필수 입력 파일이 없음: {Path(e.filename).name if e.filename else e}", file=sys.stderr)
        return 1
    for name, v in res.items():
        print(f"{name}: 레코드 {v['total_records']} | 오류 {v['errors_by_type']} | 토큰 {v['token_check']} 최대 {v['token_max']} 초과 {v['token_over_limit']} | {v['ready_status']}")
    return 0 if all(v["ready_for_embedding"] for v in res.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
