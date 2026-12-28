"""파싱 최종본에서 공고 단위 메타데이터 표를 만든다 (규칙 추출, API 없음).

사용: python -I -X utf8 src/parsers/v1/build_metadata.py <데이터 폴더> [최종본 폴더]
- 최종본 폴더를 주면 그 최종본에서 뽑아 그 폴더에 쓴다(build_final.py 와 같은 인자). 생략하면 기준(data/parsed/final)
- 결과: data/parsed/metadata_draft.csv, 다른 최종본이면 그 폴더의 metadata_draft.csv. 값마다 근거 쪽(PDF 쪽)과 원문을 함께 남긴다.
- 사람이 verified 를 채운 행은 덮어쓰지 않는다. 다른 최종본의 초안을 처음 만들 때는 기준 초안에서 그 행을 가져온다.
- 못 찾은 값은 비워 둔다. 추측하지 않는다.
"""
import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402
from make_doc_ids import read_rows  # noqa: E402

NFC = lambda s: unicodedata.normalize("NFC", s or "")

# ---- 예산
B_LABEL = r"(용\s*역\s*비\s*용?|총?\s*사\s*업\s*비|(?:총\s*)?사\s*업\s*예\s*산|소\s*요\s*예\s*산|예\s*산\s*액|추\s*정\s*가\s*격|기\s*초\s*금\s*액|배\s*정\s*예\s*산|사\s*업\s*금\s*액|사\s*업\s*규\s*모|예\s*산)"
# "1억 5천만 원", "1억5,000만원", "300백만원", "3.5억"처럼 단위가 섞인 금액을 통째로 읽는다
NUM = r"\d[\d,]*(?:\.\d+)?"
AMT = (rf"(?:(?:{NUM}\s*(?:억|천\s*만|백\s*만|만|천)\s*){{1,3}}(?:{NUM}\s*)?원"
       rf"|{NUM}\s*억|{NUM}\s*원)")
MONEY = re.compile(B_LABEL + r"([^\n]{0,45}?)(" + AMT + ")")
# 같은 줄에 ", H/W 000백만원"처럼 항목이 이어지면 합산 대상
MORE = re.compile(r"\s*[,+]\s*([A-Za-z가-힣/ ]{1,12}?)\s*(" + AMT + ")")


def to_won(text):
    """"1억 2천500만원"처럼 섞인 금액: 천·백 자리를 합친 뒤 억·만을 곱한다."""
    total = part = 0.0
    num = None
    for t in re.findall(rf"{NUM}|[억만천백]", text):
        if t in ("천", "백"):
            part += (1 if num is None else num) * {"천": 1000, "백": 100}[t]
            num = None
        elif t in ("억", "만"):
            total += ((part + (num or 0)) or 1) * {"억": 10**8, "만": 10**4}[t]
            part, num = 0.0, None
        else:
            part += num or 0
            num = float(t.replace(",", ""))
    return int(round(total + part + (num or 0)))


BTYPE = [("추정가격", "추정가격"), ("배정예산", "배정예산"), ("기초금액", "기초금액")]


# 한글로만 적은 금액: "일금 일억이천만원"
HAN = re.compile(B_LABEL + r"([^\n]{0,20}?(?:일\s*금|금))\s*([일이삼사오육칠팔구십백천만억\s]{2,30}?)\s*원")
# 원 없이 숫자만: "예산: 50,000,000"
BARE = re.compile(r"(예\s*산|사\s*업\s*비)\s*[:：]\s*(\d{1,3}(?:,\d{3}){2,})(?!\s*[\d,]*\s*(?:원|천|백|만|억))")


def han_number(text):
    digits = {c: i for i, c in enumerate("일이삼사오육칠팔구", 1)}
    total = part = num = 0
    for c in re.sub(r"\s", "", text):
        if c in digits:
            num = digits[c]
        elif c in "십백천":
            part += (num or 1) * {"십": 10, "백": 100, "천": 1000}[c]
            num = 0
        else:
            total += (part + num or 1) * {"만": 10**4, "억": 10**8}[c]
            part = num = 0
    return total + part + num


def clip_quote(t, start, end, stop):
    """인용문 = t[start:end] 를 공백 하나로 모은 글. 금액이 든 줄이 끝나는 곳(stop 이후 첫 줄바꿈)에서 자른다.
    글자 수로만 자르면 다음 줄의 다른 항목(예: 다음 번호 제목)까지 인용문에 들어간다(청킹 근거 보존 검사에서 발견, E003)."""
    seg = t[start:end]
    k = seg.find("\n", max(0, stop - start))
    if k != -1:
        seg = seg[:k]
    return re.sub(r"\s+", " ", seg).strip()


def budget(plist):
    found = []
    # "소요예산:" 다음 줄에 금액이 오는 경우를 한 줄로 잇는다
    plist = [(pg, re.sub(r"([:：])[ \t]*\n\s*", r"\1 ", t)) for pg, t in plist]
    for pg, t in plist:
        for m in MONEY.finditer(t):
            ctx = t[max(0, m.start() - 15): m.end() + 45]
            # 법령 기준 금액("20억원 이상", "대기업 참여 하한")과 실적 요건은 예산이 아니다
            around = t[max(0, m.start() - 30): m.end() + 14]
            if re.search(r"이상|이하|미만|초과|실적|예시|지체|하한|대기업", around):
                continue
            v = to_won(m.group(3))
            parts, pos = [v], m.end()
            while (more := MORE.match(t, pos)):
                parts.append(to_won(more.group(2)))
                pos = more.end()
            total = sum(parts)
            if not 5_000_000 <= v <= 200_000_000_000:
                continue
            label = re.sub(r"\s", "", m.group(1))
            vat = ""
            if re.search(r"(부가\s*(가치)?\s*세|VAT|V\.A\.T)[^\n)]{0,8}(별도|제외|미포함)", ctx, re.I):
                vat = "false"
            elif re.search(r"(부가\s*(가치)?\s*세|VAT|V\.A\.T)[^\n)]{0,8}포함", ctx, re.I):
                vat = "true"
            btype = next((n for k, n in BTYPE if k in label), "사업예산")
            q0, q1, qstop = max(0, m.start() - 15), m.end() + 45, m.end()
            if len(parts) > 1:
                q1, qstop = pos + 30, pos
                btype = "항목 합계(" + "+".join(f"{x:,}" for x in parts) + ")"
                v = total
            found.append((v, btype, vat, pg, clip_quote(t, q0, q1, qstop)))
    if not found:   # 숫자+단위 표기가 없을 때만 한글 금액, 단위 없는 숫자를 본다
        for pg, t in plist:
            for m in list(HAN.finditer(t)) + list(BARE.finditer(t)):
                v = han_number(m.group(3)) if m.re is HAN else int(m.group(2).replace(",", ""))
                if v >= 5_000_000:
                    ctx = clip_quote(t, max(0, m.start() - 15), m.end() + 45, m.end())
                    vat = "true" if re.search(r"(부가\s*(가치)?\s*세|VAT)[^\n)]{0,8}포함", ctx, re.I) else ""
                    found.append((v, "사업예산", vat, pg, ctx))
    if not found:   # "사업예산" 제목 아래 표에 "금 000,000천원"처럼 적힌 경우. 첫 금액이 합계 행
        for pg, t in plist:
            m = re.search(r"사\s*업\s*예\s*산[\s\S]{0,250}?금\s*(" + AMT + ")", t)
            if m and to_won(m.group(1)) >= 5_000_000:
                found.append((to_won(m.group(1)), "사업예산", "", pg, re.sub(r"\s+", " ", m.group(0))[:120]))
                break
    return found


# ---- 사업기간
D_LABEL = re.compile(r"(?:사\s*업|용\s*역|과\s*업|수\s*행|계\s*약)\s*기\s*간\s*[\]\)】]?\s*[:：]?\s*([^\n]{2,70})")
D_VALUE = re.compile(r"(\d{1,4})\s*(개월|일(?![자시정련반괄부])|년간)")
D_DATE = re.compile(r"(20\d\d|['’]\d\d)\s*[.년-]\s*\d{1,2}\s*[.월-]?\s*\d{0,2}")


def duration(plist):
    for pg, t in plist:
        for m in D_LABEL.finditer(t):
            text = m.group(1).strip()
            if "…" in text or re.match(r"(산정|종합|변경|연장|중|내|동안)", text):
                continue
            v = D_VALUE.search(text)
            d = D_DATE.search(text)
            if not v and not d and "계약" not in text:
                continue
            if not v and not d and not re.search(r"\d", text):
                continue
            val = unit = ""
            if v and not (d and d.start() <= v.start() < d.end()) and not re.search(r"월\s*$", text[:v.start()]):
                val, unit = v.group(1), "년" if v.group(2) == "년간" else v.group(2)
            basis = ("계약일 기준" if re.search(r"계약|착수", text) else "") or ("날짜 지정" if d else "")
            text = re.split(r"(?<=.{4})(?:\s*[❍○□ㅇ◦]\s|\s+(?=사\s*업\s*(?:비|예산|금액)))", re.sub(r"\s+", " ", text))[0]
            return val, unit, basis, text.strip()[:70], pg
    return "", "", "", "", ""


# ---- 제출 마감 (연월일이 본문에 적힌 경우만)
DL = re.compile(r"(?:제\s*출\s*기\s*한|마\s*감\s*일\s*시?|접\s*수\s*마\s*감|제\s*출\s*일\s*시|접\s*수\s*기\s*간|제\s*출\s*마\s*감|입\s*찰\s*마\s*감)([^\n]{0,90})")
YMD = re.compile(r"(20\d\d)\s*[.년/-]\s*(\d{1,2})\s*[.월/-]\s*(\d{1,2})")
HM = re.compile(r"(\d{1,2})\s*[:시]\s*(\d{2})?")


def deadline(plist):
    for pg, t in plist:
        for m in DL.finditer(t):
            s = m.group(1)
            ds = list(YMD.finditer(s))
            if not ds:
                continue
            d = ds[-1]
            y, mo, da = int(d.group(1)), int(d.group(2)), int(d.group(3))
            if not (1 <= mo <= 12 and 1 <= da <= 31):
                continue
            tail = s[d.end(): d.end() + 30]
            rng = re.search(r"[~∼〜]\s*(\d{1,2})\s*[:시]\s*(\d{2})?", tail)
            h = rng or HM.search(tail[:20])
            out = f"{y:04d}-{mo:02d}-{da:02d}"
            if h and int(h.group(1)) < 24:
                out += f"T{int(h.group(1)):02d}:{int(h.group(2) or 0):02d}"
            return out, pg, re.sub(r"\s+", " ", m.group(0))[:90]
    return "", "", ""


def category(name):
    for pat, c in [(r"ISP|ISMP|BPR|컨설팅|타당성|마스터플랜|전략계획", "ISP/컨설팅"), (r"유지\s*(보수|관리)", "유지보수"),
                   (r"고도화|변경|기능\s*개선|개선|개량|개편|재개발|재구축|업그레이드", "고도화"),
                   (r"구축|개발|도입|제작", "구축"), (r"운영|위탁", "운영")]:
        if re.search(pat, name, re.I):
            return c
    return "기타"


def merge_g2b(r, g):
    """나라장터 값으로 빈 칸만 채운다."""
    r["notice_no"], r["notice_date"] = g["notice_no"], g["notice_date"]
    r["other_notices"], r["g2b_budget_krw"] = g["other_notices"], g["budget_krw"]
    if g["bid_deadline"] and not r["bid_deadline"]:
        r.update(bid_deadline=g["bid_deadline"], deadline_time="확인", deadline_source="나라장터",
                 deadline_quote=f"나라장터 {g['notice_no']} 입찰마감일시")
    total, ex_vat = int(g["budget_krw"] or 0), int(g["price_ex_vat"] or 0)
    with_vat = bool(total and ex_vat and abs(ex_vat * 1.1 - total) <= 10)   # 배정예산 = 추정가격 + 10%
    if total and not r["budget_krw"]:
        r.update(budget_krw=total, budget_type="배정예산(나라장터)", vat_included="true" if with_vat else "",
                 budget_quote=f"나라장터 {g['notice_no']} 배정예산")
    elif with_vat and not r["vat_included"] and int(r["budget_krw"] or 0) == total:
        r["vat_included"] = "true"


METADATA_SOURCES = {P.KEYWORDS: "분야·기술 태그·키워드", P.G2B_VALUES: "공고 번호·공고일, 문서에 없는 마감일·예산", P.CORRECTIONS: "원문을 읽고 고친 값"}


def warn_missing_sources(root: Path) -> None:
    """없어도 파싱은 되지만 메타데이터의 값이 비는 입력을 알린다. 모르고 서버 DB 에 넣으면 있던 값이 사라진다."""
    missing = [f"{name}({what})" for name, what in METADATA_SOURCES.items() if not (root / name).exists()]
    if missing:
        print(f"경고: 메타데이터에 채울 입력이 없다. 괄호 안의 값이 빈다: {', '.join(missing)}", flush=True)


def confirmed_rows(draft: Path, baseline: Path) -> dict:
    """사람이 verified 를 채운 행 {번호: 행}. 초안이 아직 없으면(버전을 처음 만들 때) 기준 초안에서 가져온다."""
    source = draft if draft.exists() else baseline
    if not source.exists():
        return {}
    with open(source, encoding="utf-8-sig", newline="") as f:
        rows = {r["doc_id"].zfill(3): r for r in csv.DictReader(f) if r.get("verified", "").strip()}
    print("사람 확인 행 보존", len(rows))
    return rows


def main(root: Path, final: Path | None = None) -> None:
    warn_missing_sources(root)
    pages = defaultdict(list)
    for r in map(json.loads, open(root / (final or P.FINAL) / P.FINAL_PAGES, encoding="utf-8")):
        pages[r["doc_id"].lstrip("R")].append((r["page"], re.sub(r"<br>|\|", " ", r["text"])))      # 최종본은 R001, 번호표는 001
    ids = read_rows(root)
    base = {NFC(x["파일명"]).rsplit(".", 1)[0].strip(): x
            for x in csv.DictReader(open(root / P.DOCUMENT_LIST, encoding="utf-8-sig"))}

    kw_file = root / P.KEYWORDS   # 사람/LLM 이 작성해 둔 키워드
    kw = {r["doc_id"].zfill(3): r["keywords"] for r in csv.DictReader(open(kw_file, encoding="utf-8-sig"))} if kw_file.exists() else {}
    cat = {r["doc_id"].zfill(3): r["category"] for r in csv.DictReader(open(kw_file, encoding="utf-8-sig")) if r.get("category")} if kw_file.exists() else {}
    tag = {r["doc_id"].zfill(3): r for r in csv.DictReader(open(kw_file, encoding="utf-8-sig"))} if kw_file.exists() else {}
    rows = []
    for m in ids:
        did = m["doc_id"]
        b = base.get(NFC(m["doc"]).strip(), {})
        agency, name = b.get("발주기관", ""), b.get("사업명", "")
        if not agency:
            agency, _, name = NFC(m["doc"]).partition("_")
        plist = pages[did]
        fb = budget(plist)
        pick = next((x for x in fb if x[1].startswith("항목 합계")), None) or next((x for x in fb if x[1] == "사업예산"), fb[0] if fb else None)
        others = sorted({x[0] for x in fb} - {pick[0]}) if pick else []
        old = re.sub(r"[^\d]", "", b.get("예산(추출값)", ""))
        check = []
        if others:
            check.append("본문에 다른 금액 " + "/".join(f"{v:,}" for v in others[:3]))
        if old and pick and int(old) != pick[0]:
            check.append(f"이전 추출값 {int(old):,}과 다름")
        if old and not pick:
            check.append(f"이전 추출값만 있음 {int(old):,}")
        dv, du, dbasis, dtext, dpg = duration(plist)
        dl, dlpg, dlq = deadline(plist)
        rows.append({
            "doc_id": did, "file_name": m["original_file"], "agency": agency, "project_name": name,
            "category": cat.get(did) or category(name), "domain": tag.get(did, {}).get("domain", ""),
            "tech_tags": tag.get(did, {}).get("tech_tags", ""), "keywords": kw.get(did, ""),
            "budget_krw": pick[0] if pick else "", "budget_type": pick[1] if pick else "",
            "vat_included": (pick[2] or next((x[2] for x in fb if x[0] == pick[0] and x[2]), "")) if pick else "",
            "budget_page": pick[3] if pick else "", "budget_quote": pick[4] if pick else "",
            "budget_check": "; ".join(check),
            "duration_value": dv, "duration_unit": du, "duration_basis": dbasis, "duration_text": dtext, "duration_page": dpg,
            "bid_deadline": dl, "deadline_time": ("확인" if "T" in dl else "미상") if dl else "", "deadline_page": dlpg, "deadline_quote": dlq,
            "notice_no": "", "notice_date": "", "verified": "",
        })

    for r in rows:
        r.update(deadline_source="문서" if r["bid_deadline"] else "", other_notices="", g2b_budget_krw="")

    g2b_file = root / P.G2B_VALUES   # 나라장터 공고 조회 결과. 문서에 있는 값은 덮지 않는다
    if g2b_file.exists():
        byid = {r["doc_id"]: r for r in rows}
        for g in csv.DictReader(open(g2b_file, encoding="utf-8-sig")):
            merge_g2b(byid[g["doc_id"].zfill(3)], g)

    fix_file = root / P.CORRECTIONS   # 원문을 읽고 고친 값 (근거 포함)
    if fix_file.exists():
        byid = {r["doc_id"]: r for r in rows}
        for f in csv.DictReader(open(fix_file, encoding="utf-8-sig")):
            byid[f["doc_id"].zfill(3)][f["field"]] = f["value"]

    out = P.metadata_draft(root, final)
    prev = confirmed_rows(out, root / P.METADATA_DRAFT)      # verified 칸을 채운 행은 사람이 고친 값이므로 덮어쓰지 않는다
    rows = [{**r, **{k: v for k, v in prev[r["doc_id"]].items() if k in r}} if r["doc_id"] in prev else r for r in rows]
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    n = lambda k: sum(1 for r in rows if r[k] != "")
    print("문서", len(rows), {k: n(k) for k in ["budget_krw", "vat_included", "duration_value", "duration_text", "bid_deadline", "budget_check"]})
    from collections import Counter
    print(Counter(r["category"] for r in rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
