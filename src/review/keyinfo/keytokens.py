"""쪽 글에서 정보별 '값' 조각(금액 숫자, 날짜, 요구사항 번호, 기관 이름 조각)을 뽑는다.

PDF 쪽의 글자층과 맞춰 보는 데만 쓴다. 값은 공백·쉼표를 없앤 꼴로 돌려준다.
"""
import re

import rules as R

AMT_NUM = re.compile(r"\d[\d,]{4,}")
DATE_RE = re.compile(r"(20\d{2})\s*[.\-년]\s*(\d{1,2})\s*[.\-월]\s*(\d{1,2})")


def squeeze(s: str) -> str:
    return re.sub(r"[\s,]", "", s)


def tokens(info: str, text: str) -> list[str]:
    if info == "요구조건":
        return sorted({squeeze(c) for c in R.REQ_CODE.findall(text)})[:12]
    if info == "예산":
        out = []
        lines = text.splitlines()
        for i, ln in enumerate(lines):
            if R.BUD_CTX.search(ln):
                out += [squeeze(m) for m in AMT_NUM.findall(" ".join(lines[i:i + 2]))]
        return sorted(set(out))[:6]
    if info == "제출방식":
        out = {f"{y}{int(m):02d}{int(d):02d}" for y, m, d in DATE_RE.findall(text)}
        tails = []
        for m in R.SUB_STRONG.finditer(text):
            tail = re.sub(r"^[\s:：|)\]]*", "", text[m.end():m.end() + 30])
            tail = squeeze(re.split(r"[|\n<]", tail)[0])[:8]
            if len(tail) >= 4 and not tail.startswith("20"):
                tails.append(tail)
        return sorted(out)[:4] + sorted(set(tails))[:3]
    if info == "대상기관":
        out = []
        for m in R.ORG_CTX.finditer(text):
            tail = re.sub(r"^[\s:：|)\]]*", "", text[m.end():m.end() + 30])
            tail = squeeze(re.split(r"[|\n<]", tail)[0])[:10]
            if len(tail) >= 3:
                out.append(tail)
        return sorted(set(out))[:4]
    return []


def in_pdf(info: str, tok: str, pdf_text: str) -> bool:
    """PDF 글자층에 값이 있는가. 날짜는 숫자만 모아 비교한다."""
    flat = squeeze(pdf_text)
    if info == "제출방식" and tok.isdigit() and len(tok) == 8:
        return any(tok == f"{y}{int(m):02d}{int(d):02d}" for y, m, d in DATE_RE.findall(pdf_text))
    return tok in flat
