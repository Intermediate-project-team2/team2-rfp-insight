"""HWP 원본의 문단이 PDF 파싱 결과에 이어진 글로 들어 있는지, 띄어쓰기가 같은지 대조한다.

사용: python -I -X utf8 src/review/compare_text.py <프로젝트 루트> <쪽별 글 jsonl> [결과 json]
      python -I -X utf8 src/review/compare_text.py <프로젝트 루트> --default [결과 json]   (PyMuPDF get_text 기본값)
- 기준: parsed/hwp_reference.jsonl (HWP 파일에서 바로 읽은 문단, 96개 문서)
- 한글·영문·숫자만 견준다. 동그라미·네모 숫자는 숫자로 본다. 기호 바로 옆의 띄어쓰기는 판단하지 않는다.
- 8글자보다 짧은 문단은 다른 자리의 같은 글과 구별되지 않아 뺀다.

문단마다 나오는 판정
  ok         이어진 글로 있음
  split_page 쪽이 넘어가는 자리에서만 나뉨 (PDF 는 쪽마다 따로 읽으므로 오류가 아니다)
  split_same 같은 쪽 안에서 끊김 (읽는 순서가 다르거나 사이에 다른 글이 끼어듦)
  bad        일부가 없음
"""
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
from glyphs import plain  # noqa: E402

KEEP = re.compile(r"[가-힣A-Za-z0-9]")
CIRCLED = {first + i: str(i + 1) for first in (0x2460, 0x2474) for i in range(20)}      # ①·⑴ 과 [1] 을 같은 글자로 본다
MIN_LEN = 8
nfc = lambda s: unicodedata.normalize("NFC", s)


def letters(text):
    """글자들과, 글자마다 바로 앞이 띄어져 있는지 (True·False, 앞에 기호가 있으면 None)"""
    chars, spaced, gap = [], [], True
    for ch in text.translate(CIRCLED):
        if KEEP.match(ch):
            chars.append(ch)
            spaced.append(gap)
            gap = False
        elif ch.isspace() or ch == "|":
            gap = True
        elif gap is False:
            gap = None
    return chars, spaced


def longest(whole, part):
    """part 의 앞부분 가운데 whole 에 있는 가장 긴 길이"""
    lo, hi = 0, len(part)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if part[:mid] in whole else (lo, mid - 1)
    return lo


def match_doc(job):
    """문서 하나: (이름, 판정별 수, 끊기거나 빠진 문단들)"""
    doc, paras, pages = job
    chars, spaced, page_of = [], [], []
    for page, text in pages:
        c, s = letters(nfc(text).replace("[표 안의 표]", "").replace("<br>", "\n").replace("■", ""))
        chars += c
        spaced += s
        page_of += [page] * len(c)
    whole = "".join(chars)
    turned = whole[::-1]
    count, odd = Counter(), []
    for para in paras:
        c, s = letters(plain(nfc(para)))
        p = "".join(c)
        if len(p) < MIN_LEN:
            continue
        count["para"] += 1
        at = whole.find(p)
        if at >= 0:
            count["ok"] += 1
            for k in range(1, len(p)):
                a, b = s[k], spaced[at + k]
                if a is None or b is None:
                    continue
                count["space"] += 1
                count["space_ok" if a == b else "space_glued" if a else "space_extra"] += 1
            continue
        head, tail = longest(whole, p), longest(turned, p[::-1])
        if head + tail >= len(p) and head >= 4 and tail >= 4:
            first, last = page_of[whole.find(p[:head])], page_of[whole.find(p[-tail:])]
            kind = "split_page" if last == first + 1 else "split_same"
        else:
            first, kind = (page_of[whole.find(p[:head])] if head >= 6 else None), "bad"
        count[kind] += 1
        if kind != "split_page":
            odd.append({"kind": kind, "page": first, "para": para[:200], "found": p[:head][-12:], "then": p[head:head + 20]})
    return doc, dict(count), odd


def load_pages(path):
    """jsonl -> {문서: [(쪽, 글)]}"""
    pages = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in map(json.loads, f):
            pages[nfc(r["doc"])].append((r["page"], r["text"]))
    return pages


def load_hwp(root):
    with open(Path(root) / "parsed/hwp_reference.jsonl", encoding="utf-8") as f:
        return {nfc(r["doc"]): r for r in map(json.loads, f)}


def default_doc(path):
    """PyMuPDF get_text 를 기본값 그대로 쓴 글 (보정 없음)"""
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open(stream=Path(path).read_bytes(), filetype="pdf") as doc:
        return nfc(Path(path).stem), [(no, page.get_text()) for no, page in enumerate(doc, 1)]


def default_pages(root, docs, workers=6):
    paths = [p for p in sorted((Path(root) / "PDF").glob("*.pdf")) if nfc(p.stem) in docs]
    with ProcessPoolExecutor(workers) as ex:
        return dict(ex.map(default_doc, paths))


def compare(hwp, pages, workers=4):
    """문서별 결과 {문서: {count, odd}}"""
    jobs = [(d, hwp[d]["paras"], pages[d]) for d in sorted(hwp)]
    with ProcessPoolExecutor(workers) as ex:
        return {d: {"count": c, "odd": o} for d, c, o in ex.map(match_doc, jobs)}


def summary(result):
    t = Counter()
    for r in result.values():
        t.update(r["count"])
    return {"문단": t["para"], "이어진 글로 있음": t["ok"] + t["split_page"], "같은 쪽에서 끊김": t["split_same"], "일부 없음": t["bad"],
            "띄어쓰기 판단": t["space"], "띄어쓰기 같음": t["space_ok"], "붙음": t["space_glued"], "더 띄움": t["space_extra"]}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ref = load_hwp(sys.argv[1])
    res = compare(ref, default_pages(sys.argv[1], set(ref)) if sys.argv[2] == "--default" else load_pages(sys.argv[2]))
    for k, v in summary(res).items():
        print(f"{k}: {v:,}")
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
