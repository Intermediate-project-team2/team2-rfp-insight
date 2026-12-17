"""청킹 품질 검사 (임베딩·검색 없이 코드로 되는 것만): 검색 담당이 쓸 데이터의 품질을 잰다.

방식별(기준 / 구조 기반)로 같은 항목을 센다. 검색·답변 정확도는 재지 않는다(담당 범위 밖).
  1. 숫자 온전 보존: 원문의 숫자(금액·기간·비율·수량 단위 포함)가 한 청크 안에 통째로 들어 있는가(청크 경계에서 잘리지 않았는가)
  2. 부모·자식 무결성: parent_id 묶음의 조각 번호(1..n), 같은 문서·유형·요구사항 번호
  3. 요구사항 분할 수 분포, 제목 경로가 빈 청크, 요구사항 번호가 빠진 청크
  4. 근거 보존율: 메타데이터(공유자료/최종/메타데이터_98건.csv, 팀 초안·확인 전)의 값이 청크에 있는가
     - 사업예산: 인용문이 한 청크 안에 있음 / 금액과 예산 항목명이 같은 청크 / 부가세 표기가 있으면 같은 청크 / 인용문이 든 청크의 쪽 범위에 기록된 쪽 번호가 있음
     - 사업기간·입찰 마감: 인용문이 한 청크 안에 있음, 쪽 번호가 있음
     - 기관명·사업명·공고번호: 문서의 청크에 있음 (구조 기반은 머리말에 잘리지 않고 들어 있는가)
     원문(파싱 최종본)에도 인용문이 없는 것은 메타데이터와 원문이 다른 것이므로 '원문에 없음'으로 따로 센다(청크 탓으로 세지 않는다).
사용: python -I -X utf8 src/chunking/check_quality.py <프로젝트 루트>
출력: chunks/청킹_품질검사.json, chunks/청킹_품질검사.md (원문 인용 없음)
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

FILES = {"기준(1000/200)": "baseline_1000_200.jsonl", "구조 기반": "structure_chunks.jsonl"}
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?(?:[ \t]*(억[ \t]*원|만[ \t]*원|천[ \t]*원|원|%|퍼센트|개월|일|년|점|명|건|㎡))?")
KIND = {"억원": "금액", "만원": "금액", "천원": "금액", "원": "금액", "%": "비율·배점", "퍼센트": "비율·배점", "점": "비율·배점",
        "개월": "기간", "일": "기간", "년": "기간", "명": "수량", "건": "수량", "㎡": "수량"}
sq = lambda s: re.sub(r"\s+", "", s or "")
LABEL = re.compile(r"예산|사업비|용역비|금액|추정가격|계약가격|소요|배정")      # 금액 곁의 항목명 (메타데이터의 budget_type 은 분류 이름이라 원문 표기와 다를 수 있음)
VAT = re.compile(r"부가가치세|부가세|VAT", re.I)


def load_chunks(root: Path, name: str) -> dict:
    by = defaultdict(list)
    for line in (root / "chunks" / FILES[name]).read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        by[c["doc_id"]].append(c)
    return by


def numbers(docs, by) -> dict:
    """숫자가 어느 한 청크의 span 하나(또는 이웃한 span 이어붙임이 아닌 span 하나) 안에 통째로 있는 수."""
    tot, ok = Counter(), Counter()
    for info, pages in docs:
        idx = defaultdict(list)
        for c in by[info["doc_id"]]:
            for _, p, s, e in c["spans"] + c.get("also_spans", []):
                idx[p].append((s, e, id(c)))
        for p, page in pages.items():
            for m in NUM.finditer(page["text"]):
                kind = KIND.get(sq(m.group(1) or ""), "단위 없는 숫자")
                tot[kind] += 1
                if any(a <= m.start() and m.end() <= b for a, b, _ in idx.get(p, [])):
                    ok[kind] += 1
    return {k: {"전체": tot[k], "한 청크 안에 통째로": ok[k], "잘림": tot[k] - ok[k]} for k in tot}


def parents(by) -> dict:
    r = Counter()
    groups = defaultdict(list)
    for chunks in by.values():
        for c in chunks:
            if c.get("parent_id"):
                groups[c["parent_id"]].append(c)
    sizes = Counter()
    for pid, g in groups.items():
        r["묶음"] += 1
        parts = [c.get("part") for c in g]
        if all(p is None for p in parts):                  # 나뉘지 않은 요구사항(parent_id 만 있음)
            r["나뉘지 않은 묶음(요구사항 1청크)"] += 1
            r["조각 번호 오류"] += len(g) > 1
            continue
        n = {c.get("n_parts") for c in g}
        r["나뉜 묶음"] += 1
        r["조각 번호 오류"] += sorted(parts) != list(range(1, len(g) + 1)) or len(n) != 1 or n != {len(g)}
        r["문서·요구사항 번호가 서로 다른 묶음"] += len({(c["doc_id"], tuple(c["req_codes"])) for c in g}) != 1
        r["조각이 원문 순서로 놓이지 않은 묶음"] += parts != sorted(parts)
        if g[0].get("chunk_type") == "requirement":
            sizes[len(g)] += 1
    return {**r, "나뉜 요구사항 묶음의 조각 수 분포": dict(sorted(sizes.items()))}


def structure_checks(by, docs) -> dict:
    r = Counter()
    for chunks in by.values():
        for c in chunks:
            r["청크"] += 1
            if c["method"].startswith("structure"):          # 기준 방식에는 제목 경로·요구사항 번호가 없다
                r["제목 경로가 빈 청크"] += not c["heading_path"]
                r["요구사항 청크 중 번호가 없는 청크"] += c["chunk_type"] == "requirement" and not c["req_codes"]
    return dict(r)


def evidence(root: Path, docs, by) -> dict:
    with open(root / C.META, encoding="utf-8-sig", newline="") as f:
        meta = {r["doc_id"]: r for r in csv.DictReader(f)}
    out = defaultdict(Counter)
    misses = defaultdict(list)
    for info, pages in docs:
        m = meta[info["doc_id"]]
        chunks = by[info["doc_id"]]
        body = [(sq(c["text"].split("\n", 1)[1] if c["method"].startswith("structure") and "\n" in c["text"] else c["text"]), c) for c in chunks]
        src = sq("".join(pg["text"] for pg in pages.values()))

        def quote(label, q, page_key=None):
            q = sq(q)
            if len(q) < 6:
                return
            out[label]["대상"] += 1
            if q not in src:
                out[label]["원문에 없음(메타데이터와 원문이 다름, 청크 탓 아님)"] += 1
                return
            hit = [c for b, c in body if q in b]
            out[label]["인용문이 한 청크 안에 있음"] += bool(hit)
            if not hit:
                misses[label].append(info["doc_id"])
            if page_key and m.get(page_key, "").strip().isdigit() and hit:
                out[label]["인용문 청크의 쪽 범위에 기록된 쪽 번호가 있음"] += any(int(m[page_key]) in c["pages"] for c in hit)
        quote("사업예산", m["budget_quote"], "budget_page")
        quote("사업기간", m["duration_text"], "duration_page")
        quote("입찰 마감", m["deadline_quote"], "deadline_page")
        # 금액·항목명·부가세가 같은 청크에 (금액 표기: 원 단위 숫자, 천원·만원 단위. 한글로 쓴 금액은 찾지 못해 '찾지 못함'으로 따로 센다)
        amt = m["budget_krw"].strip()
        if amt.isdigit():
            n = int(amt)
            forms = [f"{n:,}", amt] + ([f"{n // 1000:,}천원", f"{n // 1000}천원"] if n % 1000 == 0 else []) + ([f"{n // 10000:,}만원"] if n % 10000 == 0 else [])
            out["사업예산 세부"]["대상"] += 1
            same_amt = [c for b, c in body if any(f in b for f in forms)]
            if not same_amt:
                out["사업예산 세부"]["금액 표기를 원문에서 찾지 못함(한글 표기 등, 청크 탓 아님)"] += 1
            else:
                out["사업예산 세부"]["금액 표기를 찾은 문서"] += 1
                with_label = [c for b, c in body if any(f in b for f in forms) and LABEL.search(b)]
                out["사업예산 세부"]["금액과 예산 항목명이 같은 청크"] += bool(with_label)
                if not with_label:
                    misses["사업예산 세부(항목명)"].append(info["doc_id"])
                if m["vat_included"].strip():
                    out["사업예산 세부"]["부가세 표기 대상(금액 표기를 찾은 문서)"] += 1
                    out["사업예산 세부"]["금액과 부가세 표기가 같은 청크"] += any(VAT.search(c["text"]) for c in same_amt)
                    if not any(VAT.search(c["text"]) for c in same_amt):
                        misses["사업예산 세부(부가세)"].append(info["doc_id"])
        # 기관·사업명·공고번호
        out["기관·사업명(머리말)"]["대상"] += 1
        head_ok = all(f"{info['org'][:30]}" in c["text"].split("\n", 1)[0] and sq(info["biz"].strip()[:60]) in sq(c["text"].split("\n", 1)[0]) for c in chunks) \
            if chunks and chunks[0]["method"].startswith("structure") else None
        if head_ok is not None:
            out["기관·사업명(머리말)"]["모든 청크의 머리말에 있음"] += head_ok
            out["기관·사업명(머리말)"]["기관명이 30자를 넘어 머리말에서 잘림"] += len(info["org"]) > 30
            out["기관·사업명(머리말)"]["사업명이 60자를 넘어 머리말에서 잘림"] += len(info["biz"].strip()) > 60
        if m["notice_no"].strip():
            out["공고번호"]["대상"] += 1
            if m["notice_no"] in src:
                out["공고번호"]["청크 안에 있음"] += any(m["notice_no"] in c["text"] for c in chunks)
            else:
                out["공고번호"]["원문에 없음(메타데이터와 원문이 다름, 청크 탓 아님)"] += 1
    res = {k: dict(v) for k, v in out.items()}
    for k, v in misses.items():
        base = k.split("(")[0] if k.startswith("사업예산 세부") else k
        res[base][("항목명이 같은 청크에 없는 문서" if "항목명" in k else "부가세 표기가 같은 청크에 없는 문서" if "부가세" in k else "인용문이 청크 경계에 걸린 문서")] = v
    return res


def main(root: Path) -> dict:
    docs = C.load(root)
    res = {}
    for name in FILES:
        by = load_chunks(root, name)
        res[name] = {"숫자 보존": numbers(docs, by), "부모·자식 무결성": parents(by), "구조·제목": structure_checks(by, docs),
                     "근거 보존": evidence(root, docs, by)}
    (root / "chunks" / "청킹_품질검사.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# 청킹 품질 검사 (임베딩·검색 없이 코드로 잰 것)", "",
             "검색·답변 정확도는 재지 않았습니다(담당 범위 밖). 근거 보존율의 기준은 메타데이터 CSV(팀 초안·확인 전)이며, 원문에도 없는 값은 청크 탓으로 세지 않고 따로 적었습니다.", ""]
    for sec in ("숫자 보존", "부모·자식 무결성", "구조·제목", "근거 보존"):
        lines += [f"## {sec}", ""]
        keys = sorted({k for n in FILES for k in res[n][sec]})
        for k in keys:
            lines += [f"- {k}"] + [f"  - {n}: {json.dumps(res[n][sec].get(k), ensure_ascii=False)}" for n in FILES]
        lines.append("")
    (root / "chunks" / "청킹_품질검사.md").write_text("\n".join(lines), encoding="utf-8")
    return res


if __name__ == "__main__":
    out = main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
    print(json.dumps(out, ensure_ascii=False, indent=1)[:6000])
