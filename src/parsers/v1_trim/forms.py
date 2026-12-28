"""첨부물 가운데 '서식' 을 찾아 버릴지 남길지 정한다.

- [서식 1], <별지서식 7-1호> 처럼 이름표에 '서식' 이 있으면 내용을 버리고 이름, 제목, 쪽만 남긴다.
  다음 이름표(서식, 붙임, 양식, 별첨, 별표)나 다음 장이 나오기 전까지가 한 서식이다.
- 보안 서식과 기준 서식(기준·규정이 적힌 것)은 내용까지 남긴다. 붙임, 양식, 별첨, 별표는 모두 남긴다.
- 서식 목록과 "[서식 5]를 참조" 같은 본문 문장은 건드리지 않는다.
- 서식 하나가 15쪽 이상이거나 문서 앞쪽 30% 안에서 시작하면 본문을 잘못 잡았을 수 있어 버리지 않고 '확인할 점' 에 적는다.
"""
import re

from .text import PICTURE, PICTURE_MARK, squash, text_of_block

NUMBER = r"(?:제?\s*[#-]?\s*[\dⅠ-Ⅻ]+(?:\s*[-~]\s*\d+)*\s*호?(?:\s*의\s*\d+)?)"
KIND = r"(?:별\s*첨|붙\s*임|별\s*지|첨\s*부|별\s*표|참\s*고)"
LEAD = r"^[\s■□]*(?:[①-⑳]\s*)?"                                  # "* 서식 16 …제출" 같은 안내 문장은 이름표가 아니다
OPEN, CLOSE = r"[\[<(【〔「〈《]\s*", r"\s*[\]>)】〕」〉》]"
# 이름표: [서식 1], (별지 제1호 서식), [별첨 서식1-1], <별지서식 7-1호>, [서식], 서식 1 : …
FORM = rf"(?:{KIND}\s*)?(?:{NUMBER}\s*서\s*식(?:\s*\d+(?={CLOSE}))?|서\s*식\s*{NUMBER})"
FORM_LABEL = re.compile(rf"{LEAD}(?:{OPEN}(?P<a>{FORM}|(?:{KIND}\s*)?서\s*식){CLOSE}|(?P<b>{FORM})(?=\s*[:.]|\s|$))\s*[:.]?\s*(?P<title>.*)$", re.S)
LAW_LABEL = re.compile(rf"^\s*■.*{OPEN}(?P<a>{FORM}){CLOSE}(?P<title>)", re.S)         # ■ ○○법 시행규칙 [별지 제7호서식]
# 서식이 아닌 첨부물: [붙임 1], [별표 2], [양식 3], 별첨 Ⅱ
OTHER = rf"(?:(?:(?:{KIND}|별\s*도)\s*)?(?:양\s*식\s*{NUMBER}|{NUMBER}\s*양\s*식)|(?:{KIND}|부\s*록)\s*{NUMBER})"
OTHER_LABEL = re.compile(rf"{LEAD}(?:{OPEN}(?:{OTHER}|(?:(?:{KIND}|별\s*도)\s*)?양\s*식|{KIND}|부\s*록){CLOSE}|{OTHER}(?=\s*[:.]|\s|$))\s*[:.]?\s*(?P<title>.*)$", re.S)
# "[서식 5]를 참조"처럼 문장 안에서 서식을 언급한 경우
MENTION = re.compile(r"^(?:\(?각?\s*\d+\s*부(?:\W|$)|(?:을|를|의|에|에서|에는|은|는|이|가|과|와|로|으로|및|또는|,|\))(?:\s|$)|에\s*(?:따|의)|참조|참고|(?:작성|제출|첨부|기재|사용)(?:하|시|$))")
CHAPTER = re.compile(r"^\s*([Ⅰ-Ⅻ])\s*[.\s]")


def first_text(block):
    """이름표가 있을 만한 자리의 글: 글 블록 전체, 또는 표의 첫 칸"""
    if block["type"] == "text":
        return block["text"]
    return next((cell for cell in block["rows"][0] if cell), "") if block["type"] == "table" and block["rows"] else ""


def read_label(block):
    """블록이 첨부물의 이름표면 (종류, 이름, 제목)을 돌려준다. 종류는 '서식' 또는 '기타'"""
    if sum(any(FORM_LABEL.match(cell) for cell in row) for row in block.get("rows", [])) >= 2:
        return None                                               # 이름표가 여러 행에 있는 표는 서식 목록이다
    text = first_text(block).strip()
    first, _, rest = text.partition("\n")
    for kind, pattern in (("서식", FORM_LABEL), ("서식", LAW_LABEL), ("기타", OTHER_LABEL)):
        m = pattern.match(first)
        if not m:
            continue
        title = m["title"].strip(" :.-")
        if MENTION.match(title) or len(title) > 60 or re.search(r"(?:다|(?<!포)함|음|것|\d\s*부)\.?$", title):
            return None                                           # 본문에서 서식을 언급한 문장
        if re.search(r"(?:\.{3,}|·{3,}|…|\t|\s{2,})\s*\d+$", title):
            return "목차", "", title                              # 차례의 한 줄
        name = " ".join((m["a"] or m["b"]).split()) if kind == "서식" else ""
        if kind == "기타" and re.search(r"서\s*식$", title) and not re.search(r"관련|목록|각종|첨부|제출", title):
            kind, name = "서식", first[: m.start("title")].strip(" :.[]<>()")   # [붙임 2] 입찰참가신청서 서식
        return kind, name, title or (rest.split("\n")[0].strip() if len(rest) <= 60 else "")
    return None


def number_of(name):
    return "-".join(re.findall(r"[\dⅠ-Ⅻ]+", name))


def following(number):
    """목록에서 다음에 올 수 있는 번호: 7 → 8, 7-1 / 7-1 → 7-2, 8"""
    parts = number.split("-")
    if not all(p.isdigit() for p in parts):
        return set()
    nexts = {"-".join(parts[:k] + [str(int(parts[k]) + 1)]) for k in range(len(parts))}
    return nexts | {number + "-1"} | {f"{int(parts[0]) + 1}-1"}


def is_note(title):
    """제목이 아니라 제출 방법, 본문 문장, 번호 같은 것인지"""
    return (title.startswith("(") or not re.search(r"[^\W\d_]\s*[^\W\d_]", title)
            or bool(re.match(r"[①-⑳※□■○◦ㅇ❍*\-]", title)) or "[별지" in title or title.endswith("번호")
            or bool(re.search(r"(?:제출|포함|등록)(?:$|[\s,(])|(?:다|함|음)\.?$", title)))


SECURITY = re.compile(r"(?<![정홍])보안(?!컨설팅)|비밀|기밀|누출|유출|누설|정보보호|악성코드")   # "정보 안전", "홍보 안내"의 보안은 뺀다
SECURITY_TITLE = re.compile(r"반[·․ㆍ‧･]?출|반입|출입|(?:자료|정보|장비|매체).*(?:대장|반환|열람)|처리위탁")
RULE_TITLE = re.compile(r"기준(?!일)|규정|지침|준수|의무|유의|특약|(?:특수|일반|계약)조건|방침|절차|안내|목차|작성(?:요령|방법)")
FILL_TITLE = re.compile(r"(?:표|[신요]청서|보고서|확인서|증명서|증명원|서약서|확약서|각서|동의서|계획서|현황|실적|이력|요약)$")


def why_keep(title, text):
    """서식이라도 내용을 남겨야 하는 이유: '보안', '기준'. 빈칸 서식이면 None"""
    full, text = squash(title), squash(text)
    title = re.sub(r"[(<\[].*?[)>\]]", "", full)
    hits = len(SECURITY.findall(text))
    # 제목이 '확약서'뿐이라도 내용에 보안 이야기가 많으면 보안 서식이다. 한두 번이면 지키겠다는 약속이 함께 있어야 한다
    if SECURITY.search(full) or SECURITY_TITLE.search(title) or hits * 250 >= len(text) > 0 and (hits >= 3 or re.search(r"서약|확약|동의|준수", text)):
        return "보안"
    if RULE_TITLE.search(title) and not FILL_TITLE.search(title):
        return "기준"
    if len(set(re.findall(r"제(\d+)조\(", text))) >= 3 and "협정서" not in title:   # 조문으로 된 계약 조건
        return "기준"
    return None


def drop_forms(blocks, toc=(), page_count=0, drop=True):
    """첨부물 가운데 '서식'은 내용을 버리고 이름, 제목, 쪽만 남긴다. 보안 서식과 기준 서식, 이름표가 붙임, 양식, 별첨, 별표인 것은 그대로 둔다.
    toc는 목차에 속하는 블록 번호로, 여기 적힌 이름표는 서식의 시작이 아니다.
    반환: (블록, 내용을 남긴 서식 목록, 첨부물마다 버렸는지 남겼는지와 원래 내용)"""
    labels = [read_label(b) for b in blocks]
    # 1) 이름표만 잇달아 나오는 곳은 서식 목록이다. 그대로 두고, 제목을 찾는 데 쓴다.
    listed, titles, runs = set(), {}, []
    for i, l in enumerate(labels):
        if not l or LAW_LABEL.match(first_text(blocks[i])):
            continue
        last = runs[-1][-1] if runs else None
        plain = last is not None and "기타" not in (l[0], labels[last][0])   # 서식끼리는 두 줄까지 떨어져도 한 목록으로 본다
        near = last is not None and i - last <= (3 if plain else 1) and all(b["type"] == "text" for b in blocks[last : i + 1])
        if near and blocks[last]["pages"] != blocks[i]["pages"]:  # 목록이 다음 쪽으로 넘어가면 번호가 이어져야 한다
            near = l[2] and number_of(l[1]) in following(number_of(labels[last][1]))
        runs[-1].append(i) if near else runs.append([i])
    for run in runs:
        if len(run) >= 3 or len(run) == 2 and run[1] - run[0] == 1 and blocks[run[0]]["pages"] == blocks[run[1]]["pages"] and "기타" not in (labels[run[0]][0], labels[run[1]][0]):
            listed |= set(run)
    listed |= {i for i in toc if labels[i]}
    for i in sorted(listed):
        if labels[i][2] and labels[i][1]:
            titles.setdefault(number_of(labels[i][1]), re.sub(r"[\s.·…]+\d*$", "", labels[i][2]))
    # 2) 서식의 이름표부터 다음 첨부물이나 다음 장이 나오기 전까지가 한 서식이다.
    out, form, chapter, attached = [], None, 0, False             # attached: 지금 첨부물 안에 있는지
    parts, part = [], None                                        # 붙임, 양식, 별첨, 별표
    for i, b in enumerate(blocks):
        label = labels[i] if i not in listed else ("목차", "", "")
        roman = CHAPTER.match(first_text(b))
        number = ord(roman[1]) - ord("Ⅰ") + 1 if roman else 0
        if form and label and label[0] == "서식" and LAW_LABEL.match(first_text(b)) and i - form["start"] <= 2:
            label = None                                          # 서식 이름표 바로 밑의 법령 서식 표시는 같은 서식이다
        ends = label or number == chapter + 1 or (
            form and i - form["start"] > 2 and len(squash(text_of_block(b))) <= 30 and re.search(r"관련\s*서식\s*$", text_of_block(b)))
        if form and ends:
            form = None
        if label and label[0] != "목차" and b["pages"] and b["pages"][0] >= page_count * 0.3:
            attached = True
        elif number and number == chapter + 1:
            attached = False
        if part and (label or number == chapter + 1):
            part = None
        if label and label[0] == "기타" and attached:
            first = first_text(b).strip().split("\n")[0]
            name = first[: OTHER_LABEL.match(first).start("title")].strip(" :.-")
            part = {"done": "남김", "why": "붙임·양식·별첨·별표", "name": name, "title": label[2], "pages": b["pages"], "blocks": []}
            parts.append(part)
        if label and label[0] == "서식":
            form = {"type": "form", "pages": b["pages"], "name": label[1], "title": label[2], "start": i, "next": "", "dropped": 0, "blocks": []}
            out.append(form)
        if form:
            if not form["next"]:                                  # 이름표 다음의 첫 제목다운 줄
                cells = [cell for row in b.get("rows", [])[:4] for cell in row if cell] or [b.get("text", "")]
                lines = [line.strip() for line in "\n".join(cells).split("\n")[i == form["start"] :][:8]]
                form["next"] = next((line for line in lines if len(line) <= 40 and not is_note(line)), "")
            form["pages"] = sorted({form["pages"][0], (b["pages"] or form["pages"])[-1]})
            form["dropped"] += len(squash(text_of_block(b)))
            form["blocks"].append(dict(b, attached=True))
        else:
            out.append(dict(b, attached=attached))
            if part:
                part["blocks"].append(out[-1])
                part["pages"] = sorted({part["pages"][0], (b["pages"] or part["pages"])[-1]})
                if not part["title"] and len(part["blocks"]) > 1:
                    part["title"] = next((line.strip() for line in text_of_block(b).split("\n") if 1 < len(line.strip()) <= 40), "")
            chapter = number if number == chapter + 1 or chapter == 0 else chapter
    result, kept = [], []
    for f in out:
        if f["type"] != "form":
            result.append(f)
            continue
        if is_note(f["title"]):                                   # 제목이 없으면 목록에서, 거기에도 없으면 다음 줄에서 찾는다
            f["title"] = titles.pop(number_of(f["name"]), "") or f["next"] or f["title"]
        else:
            titles.pop(number_of(f["name"]), None)
        inside, span = f["blocks"], f["pages"][-1] - f["pages"][0] + 1
        # 서식치고 너무 길거나 문서 앞쪽에 있으면 본문일 수 있으므로 버리지 않고 알린다
        why = "본문일 수 있음" if span >= 15 or f["pages"][0] < page_count * 0.3 else why_keep(f["title"], "\n".join(map(text_of_block, inside)))
        parts.append({"done": "남김" if why or not drop else "버림", "why": why or "빈칸 서식", "name": f["name"], "title": f["title"],
                      "pages": f["pages"], "blocks": inside})
        if why or not drop:
            kept.append({"name": f["name"], "title": f["title"], "pages": f["pages"], "why": why or "설정"})
            result += inside
        else:
            pictures = [n for b in inside for n in ([b["picture"]] if b["type"] == "image" else
                        [ord(c) - PICTURE for row in b.get("rows", []) for cell in row for c in PICTURE_MARK.findall(cell)])]
            result.append({"type": "form", "pages": f["pages"], "name": f["name"], "title": f["title"], "dropped": f["dropped"], "pictures": pictures})
    return result, kept, sorted(parts, key=lambda p: p["pages"])
