"""쪽 -> 장 제목. 쪽을 순서대로 읽으며 '로마숫자 장 제목'을 만나면 현재 장을 바꾼다.

장 제목을 못 찾은 앞부분은 '(장 없음)'. 표지·목차 쪽(앞 3쪽)은 '(표지·목차)'로 표시한다.
"""
import json
import re
from collections import OrderedDict
from pathlib import Path

ROMAN = re.compile(r"^(?:#+\s*)?([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩIVX]+)\s*[.\s]\s*(\S.{1,40})$")
KOR_JANG = re.compile(r"^(?:#+\s*)?제\s*(\d)\s*장\s*(\S.{0,40})$")
FRONT = 3
NONE, COVER = "(장 없음)", "(표지·목차)"


def load_pages(path: Path) -> "OrderedDict[str, dict[int, dict]]":
    docs: "OrderedDict[str, dict[int, dict]]" = OrderedDict()
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("duplicate_of"):
                continue
            docs.setdefault(r["doc_id"], {})[int(r["page"])] = r
    return docs


def head_of(text: str):
    """쪽 첫머리 3줄에서 장 제목을 찾는다. 목차 줄(점선·쪽번호)은 제외."""
    for line in [l.strip() for l in text.splitlines() if l.strip()][:3]:
        if "…" in line or "···" in line or re.search(r"\.{4,}", line) or re.search(r"\s\d{1,3}$", line):
            continue
        m = ROMAN.match(line) or KOR_JANG.match(line)
        if m:
            return re.sub(r"\s+", " ", f"{m.group(1)}. {m.group(2)}").strip()
    return None


def chapter_map(pages: dict[int, dict]) -> dict[int, str]:
    cur, out = NONE, {}
    for p in sorted(pages):
        h = None if p <= FRONT else head_of(pages[p]["text"])
        if h:
            cur = h
        out[p] = COVER if p <= FRONT else cur
    return out
