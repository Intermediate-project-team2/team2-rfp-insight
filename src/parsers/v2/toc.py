"""목차만 있는 쪽 찾기. 문서 앞 20쪽만 본다."""
import re

from .forms import OPEN, read_label
from .text import squash

TOC_TITLE = re.compile(r"[\W_]*(?:표|그림)?(?:목차|차례|순서|contents)[\W_]*", re.I)
TOC_ENTRY = re.compile(r"\S.*(?:\t|\s{2,}|[.·…‥⋯∙\-─]{2,})[\s.·…\-─]*\d+[\s\-]*$|\S.*[.·…‥⋯∙\-─]{4,}\s*$")          # 제목 …… 12
TOC_ITEM = re.compile(r"^\W*(?:[Ⅰ-Ⅻ]|[IVX]+\s*\.|\d+(?:[.-]\d+)*\s*[.)]|[가-하]\s*[.)]|제\s*\d+\s*[장절]|[①-⑳]|별\s*[지첨표]|붙\s*임|서\s*식|첨\s*부|\d+$)")


def whole_lines(lines):
    """PDF의 글에서 두 줄로 떨어진 한 줄을 잇는다: 제목과 쪽번호, "목"과 "차". lines는 (줄, 표의 칸인지) 목록이고 표의 칸은 잇지 않는다."""
    out, before = [], True
    for line, in_table in lines:
        join = out and not in_table and not before
        before = in_table
        if join and re.fullmatch(r"\s*\d{1,3}\s*", line) and not re.search(r"\d\s*$", out[-1]):
            out[-1] += "\t" + line.strip()
        elif join and len(out) <= 3 and len(squash(line)) <= 2 and TOC_TITLE.fullmatch(squash(out[-1] + line)):
            out[-1] += line
        else:
            out.append(line)
    return out


def find_toc(blocks):
    """목차만 있는 쪽을 찾는다. 반환: (목차에 속하는 블록 번호, 쪽번호). 목차와 본문이 함께 있는 쪽은 건드리지 않는다."""
    lines = {}
    for b in blocks:
        for page in range(b["pages"][0], b["pages"][-1] + 1) if b["pages"] and b["type"] != "image" else []:
            cells = [b.get("text", "")] + [cell for row in b.get("rows", []) for cell in row]
            lines.setdefault(page, []).extend((line, b["type"] == "table") for cell in cells for line in cell.split("\n") if line.strip())
    lines = {page: whole_lines(found) for page, found in lines.items()}
    toc = set()
    for page in sorted(p for p in lines if p <= 20):              # 문서 앞부분만 본다. 뒤쪽의 '제안서 목차'는 작성 지침이다
        titled = any(TOC_TITLE.fullmatch(squash(line)) for line in lines[page][:3])
        rest = [line for line in lines[page] if not TOC_TITLE.fullmatch(squash(line))]
        entries = sum(bool(TOC_ENTRY.match(line)) for line in rest)
        fits = sum(bool(TOC_ENTRY.match(line) or TOC_ITEM.match(line) and len(line) <= 50) for line in rest)
        # 제목이 '목차'이고 줄 끝에 쪽번호가 달린 줄이 많으면, 나머지 줄은 짧기만 하면 된다
        short = titled and entries >= 3 and entries >= len(rest) * 0.6 and max(map(len, rest)) <= 80
        if len(rest) < 3 or fits < len(rest) * 0.9 and not short:
            continue
        if entries >= max(3, len(rest) * 0.5) or titled or page - 1 in toc and entries:
            toc.add(page)
    found = {i for i, b in enumerate(blocks) if b["pages"] and set(range(b["pages"][0], b["pages"][-1] + 1)) <= toc}
    # 목차의 끝부분이 본문과 한 쪽에 있으면, 그 쪽 맨 앞에서 목차 모양이 이어지는 데까지만 목차로 본다
    for page in sorted(toc):
        run = []
        for i, b in enumerate(blocks):
            if page + 1 not in toc and b["pages"] == [page + 1] and b["type"] != "image":
                if b["type"] != "text" or not (TOC_ENTRY.match(b["text"]) or re.match(OPEN, b["text"]) and read_label(b)):
                    break
                run.append(i)
        if any(TOC_ENTRY.match(blocks[i]["text"]) for i in run):
            found |= set(run)
    return found, sorted({p for i in found for p in blocks[i]["pages"]})
