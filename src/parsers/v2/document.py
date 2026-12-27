"""문서 하나를 읽어 공통 형식으로 만들고 점검한다. 형식은 README.md 에 있다."""
from collections import Counter
from pathlib import Path

from .forms import drop_forms
from .hwp import HwpReader
from .inner_table import pull_out
from .pdf import PdfReader
from .pictures import ocrmac, read_pictures
from .text import SYMBOLS
from .toc import find_toc


def parse(path, *, keep_forms=False, keep_toc=False, use_ocr=True):
    """HWP, HWPX, PDF를 같은 형식으로 읽는다. 반환: (문서, 점검 결과, 버린 것과 남긴 것)

    keep_forms: 서식의 내용을 모두 남긴다(False 여도 보안 서식과 기준 서식은 남긴다). keep_toc: 목차만 있는 쪽을 남긴다. use_ocr: 그림의 글자를 OCR로 읽는다."""
    path = Path(path)
    is_pdf = path.suffix.lower() == ".pdf"
    reader = (PdfReader if is_pdf else HwpReader)(path)
    everything, blocks = tidy(reader.blocks), reader.blocks
    toc, toc_pages = find_toc(blocks)
    parts = [{"done": "남김" if keep_toc else "버림", "why": "목차만 있는 쪽", "name": "목차", "title": "", "pages": toc_pages[:1] + toc_pages[1:][-1:],
              "blocks": [blocks[i] for i in sorted(toc)]}] if toc else []
    if keep_toc:
        toc_pages = []
    else:
        blocks, toc = [b for i, b in enumerate(blocks) if i not in toc], ()
    blocks, kept, attachments = drop_forms(blocks, toc, reader.page_count, not keep_forms)
    names = {}                                                    # 표 안의 표마다 붙인 번호
    blocks, count, unread = read_pictures(pull_out(tidy(blocks), names), reader, use_ocr)
    doc = {"source": path.name, "format": path.suffix[1:].lower(), "page_count": reader.page_count, "toc_pages": toc_pages,
           "kept_forms": kept, "blocks": blocks}
    for part in parts + attachments:
        part["blocks"] = read_pictures(pull_out(tidy(part["blocks"]), names), reader, use_ocr)[0]
    for b in blocks:                                              # 본문의 그림: 표라서 읽은 것과, 표가 아니라 읽지 않은 것
        if b["type"] == "image" and not any(b["pages"][0] in range(p["pages"][0], p["pages"][-1] + 1) for p in attachments):
            done, why = ("남김", "표인 그림") if b.get("ocr") else ("버림", "표가 아닌 그림")
            parts.append({"done": done, "why": why, "name": "본문 그림", "title": "", "pages": b["pages"], "blocks": [b]})
    more = {"남긴 서식": len(kept), "읽은 그림": count, "버린 목차": ", ".join(map(str, toc_pages)) + ("쪽" if toc_pages else "")}
    return doc, check(reader, everything, blocks, kept, unread) | more, parts + attachments


def tidy(blocks):
    """같은 쪽에서 이어지는 글은 한 블록으로 묶는다. 쪽을 모르는 그림과 빈 표에는 앞 블록의 쪽을 적는다."""
    out, page = [], 1
    for b in blocks:
        b = dict(b, pages=b["pages"] or [page])
        page = b["pages"][-1]
        if out and b["type"] == out[-1]["type"] == "text" and b["pages"] == out[-1]["pages"]:
            out[-1]["text"] += "\n" + b["text"]
        else:
            out.append(b)
    return out


def letters(blocks):
    """블록에 들어 있는 글자(한글, 영문, 숫자)의 개수"""
    text = "".join(b.get("text", "") + "".join(cell for row in b.get("rows", []) for cell in row) for b in blocks)
    return Counter(c for c in text if c.isalnum())


def check(reader, everything, blocks, kept=(), unread=()):
    """파일에서 처음 읽은 글(reader.raw)과, 목차·서식을 버리기 전의 결과를 비교하고, 사람이 봐야 할 점을 적는다."""
    original = Counter(c for c in reader.raw.translate(SYMBOLS) if c.isalnum())
    lost = sum((original - letters(everything) - letters(reader.margins)).values())
    total, tables = sum(original.values()), [b for b in blocks if b["type"] == "table"]
    show = lambda pages: ", ".join(map(str, pages[:10])) + (" …" if len(pages) > 10 else "") + "쪽"
    forms = [b for b in blocks if b["type"] == "form"]
    notes = []
    if getattr(reader, "repaired", False):
        notes.append("파일이 손상되어 복구해서 읽음")
    if repairs := getattr(reader, "repairs", []):
        notes += repairs
    if total < 50 * reader.page_count:
        notes.append("글자가 거의 없음(스캔본 의심, OCR 필요)")
    if lost:
        notes.append(f"빠진 글자 {lost}자")
    if doubtful := [f for f in kept if f["why"] == "본문일 수 있음"]:
        notes.append("본문일 수 있어 버리지 않은 서식: " + ", ".join(f"{f['name']}({f['pages'][0]}~{f['pages'][-1]}쪽)" for f in doubtful))
    if unread:
        notes.append(f"읽지 못한 그림: {show(unread)}" + ("" if ocrmac else "(맥에서만 읽을 수 있음)"))
    if empty := getattr(reader, "empty_pages", []):
        notes.append(f"그림만 있는 쪽: {show(empty)}")
    if unsure := getattr(reader, "unsure_pages", []):
        notes.append(f"표가 어긋났을 수 있는 쪽: {show(unsure)}")
    if blank := sorted({b["pages"][0] for b in tables if b.get("schedule") == []}):
        notes.append(f"막대를 읽지 못한 일정표: {show(blank)}")
    if unmarked := getattr(reader, "unmarked", 0):
        notes.append(f"자동 번호를 못 찾은 문단 {unmarked}개")
    return {"쪽": reader.page_count, "글자": total, "빠진 글자": lost, "표": len(tables),
            "쪽을 넘는 표": sum(len(b["pages"]) > 1 for b in tables), "일정표": sum(bool(b.get("schedule")) for b in tables),
            "그림": sum(b["type"] == "image" for b in blocks),
            "버린 서식": len(forms),
            "확인할 점": " / ".join(notes)}
