"""PDF 에 보이는 글자가 파싱 결과에 모두 들어 있는지 쪽마다 확인한다 (HWP 가 없는 4개 문서를 포함해 100개 전부).

사용: python -I -X utf8 src/review/pdf_coverage.py <프로젝트 루트> <결과 폴더(pages_clean.jsonl·tables.jsonl·정제_삭제상세.csv)> [결과 json]
- 한글·영문·숫자만 센다. 글꼴 전용 기호는 glyphs.py 로 바로잡은 글자를 쓴다.
- 모자란 글자: 같은 글자가 몇 번 나오는지까지 센다. 결과 쪽은 글자마다 한 번만 세도록 '표 밖의 본문 줄 + 표 파일'을 쓴다.
  본문의 마크다운 표는 합친 칸의 글을 되풀이해 적고 표 파일에도 같은 글이 있어, 함께 세면 빠진 글자가 가려진다.
- 없는 줄: PDF 의 한 줄이 본문이나 표 파일에 이어진 글로 있는지 본다. 여러 번 나오는 줄은 한 번만 있어도 있는 것으로 본다.
- 머리말·꼬리말로 지운 줄(정제_삭제상세.csv)은 빠진 것으로 세지 않는다.
- 그림에서 글자 인식(OCR)으로 덧붙인 글은 빼고 센다. 쪽 전체를 글자 인식으로 읽은 쪽은 나눌 수 없어 그대로 센다.
- 글자 수와 줄이 있는지만 본다. 칸의 자리와 읽는 순서는 compare_tables.py 와 compare_text.py 가 본다.
"""
import csv
import html
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_text import nfc  # noqa: E402
from glyphs import line_text, page_blocks  # noqa: E402

pymupdf.TOOLS.mupdf_display_errors(False)
key = lambda s: re.sub(r"[^가-힣A-Za-z0-9]", "", s)
NESTED, OCR_MARK = "[표 안의 표]", "[그림 속 글자(OCR)]"


def check_doc(job):
    """문서 하나: (이름, {쪽: [PDF 글자 수, 결과에 모자란 글자들, 통째로 없는 줄들]})"""
    path, texts, once, removed = job
    out = {}
    with pymupdf.open(stream=Path(path).read_bytes(), filetype="pdf") as doc:
        for no, page in enumerate(doc, 1):
            lines = [s for block in page_blocks(page) for ln in block if (s := key(line_text(ln)))]
            ours, cut = texts.get(no, ""), removed.get(no, [])
            lack = Counter("".join(lines)) - Counter(once.get(no, "")) - Counter("".join(cut))
            gone = [s for s in lines if len(s) >= 2 and s not in ours and s not in cut and not re.fullmatch(r"\d{1,3}", s)]
            out[no] = [sum(map(len, lines)), "".join(lack.elements()), gone]
    return nfc(Path(path).stem), out


def coverage(root, parsed, workers=6):
    """{문서: {쪽: [PDF 글자 수, 모자란 글자들, 없는 줄들]}}"""
    parsed = Path(parsed)
    texts, once = (defaultdict(lambda: defaultdict(str)) for _ in range(2))      # 찾는 데 쓰는 글, 글자를 세는 데 쓰는 글
    removed = defaultdict(lambda: defaultdict(list))
    with open(parsed / "pages_clean.jsonl", encoding="utf-8") as f:
        for r in map(json.loads, f):
            doc, text = nfc(r["doc"]), r["text"].replace(NESTED, "")
            texts[doc][r["page"]] += key(text.replace("<br>", ""))
            once[doc][r["page"]] += key("".join(ln for ln in text.split(OCR_MARK)[0].split("\n") if not ln.startswith("|")))
    with open(parsed / "tables.jsonl", encoding="utf-8") as f:
        for t in map(json.loads, f):
            s = key(html.unescape(re.sub(r"<[^>]+>", " ", t["html"].replace(NESTED, "").replace("<br>", ""))))
            texts[nfc(t["doc"])][t["page"]] += s
            once[nfc(t["doc"])][t["page"]] += s
    with open(parsed / "정제_삭제상세.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            removed[nfc(r["문서"])][int(r["쪽"])].append(key(r["삭제한 줄"]))
    jobs = [(p, *(dict(d[nfc(p.stem)]) for d in (texts, once, removed))) for p in sorted((Path(root) / "PDF").glob("*.pdf"))]
    with ProcessPoolExecutor(workers) as ex:
        return dict(ex.map(check_doc, jobs))


def summary(result):
    pages = [v for d in result.values() for v in d.values()]
    return {"쪽": len(pages), "PDF 글자": sum(v[0] for v in pages), "모자란 글자": sum(len(v[1]) for v in pages),
            "모자란 글자가 있는 쪽": sum(bool(v[1]) for v in pages), "통째로 없는 줄": sum(len(v[2]) for v in pages)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = coverage(sys.argv[1], sys.argv[2])
    for name, v in summary(res).items():
        print(f"{name}: {v:,}")
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
