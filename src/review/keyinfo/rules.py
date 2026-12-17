"""네 가지 정보의 후보 쪽을 고르는 규칙. 쪽 하나의 글을 받아 점수(0이면 후보 아님)를 돌려준다.

점수는 '맞을 가능성'의 거친 순서일 뿐이다. 맞는지는 원본 PDF 쪽 이미지를 사람이 보고 정한다.
"""
import re

AMT = r"(?:\d[\d,\.]*\s*(?:억|백만|천만|천|만)?\s*원|금\s*[일이삼사오육칠팔구십백천만억조영공]+\s*원|\d[\d,]{4,}\s*(?:원)?)"
DATE = r"20\d{2}\s*[.\-년]\s*\d{1,2}\s*[.\-월]\s*\d{1,2}"

REQ_ROW = re.compile(r"요구\s*사항\s*(?:고유\s*)?(?:번호|ID)|고유\s*번호")
REQ_CODE = re.compile(r"\b[A-Z]{2,5}\s?[-_]\s?(?:[가-힣A-Z]{1,12}\s?[-_]\s?)?\d{1,4}\b")
BUD_CTX = re.compile(r"예\s*산|추정\s*가\s*격|추정\s*금\s*액|사\s*업\s*비|사\s*업\s*금\s*액|기초\s*금\s*액|계약\s*금\s*액|용역\s*비|집행\s*한도|용역\s*금\s*액|과\s*업\s*비|설계\s*금\s*액|사업\s*규모|사업\s*예정\s*금액")
SUB_STRONG = re.compile(r"(?:제안서?|입찰서?)\s*(?:제출|접수)\s*(?:기한|기간|마감|일시|장소|방법|처)|제출\s*(?:기한|기간|마감|일시|장소|방법|처)|접수\s*(?:기한|기간|마감|장소|방법|처)|입찰\s*마감\s*(?:일시|기한)|제안\s*마감|마감\s*일시|서류\s*제출\s*(?:기한|장소|방법)")
SUB_WEAK = re.compile(r"제출\s*서류|제안서\s*제출|입찰서")
SUB_PLACE = re.compile(r"방문|우편|등기|이메일|e-?mail|전자입찰|나라장터|G2B|직접\s*제출|제출\s*장소|접수\s*장소")
ORG_CTX = re.compile(r"발주\s*(?:기관|처|부서)|수요\s*기관|주관\s*기관|계약\s*(?:기관|부서)|사업\s*주관|발주\s*(?:자)|대상\s*기관|도입\s*기관|사업\s*시행")


def req_score(text: str) -> int:
    """요구사항 번호 행이 있는 표 + 요구사항 번호 꼴이 여럿."""
    if not REQ_ROW.search(text):
        return 0
    return 3 + min(len(set(REQ_CODE.findall(text))), 10)


def bud_score(text: str) -> int:
    """예산 단어와 금액 표기가 같은 줄(또는 이웃 줄)에 있는 곳의 수."""
    n, lines = 0, text.splitlines()
    for i, ln in enumerate(lines):
        if BUD_CTX.search(ln):
            seg = " ".join(lines[i:i + 2])
            if re.search(AMT, seg):
                n += 1
    return n


def sub_score(text: str) -> int:
    """강한 제출 단어(기한·마감·일시·장소·방법)가 있어야 후보. 날짜·방법 단어·약한 단어는 가산."""
    n = len(SUB_STRONG.findall(text))
    if n == 0:
        return 0
    return 2 * n + (1 if SUB_PLACE.search(text) else 0) + (1 if re.search(DATE, text) else 0) + min(len(SUB_WEAK.findall(text)), 2)


def org_score(text: str, agency: str = "", front: bool = False) -> int:
    """발주·수요기관 말이 있는 곳. 문서 이름 앞부분(기관명)이 같은 쪽에 있으면 가산, 기관명 없이 말만 있으면 약하게 센다."""
    if REQ_ROW.search(text):      # 요구사항 상세표 쪽에는 '발주기관'이 요구 문장 속에 나올 뿐
        return 0
    n = len(ORG_CTX.findall(text))
    flat = re.sub(r"\s", "", text)
    name = re.sub(r"[\s()（）㈜]", "", agency)
    hit = bool(name) and name[:6] in flat
    if hit and front:             # 표지·목차 쪽은 기관 이름만 있어도 후보(표지에 발주기관이 적힌다)
        return n + 1
    if hit and n:
        return n + 3
    return 1 if hit and re.search(r"사업\s*명|사\s*업\s*명|용역\s*명", text) else (n // 2 if n >= 2 else 0)


RULES = {"요구조건": req_score, "대상기관": org_score, "예산": bud_score, "제출방식": sub_score}
