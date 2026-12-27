"""parse() 가 만든 문서를 마크다운으로 바꾼다."""
from .inner_table import heading
from .schedule import schedule_text


def picture_text(text):
    return "[그림에 적힌 글]  \n" + text.replace("\n", "  \n") if text else "[그림]"


def to_markdown(doc, pages=None):
    """문서를 마크다운으로 바꾼다. pages=(첫 쪽, 끝 쪽)을 주면 그 부분만 만든다."""
    out, page = [], None
    for b in doc["blocks"]:
        if pages and (b["pages"][-1] < pages[0] or b["pages"][0] > pages[1]):
            continue
        if b["pages"][0] != page:
            page = b["pages"][0]
            out.append(f"<!-- {page}쪽 -->")
        if title := heading(b):
            out.append(title)
        if b["type"] == "text":
            out.append(b["text"].replace("\n", "  \n"))
        elif b["type"] == "form":
            out.append(f"> 서식 생략: [{b['name']}] {b['title']} ({'~'.join(map(str, b['pages']))}쪽)")
            out += [picture_text(text) for text in b.get("ocr", [])]
        elif b["type"] == "image":
            out.append(picture_text(b.get("ocr")))
        elif b.get("schedule"):
            out.append(schedule_text(b["schedule"]))
        else:
            rows = [row for row in b["rows"] if any(row)]          # 모양만 잡는 빈 행과 빈 열은 뺀다 (JSON에는 남아 있다)
            used = [i for i in range(max(map(len, rows), default=0)) if any(i < len(row) and row[i] for row in rows)]
            if not rows:
                continue
            lines = ["| " + " | ".join((row[i] if i < len(row) else "").replace("|", "\\|").replace("\n", "<br>") for i in used) + " |"
                     for row in rows]
            out.append("\n".join([lines[0], "|" + " --- |" * len(used)] + lines[1:]))
    return "\n\n".join(out) + "\n"
