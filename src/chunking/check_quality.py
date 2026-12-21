"""청킹 품질 검사 (임베딩·검색 없이 코드로 되는 것만): 검색 담당이 쓸 데이터의 품질을 잰다.

방식별(기준 / 구조 기반)로 같은 항목을 센다. 검색·답변 정확도는 재지 않는다(담당 범위 밖).
  1. 숫자 온전 보존: 원문의 숫자를 유형별(날짜·금액·기간·비율·수량·일반 숫자)로 뽑아, 한 청크의 원문 구간 안에 통째로 들어 있는지 센다
     (정규식으로 인식한 숫자 표현에 대한 검사이며 원본 PDF의 모든 숫자를 확인했다는 뜻이 아니다)
  2. 부모·자식 무결성: 나뉜 조각(part 가 있는 청크) 모두를 대상으로 부모 ID·조각 번호·같은 문서·같은 요구사항 번호·제목 경로·원문 순서·조각 사이 빠진 글
  3. 요구사항 분할 수 분포, 제목 경로가 빈 청크(위치별 분류), 요구사항 번호가 빠진 청크
  4. 근거 보존율: 메타데이터(공유자료/최종/메타데이터_98건.csv, 팀 초안·확인 전)의 값이 청크에 있는가
     - 사업예산: 인용문이 한 청크 안에 있는가(없으면 원인 분류), 금액·예산 항목명·부가세 표기가 같은 청크에 동시에 있는가,
       금액 곁의 부가세 표기(포함/제외/별도)가 메타데이터의 vat_included 와 맞는가
       금액은 아라비아 숫자·천원·만원·한글 표기를 모두 원 단위 정수로 바꿔 같은 값인지 비교한다(더 큰 숫자의 일부는 같은 값으로 보지 않는다)
     - 금액을 찾지 못한 문서는 단계별로 원인을 나눈다: 파싱 텍스트에 있음 / HWP 원본에만 있음 / HWP 원본에도 없음 / HWP 없음
     - 사업기간, 입찰 마감, 공고번호: 인용문·번호가 청크에 있는가. 없으면 파싱 텍스트·HWP 원본 어디에도 없는 값(공고 메타데이터 출처)인지 구분
사용: python -I -X utf8 src/chunking/check_quality.py <프로젝트 루트>
출력: data/processed/chunk_quality_check.json, data/processed/chunk_quality_check.md (원문 인용 없음)
"""
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

FILES = {"기준(1000/200)": "baseline_1000_200.jsonl", "구조 기반": "structure_chunks.jsonl"}
sq = lambda s: re.sub(r"\s+", "", s or "")
# 인용문 대조용: 공백에 더해 표 칸 구분 '|' 와 칸 안 줄바꿈 '<br>' 도 뺀다. 인용문은 원본 글에서 뽑은 것이라 칸 경계가 없는데,
# 파싱 결과의 표는 칸마다 '|' 로 나뉘어 있어 표 안에 걸친 인용문이 '원문에 없음'으로 잘못 세어졌다(검증 코드 오류 E001)
flat = lambda s: sq(re.sub(r"<br\s*/?>|\|", "", s or ""))
LABEL = re.compile(r"예산|사업비|용역비|금액|추정가격|계약가격|소요|배정|과업비|사업규모|한도액")      # 금액 곁의 항목명 (메타데이터의 budget_type 은 분류 이름이라 원문 표기와 다를 수 있음)
EXTERNAL_MARK = "나라장터"
VAT_TOKEN = r"부가가치세|부가세|(?<![A-Za-z])V\.?A\.?T(?![A-Za-z])"      # 원문에는 'V.A.T 포함'처럼 점을 찍어 쓴 표기도 있다(검증 코드 오류 E004). 영문 낱말 속 'vat'(Private)은 세지 않는다
VAT_WORD = re.compile(VAT_TOKEN, re.I)

# ---------- 숫자 (유형별 추출, 같은 자리를 두 번 세지 않는다) ----------
PATTERNS = [("날짜", re.compile(r"\d{4}\s*[.\-/]\s*\d{1,2}\s*[.\-/]\s*\d{1,2}")),
            ("금액", re.compile(r"\d[\d,]*(?:\.\d+)?[ \t]*(?:억|천만|백만|만|천)?[ \t]*원")),
            ("기간", re.compile(r"\d+[ \t]*(?:개월|개년|년|주|일)")),
            ("비율·배점", re.compile(r"[+-]?\d+(?:\.\d+)?[ \t]*(?:%|퍼센트|점)")),
            ("수량", re.compile(r"\d+[ \t]*(?:명|건|개|대|식|부|종|㎡)")),
            ("일반 숫자", re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"))]


def find_numbers(text: str) -> list:
    """[(유형, 시작, 끝)] — 앞 유형에서 잡힌 자리는 뒤 유형에서 건너뛴다."""
    taken, out = [], []
    for kind, pat in PATTERNS:
        for m in pat.finditer(text):
            s, e = m.span()
            if any(s < b and a < e for a, b in taken):
                continue
            taken.append((s, e))
            out.append((kind, s, e))
    return out


def numbers(docs, by) -> dict:
    """원문 숫자 표현 중 한 청크의 원문 구간 하나 안에 통째로 들어간 수."""
    tot, ok = Counter(), Counter()
    for info, pages in docs:
        idx = defaultdict(list)
        for c in by[info["doc_id"]]:
            for _, p, s, e in c["spans"] + c.get("also_spans", []):
                idx[p].append((s, e))
        for p, page in pages.items():
            for kind, s, e in find_numbers(page["text"]):
                tot[kind] += 1
                if any(a <= s and e <= b for a, b in idx.get(p, [])):
                    ok[kind] += 1
    return {k: {"전체": tot[k], "한 청크 안에 통째로": ok[k], "잘림": tot[k] - ok[k]} for k in tot}


# ---------- 금액 (아라비아·한글·천원·만원 표기를 원 단위 정수로) ----------
KDIGIT = {"영": 0, "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
KSMALL = {"십": 10, "백": 100, "천": 1000}
KLARGE = {"만": 10 ** 4, "억": 10 ** 8, "조": 10 ** 12}
AMOUNT = re.compile(r"금?((?:(?<![\d,.])\d+(?:,\d+)*(?:\.\d+)?|[영일이삼사오육칠팔구십백천만억조])+)원")      # 숫자 덩어리는 쪼개지 못하게 해서 되돌아가기가 폭발하지 않게 한다
TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?|[영일이삼사오육칠팔구십백천만억조]")


def korean_amount(expr: str):
    """'1억5천만', '150,000천', '일억오천만', '15,000만' 같은 표기를 원 단위 정수로 바꾼다. 해석하지 못하면 None."""
    total, section, num = 0, 0, None
    for t in TOKEN.findall(expr):
        if t[0].isdigit():
            num = float(t.replace(",", ""))
        elif t in KDIGIT:
            num = KDIGIT[t]
        elif t in KSMALL:
            section += (1 if num is None else num) * KSMALL[t]
            num = None
        else:
            total += ((section + (num or 0)) or 1) * KLARGE[t]
            section, num = 0, None
    value = total + section + (num or 0)
    return int(round(value)) if value >= 0 else None


_CACHE = {}


def amounts(squeezed: str) -> list:
    """[(원 단위 금액, 시작, 끝)] — 공백을 뺀 글에서 'OO원' 꼴을 모두 찾는다."""
    if squeezed in _CACHE:
        return _CACHE[squeezed]
    out = []
    for m in AMOUNT.finditer(squeezed):
        v = korean_amount(m.group(1))
        if v:
            out.append((v, m.start(), m.end()))
    if len(_CACHE) > 5000:
        _CACHE.clear()
    _CACHE[squeezed] = out
    return out


def vat_state(window: str) -> str:
    """금액 곁 글의 부가세 표기: 포함 / 제외(별도·미포함·불포함) / 복수 조건 / 표기 없음"""
    w = sq(window)
    inc = re.search(rf"(?:{VAT_TOKEN})(?:를|가)?(?:포함|합산)|(?:{VAT_TOKEN})\(?포함", w, re.I)
    exc = re.search(rf"(?:{VAT_TOKEN})(?:를|는|은)?(?:별도|제외|미포함|불포함)", w, re.I)
    if inc and exc:
        return "복수 조건"
    return "제외" if exc else "포함" if inc else "표기 없음"


def hwp_texts(root: Path) -> dict:
    path = root / "parsed" / "hwp_reference.jsonl"
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        cells = [c[4] for t in d["tables"] for c in t["cells"]]
        out[unicodedata.normalize("NFC", d["doc"]).strip()] = sq("\n".join(d["paras"] + cells))
    return out


# ---------- 부모·자식 ----------
def parents(by) -> dict:
    r = Counter()
    groups = defaultdict(list)
    for chunks in by.values():
        for c in chunks:
            if c.get("part") is not None:
                r["나뉜 조각 청크"] += 1
                if not c.get("parent_id"):
                    r["나뉜 조각인데 부모 ID 없음"] += 1
                if c.get("n_parts") is None:
                    r["나뉜 조각인데 전체 조각 수 없음"] += 1
                groups[c.get("parent_id") or f"(없음){c['chunk_id']}"].append(c)
            elif c.get("parent_id"):
                r["나뉘지 않았지만 부모 ID가 있는 청크(요구사항 1청크)"] += 1
    sizes = Counter()
    for pid, g in groups.items():
        r["나뉜 묶음"] += 1
        g.sort(key=lambda c: c["part"])
        parts = [c["part"] for c in g]
        r["조각 번호 오류"] += parts != list(range(1, len(g) + 1)) or {c.get("n_parts") for c in g} != {len(g)}
        r["문서·요구사항 번호가 서로 다른 묶음"] += len({(c["doc_id"], tuple(c.get("req_codes", []))) for c in g}) != 1
        r["제목 경로가 서로 다른 묶음"] += len({tuple(c.get("heading_path", [])) for c in g}) != 1
        r["청크 유형이 서로 다른 묶음(표 조각과 합쳐져 혼합이 된 경우 포함)"] += len({c["chunk_type"] for c in g}) != 1
        seen = Counter((p, s, e) for c in g for _, p, s, e in c["spans"])        # 둘 이상의 조각에 되풀이되는 구간(머리 행 반복)은 빼고 비교
        own = [[(p, s, e) for _, p, s, e in c["spans"] if seen[(p, s, e)] == 1] for c in g]
        back = any(a and b and (b[0][0], b[0][1]) < (a[-1][0], a[-1][2]) for a, b in zip(own, own[1:]))
        r["조각이 원문 순서로 놓이지 않은 묶음"] += back
        if g[0]["chunk_type"] == "requirement":
            sizes[len(g)] += 1
    return {**r, "나뉜 요구사항 묶음의 조각 수 분포": dict(sorted(sizes.items()))}


def gaps(docs, by) -> dict:
    """나뉜 묶음에서 이웃한 두 조각 사이에 빠진 글자 수(공백 제외)와 묶음 수 — 원문 위치로 잰다."""
    pages_of = {info["doc_id"]: pages for info, pages in docs}
    groups = defaultdict(list)
    for chunks in by.values():
        for c in chunks:
            if c.get("part") is not None and c.get("parent_id"):
                groups[c["parent_id"]].append(c)
    n, bad, chars = 0, 0, 0
    for g in groups.values():
        g.sort(key=lambda c: c["part"])
        pages = pages_of[g[0]["doc_id"]]
        seen = Counter((p, s, e) for c in g for _, p, s, e in c["spans"])
        own = [[(p, s, e) for _, p, s, e in c["spans"] if seen[(p, s, e)] == 1] for c in g]
        miss = 0
        for a, b in zip(own, own[1:]):
            if not a or not b:
                continue
            (p1, _, e1), (p2, s2, _) = a[-1], b[0]
            if p1 == p2 and s2 > e1:
                cov = bytearray(s2 - e1)                       # 묶음의 어느 조각이든 이 틈을 덮으면 빠진 글이 아니다(긴 행의 이름 칸은 조각마다 되풀이됨)
                for c in g:
                    for _, q, x, y in c["spans"]:
                        if q == p1 and x < s2 and y > e1:
                            cov[max(x, e1) - e1:min(y, s2) - e1] = b"\1" * (min(y, s2) - max(x, e1))
                text = pages[p1]["text"][e1:s2]
                miss += len(sq("".join(ch for ch, f in zip(text, cov) if not f)))
        n += 1
        bad += miss > 0
        chars += miss
    return {"묶음": n, "조각 사이에 글이 빠진 묶음": bad, "빠진 글자 합계": chars}


def structure_checks(by) -> dict:
    r = Counter()
    for chunks in by.values():
        for c in chunks:
            r["청크"] += 1
            if c["method"].startswith("structure"):          # 기준 방식에는 제목 경로·요구사항 번호가 없다
                r["요구사항 청크 중 번호가 없는 청크"] += c["chunk_type"] == "requirement" and not c["req_codes"]
                if not c["heading_path"]:
                    r["제목 경로가 빈 청크"] += 1
                    r["  그중 문서 1~3쪽(표지·목차 등 앞부분)"] += c["page_start"] <= 3
                    r["  그중 4쪽 이후(제목 규칙에 걸리지 않은 본문·표)"] += c["page_start"] > 3
                    r[f"  유형 {c['chunk_type']}"] += 1
    return dict(r)



# ---------- 표 단위·부가세 표기 ----------
UNIT_LINE = re.compile(r"단위\s*[:：]|\(\s*단위|VAT|부가가치세|부가세")


def unit_notes(docs, by) -> dict:
    """표 바로 위(3줄 안)의 짧은 '(단위: …)'·'VAT 포함' 줄이 그 표의 첫 행과 같은 청크에 들어 있는지 센다.
    표 밖에 있는 단위 표기가 표와 떨어지면 금액·수량의 단위가 틀어지므로 따로 본다."""
    r = Counter()
    for info, pages in docs:
        chunks = by.get(info["doc_id"], [])
        at = defaultdict(list)                       # 쪽 → [(시작, 끝, 청크 번호)]
        for i, c in enumerate(chunks):
            for sp in c["spans"]:
                at[sp[1]].append((sp[2], sp[3], i))
        for p, page in pages.items():
            text = page["text"]
            lines, pos = [], 0
            for ln in text.split("\n"):
                lines.append((pos, pos + len(ln), ln))
                pos += len(ln) + 1
            for k, (a, b, ln) in enumerate(lines):
                t = ln.strip()
                if not t or t.startswith("|") or len(t) > 60 or not UNIT_LINE.search(t):
                    continue
                nxt = next((x for x in lines[k + 1:k + 4] if x[2].strip()), None)
                if not nxt or not nxt[2].lstrip().startswith("|"):
                    continue
                r["표 바로 위 단위·부가세 표기"] += 1
                u = {i for s0, e0, i in at[p] if s0 <= a < e0}
                tb = {i for s0, e0, i in at[p] if s0 <= nxt[0] < e0}
                if u & tb:
                    r["  표의 첫 행과 같은 청크에 있음"] += 1
                else:
                    r["  표와 다른 청크에 있음"] += 1
    return dict(r)

# ---------- 근거 보존 ----------
def origin_amount(n: int, src: str, hw) -> str:
    if any(v == n for v, _, _ in amounts(src)):
        return "파싱 텍스트에는 있음(청크 쪽 문제)"
    if hw is None:
        return "HWP 원본이 없어 확인 못 함"
    return "HWP 원본에만 있음(파싱 누락 후보)" if any(v == n for v, _, _ in amounts(hw)) else "파싱 텍스트·HWP 원본 어디에도 없음(메타데이터 값이 문서 표기와 다르거나 계산한 값)"


def evidence(root: Path, docs, by) -> dict:
    with open(root / C.META, encoding="utf-8-sig", newline="") as f:
        meta = {r["doc_id"]: r for r in csv.DictReader(f)}
    hwp = hwp_texts(root)
    out = defaultdict(Counter)
    notes = defaultdict(list)
    for info, pages in docs:
        m = meta[info["doc_id"]]
        chunks = by[info["doc_id"]]
        is_struct = bool(chunks) and chunks[0]["method"].startswith("structure")
        body = [(sq(c["text"].split("\n", 1)[1] if is_struct and "\n" in c["text"] else c["text"]), c) for c in chunks]
        src = sq("".join(pg["text"] for pg in pages.values()))
        src_flat = flat("".join(pg["text"] for pg in pages.values()))
        body_flat = [(flat(c["text"].split("\n", 1)[1] if is_struct and "\n" in c["text"] else c["text"]), c) for c in chunks]
        hw = hwp.get(unicodedata.normalize("NFC", info["doc"]).strip())

        def origin(token: str) -> str:
            """청크에 없을 때 어디까지는 있는지: 파싱 텍스트 / HWP 원본 / HWP 원본에도 없음 / HWP 없음"""
            if token in src_flat:
                return "파싱 텍스트에는 있음(청크 쪽 문제)"
            if hw is None:
                return "HWP 원본이 없어 확인 못 함"
            return "HWP 원본에만 있음(파싱 누락 후보)" if token in hw else "파싱 텍스트·HWP 원본 어디에도 없음(공고 메타데이터 등 다른 출처)"

        def quote(label, q, page_key=None):
            if q.strip().startswith(EXTERNAL_MARK):
                out[label]["문서 밖 출처(나라장터 표기) → 대상에서 제외"] += 1      # 메타데이터가 나라장터 공고에서 가져온 값이라 문서 본문에 없는 것이 정상(검증 코드 오류 E002)
                return
            q = sq(q)
            if len(q) < 6:
                return
            out[label]["대상"] += 1
            if q not in src_flat:
                out[label][f"원문에 없음 → {origin(q)}"] += 1
                return
            hit = [c for b, c in body_flat if q in b]
            out[label]["인용문이 한 청크 안에 있음"] += bool(hit)
            if hit and page_key and m.get(page_key, "").strip().isdigit():
                out[label]["인용문 청크의 쪽 범위에 기록된 쪽 번호가 있음"] += any(int(m[page_key]) in c["pages"] for c in hit)
            if not hit:
                cause = "원인 미분류"
                for i, (b, c) in enumerate(body_flat):          # 인용문 앞부분이 든 청크가 인용문 중간에서 끝나는가, 다음 청크가 새 제목으로 시작하는가
                    k = b.find(q[:15])
                    if k >= 0:
                        if q.startswith(b[k:]) and i + 1 < len(body_flat):
                            cause = ("인용문 뒤쪽이 다음 제목 아래로 넘어감(앞 청크에 앞부분 포함)" if body_flat[i + 1][1]["heading_path"] != c.get("heading_path")
                                     else "청크 경계가 인용문 안에 있음")
                        break
                out[label][f"한 청크에 없음 → {cause}"] += 1
                notes[f"{label}이 한 청크에 없는 문서"].append(info["doc_id"])

        quote("사업예산 인용문", m["budget_quote"], "budget_page")
        quote("사업기간 인용문", m["duration_text"], "duration_page")
        quote("입찰 마감 인용문", m["deadline_quote"], "deadline_page")

        amt = m["budget_krw"].strip()
        if amt.isdigit():
            n = int(amt)
            out["사업예산 금액"]["대상"] += 1
            have = [b for b, _ in body if any(v == n for v, _, _ in amounts(b))]
            if not have:
                out["사업예산 금액"][f"금액을 청크에서 찾지 못함 → {origin_amount(n, src, hw)}"] += 1
                notes["금액을 청크에서 찾지 못한 문서"].append(info["doc_id"])
            else:
                out["사업예산 금액"]["금액을 청크에서 찾음"] += 1
                out["사업예산 금액"]["금액과 예산 항목명이 같은 청크에 있음"] += any(LABEL.search(b) for b in have)
                tri = any(LABEL.search(b) and VAT_WORD.search(b) for b in have)
                out["사업예산 금액"]["금액·예산 항목명·부가세 표기가 같은 청크에 동시에 있음"] += tri
                if not tri:
                    notes["금액·항목명·부가세가 같은 청크에 동시에 없는 문서"].append(info["doc_id"])
                expect = {"true": "포함", "false": "제외"}.get(m["vat_included"].strip().lower())
                if expect:
                    out["부가세 표기"]["대상(vat_included 가 있고 금액을 청크에서 찾은 문서)"] += 1
                    st = set()
                    for b in have:
                        for v, s, e in amounts(b):
                            if v == n:
                                st.add(vat_state(b[max(0, s - 80):e + 80]))
                    st -= {"표기 없음"}
                    if not st:
                        out["부가세 표기"]["금액 곁(앞뒤 80자)에 부가세 표기 없음"] += 1
                    elif st == {expect}:
                        out["부가세 표기"]["메타데이터와 같음"] += 1
                    else:
                        out["부가세 표기"]["메타데이터와 다르거나 복수 조건"] += 1
                        notes["부가세 표기가 메타데이터와 다른 문서"].append(info["doc_id"])

        if is_struct:
            out["기관·사업명(머리말)"]["대상"] += 1
            ok = all(info["org"][:30] in c["text"].split("\n", 1)[0] and sq(info["biz"].strip()[:60]) in sq(c["text"].split("\n", 1)[0]) for c in chunks)
            out["기관·사업명(머리말)"]["모든 청크의 머리말에 있음"] += ok
            out["기관·사업명(머리말)"]["사업명이 60자를 넘어 머리말에서 잘림"] += len(info["biz"].strip()) > 60
        no = re.sub(r"[\s\-]", "", m["notice_no"])
        if no:
            out["공고번호"]["대상"] += 1
            if no in src.replace("-", ""):
                out["공고번호"]["청크 안에 있음"] += any(no in b.replace("-", "") for b, _ in body)
            else:
                out["공고번호"][f"원문에 없음 → {origin(no)}"] += 1
    res = {k: dict(v) for k, v in out.items()}
    res["문서 목록"] = dict(notes)
    return res


def main(root: Path) -> dict:
    docs = C.load(root)
    res = {}
    for name in FILES:
        by = {}
        for line in (root / "data" / "processed" / FILES[name]).read_text(encoding="utf-8").splitlines():
            c = json.loads(line)
            by.setdefault(c["doc_id"], []).append(c)
        res[name] = {"숫자 보존": numbers(docs, by), "부모·자식 무결성": {**parents(by), "조각 사이 빠진 글": gaps(docs, by)},
                     "구조·제목": structure_checks(by), "표 단위 표기": unit_notes(docs, by), "근거 보존": evidence(root, docs, by)}
    (root / "data" / "processed" / "chunk_quality_check.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# 청킹 품질 검사 (임베딩·검색 없이 코드로 잰 것)", "",
             "검색·답변 정확도는 재지 않았습니다(담당 범위 밖). 근거 보존율의 기준은 메타데이터 CSV(팀 초안·확인 전)이며, 원문에도 없는 값은 청크 탓으로 세지 않고 원인을 따로 적었습니다.", ""]
    for sec in ("숫자 보존", "부모·자식 무결성", "구조·제목", "표 단위 표기", "근거 보존"):
        lines += [f"## {sec}", ""]
        keys = sorted({k for n in FILES for k in res[n][sec]})
        for k in keys:
            lines += [f"- {k}"] + [f"  - {n}: {json.dumps(res[n][sec].get(k), ensure_ascii=False)}" for n in FILES]
        lines.append("")
    (root / "data" / "processed" / "chunk_quality_check.md").write_text("\n".join(lines), encoding="utf-8")
    return res


if __name__ == "__main__":
    out = main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
    print(json.dumps(out["구조 기반"], ensure_ascii=False, indent=1)[:9000])
