"""결과표를 요약한다: 눈 확인 정밀도, 장 분포, 불일치 목록, 눈으로 본 값과 파싱 값 대조."""
import csv
import re
from collections import Counter
from pathlib import Path

INFOS = ["요구조건", "대상기관", "예산", "제출방식"]


def chapter_kind(title: str) -> str:
    """장 제목을 큰 갈래로 묶는다."""
    if title in ("(표지·목차)", "(장 없음)"):
        return title
    t = re.sub(r"\s", "", title)
    if re.search(r"제안요청|요구|과업", t):
        return "제안요청 내용"
    if re.search(r"제안안내|제안서|작성|입찰|제출|참가|공모|안내사항|제안일반", t):
        return "제안 안내·작성·제출"
    if re.search(r"평가|협상|심사", t):
        return "평가·협상"
    if re.search(r"개요|일반|현황|배경|사업안내|사업의안내", t):
        return "사업 개요·현황"
    if re.search(r"추진|방안|계획|내용|범위", t):
        return "사업 추진·내용"
    return "기타(별지·계약조건 등)"


def precision(rows: list[dict]) -> list[dict]:
    """정보별: 대표쪽을 눈으로 본 건수와 맞음/일부/아님."""
    out = []
    for i in INFOS:
        c = Counter(r[f"{i}_눈확인"] for r in rows)
        seen = c["맞음"] + c["일부"] + c["아님"]
        out.append({"정보": i, "눈으로 본 대표쪽": seen, "맞음": c["맞음"], "일부": c["일부"], "아님": c["아님"],
                    "맞음 비율": f"{c['맞음'] / seen:.0%}" if seen else "-",
                    "후보 없음(98건 중)": sum(v for k, v in c.items() if k.startswith("후보없음")),
                    "안 봄": c["안 봄"]})
    return out


def chapter_dist(rows: list[dict]) -> dict:
    """정보별 대표쪽이 놓인 장 갈래 분포(98건)."""
    return {i: Counter(chapter_kind(r[f"{i}_장"]) for r in rows if r[f"{i}_대표쪽"]) for i in INFOS}


def load_log(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def eye_problems(log: list[dict]) -> list[dict]:
    return [r for r in log if r["판정"] in ("아님", "일부")]


def amount_check(log: list[dict], pages: dict) -> list[tuple]:
    """눈으로 읽은 예산 값(메모)이 파싱 쪽 글에도 같은 숫자로 있는지. -> [(doc, 쪽, 값, 있음?)]"""
    out = []
    for r in log:
        if r["정보"] != "예산" or r["판정"] != "맞음":
            continue
        txt = re.sub(r"[\s,]", "", pages[r["doc_id"]][int(r["쪽"])]["text"])
        for m in re.finditer(r"(\d+(?:백만|천)?)원", r["메모"]):
            out.append((r["doc_id"], int(r["쪽"]), m.group(1), m.group(1) in txt or m.group(1) + "원" in txt))
    return out
