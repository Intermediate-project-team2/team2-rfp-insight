"""표 안의 표를 바깥 표 밖으로 뺀다.

안쪽 표가 있던 자리에는 [표 안의 표 1] 이라고 적고, 안쪽 표는 같은 이름을 달아 바깥 표 바로 뒤에 둔다. 번호는 문서마다 1부터 이어진다.
요구사항 표에서 뺀 표는 제목에 요구사항 번호와 명칭도 적는다. 내용이 번호에서 떨어지지 않게 하려는 것이다.
목차와 서식을 가려낼 때는 안쪽 표가 바깥 칸에 글로 펼쳐져 있어야 하므로, 가려낸 다음에 뺀다.
"""
import re

from .text import MOVED, MOVED_FROM, MOVED_TABLE, squash

NUMBER_LABEL = re.compile(r"(?:상세)?(?:요구사항|요건)?(?:고유)?(?:번호|ID)", re.I)
NAME_LABEL = re.compile(r"(?:상세)?(?:요구사항|요건)(?:명칭|명|이름|제목)|명칭")
NUMBER = re.compile(r"(?=.*\d)[A-Z][A-Z0-9가-힣/·_–-]{2,29}")                 # SFR-001, SFR-교육과정인증-001


def requirement_of(rows, last):
    """rows 의 last 번째 행이 속한 요구사항의 (번호, 명칭). 이름 칸의 오른쪽이나 아래에 적힌 값을 읽는다. 없으면 빈 글"""
    number = name = ""
    if not any("요구사항" in squash(cell) or "요건" in squash(cell) for row in rows[: last + 1] for cell in row):
        return number, name
    number_column = name_column = None
    alone = ""                                                    # 이름 칸 없이 번호만 적힌 행의 번호
    for row in rows[: last + 1]:
        before, words = alone, [squash(c) for c in row if c]
        alone = words[0] if len(words) == 1 and NUMBER.fullmatch(words[0]) else ""
        for i, cell in enumerate(row):
            label, value = re.sub(r"^[\W①-⑳]+", "", squash(cell)), next((c for c in row[i + 1:] if c), "")
            if NUMBER_LABEL.fullmatch(label):
                if NUMBER.fullmatch(squash(value)):
                    number, name, number_column = squash(value), "", None
                else:                                             # 오른쪽이 번호가 아니면 이 열의 아래쪽에 번호가 있다
                    number_column = i
            elif NAME_LABEL.fullmatch(label):
                if number_column is None:
                    number = before or number
                    name = " ".join(value.split())
                else:
                    name_column = i
            elif i == number_column and NUMBER.fullmatch(label):
                number, name = label, " ".join(row[name_column].split()) if name_column is not None and name_column < len(row) else ""
    return number, name if len(name) <= 60 else ""


def pull_out(blocks, names):
    """표마다 안쪽 표를 빼서 바로 뒤에 놓는다. names: 안쪽 표마다 붙인 번호. 같은 문서에서는 같은 것을 넘겨야 이름이 어긋나지 않는다."""
    label = lambda key: f"표 안의 표 {names.setdefault(key, len(names) + 1)}"
    out, lifted = [], None                                        # lifted: 다음에 나올 표가 설명(캡션)에서 옮긴 표라면 그 이름
    for b in blocks:
        if b["type"] == "text" and (MOVED_FROM.search(b["text"]) or MOVED_TABLE.search(b["text"])):
            if m := MOVED_TABLE.search(b["text"]):
                lifted = label(ord(m[1]) - MOVED[1])
            text = MOVED_FROM.sub(lambda m: f"[{label(ord(m[1]) - MOVED[0])}]", MOVED_TABLE.sub("", b["text"])).strip()
            if text:
                out.append(dict(b, text=text))
            continue
        if b["type"] != "table":
            out.append(b)
            continue
        b = dict(b)
        cells, rows = b.pop("inner", ()), [list(row) for row in b["rows"]]
        if lifted:
            b, lifted = b | {"name": lifted, "title": ""}, None
        inside = []
        for r, c, pieces in cells:
            title = b["title"] if b.get("title") else " ".join(filter(None, requirement_of(b["rows"], r)))
            for piece in pieces:
                if isinstance(piece, dict):
                    # 쪽을 모르는 표는 바깥 표의 쪽을 따른다. attached: 첨부물 안의 표인지
                    more = {"attached": b["attached"]} if "attached" in b else {}
                    inside.append(piece | more | {"pages": piece["pages"] or b["pages"], "name": label(id(piece)), "title": title})
            rows[r][c] = "\n".join(filter(None, (f"[{label(id(p))}]" if isinstance(p, dict) else p for p in pieces)))
        out.append(b | {"rows": rows})
        out += pull_out(inside, names)
    return out


def heading(block):
    """안쪽 표 위에 적는 제목. 안쪽 표가 아니면 빈 글"""
    return f"[{block['name']}] {block['title']}".strip() if block["type"] == "table" and block.get("name") else ""
