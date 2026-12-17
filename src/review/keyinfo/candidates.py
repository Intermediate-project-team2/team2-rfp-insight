"""문서별 네 정보의 후보 쪽을 뽑는다. 표지·목차(앞 3쪽)와 본문 쪽을 나눠 적는다.

출력: 문서별 dict {정보: {"본문": [(쪽, 점수)...점수순], "표지목차": [쪽...]}}
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chapters as C  # noqa: E402
import rules as R  # noqa: E402

TOP = 5


def page_text(page: dict) -> str:
    """쪽 글. 표 HTML은 글에 이미 들어 있어 따로 합치지 않는다."""
    return page["text"] or ""


import re  # noqa: E402

# 장 제목에 이 말이 있으면 해당 정보가 있을 가능성이 높아 점수를 더한다(규칙 점수의 보조).
CHAPTER_BOOST = {
    "요구조건": (re.compile(r"제안\s*요청|요구\s*사항|과업"), 2),
    "제출방식": (re.compile(r"제안\s*안내|제안서\s*작성|입찰|제출|안내\s*사항|참가"), 2),
    "대상기관": (re.compile(r"개요|일반\s*현황|제안\s*요청|공고"), 2),
    "예산": (re.compile(r"개요|일반\s*현황|공고|입찰"), 1),
}


def agency_of(pages: dict) -> str:
    """문서 이름의 '기관_사업명' 앞부분."""
    return next(iter(pages.values()))["doc"].split("_", 1)[0]


def find(pages: dict) -> dict:
    agency = agency_of(pages)
    chap = C.chapter_map(pages)
    out = {}
    for name, fn in R.RULES.items():
        body, front = [], []
        boost_re, boost = CHAPTER_BOOST[name]
        for p in sorted(pages):
            s = fn(page_text(pages[p]), agency, p <= C.FRONT) if name == "대상기관" else fn(page_text(pages[p]))
            if not s:
                continue
            if p <= C.FRONT:
                front.append((p, s))
            else:
                body.append((p, s + (boost if boost_re.search(chap[p]) else 0)))
        # 대상기관·예산은 앞쪽(사업 개요)에 있을 가능성이 높아 10쪽 단위로 앞선 쪽을 먼저 둔다
        early = name in ("대상기관", "예산")
        body.sort(key=(lambda x: (x[0] // 10, -x[1], x[0])) if early else (lambda x: (-x[1], x[0])))
        out[name] = {"본문": body, "표지목차": [p for p, _ in front]}
    return out
