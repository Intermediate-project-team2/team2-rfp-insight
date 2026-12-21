"""검수용: 정제된 쪽 텍스트를 문서별 마크다운 파일로 내보낸다 (사람이 열어 원본과 대조하기 위함).

사용법: python export_review_md.py <프로젝트 폴더>
  입력: parsed/pages_clean.jsonl -> 출력: parsed/review/NN_<문서명>.md + 같은 이름의 .pdf  (쪽마다 '## 쪽 N' 제목)
"""
import csv
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

import pymupdf


def md_tables(text: str) -> str:
    """연속된 '|' 줄 묶음의 첫 줄 뒤에 헤더 구분선을 넣고 앞뒤를 빈 줄로 띄운다 (없으면 마크다운 미리보기에서 표로 안 그려진다)."""
    out, block = [], []

    def flush():
        if not block:
            return
        n = block[0].count("|") - 1
        out.append("")
        out.append(block[0])
        out.append("|" + " --- |" * max(n, 1))
        out.extend(block[1:])
        out.append("")
        block.clear()

    for ln in text.splitlines():
        if ln.startswith("|"):
            block.append(ln)
        else:
            flush()
            out.append(ln)
    flush()
    return "\n".join(out)


def html_block(hs):
    if not hs:
        return ""
    return "\n<details><summary>표 원본 구조 (병합 셀 복원, %d개)</summary>\n\n" % len(hs) + "\n\n".join(hs) + "\n\n</details>\n"


def load_tables(project):
    import json
    from collections import defaultdict
    t = defaultdict(list)
    f = project / "parsed" / "tables.jsonl"
    if f.exists():
        for l in f.open(encoding="utf-8"):
            r = json.loads(l)
            t[(r["doc"], r["page"])].append(r["html"])
    return t


def main(project: Path) -> None:
    docs: dict[str, list[dict]] = {}
    for line in open(project / "parsed" / "pages_clean.jsonl", encoding="utf-8"):
        r = json.loads(line)
        docs.setdefault(r["doc"], []).append(r)
    out = project / "parsed" / "review"
    out.mkdir(exist_ok=True)
    tables = load_tables(project)
    # 그림·간트 후보 쪽은 쪽 이미지를 만들어 마크다운에 끼워 넣는다 (글로 안 나오는 내용을 눈으로 볼 수 있게)
    fig = {}
    lst = project / "parsed" / "그림도형쪽_목록.csv"
    if lst.exists():
        for r in list(csv.reader(open(lst, encoding="utf-8-sig")))[1:]:
            fig.setdefault(r[0], set()).add(int(r[1]))
    (out / "images").mkdir(exist_ok=True)
    pdfs = {unicodedata.normalize("NFC", f.stem): f for f in (project / "PDF").glob("*.pdf")}
    for n, (doc, pages) in enumerate(sorted(docs.items()), 1):
        safe = re.sub(r'[\\/:*?"<>|]', "_", doc)[:80]
        pdoc = pymupdf.open(stream=pdfs[doc].read_bytes(), filetype="pdf") if doc in fig else None
        body = [f"# {doc}\n"]
        for p in pages:
            img = ""
            if pdoc is not None and p["page"] in fig[doc]:
                name = f"{n:02d}_p{p['page']:03d}.png"
                pdoc[p["page"] - 1].get_pixmap(dpi=70).save(str(out / "images" / name))
                img = f"![쪽 {p['page']} 원본 (그림·도표·일정표 포함)](images/{name})\n\n"
            body.append(f"## 쪽 {p['page']}\n\n{img}{md_tables(p['text']) if p['text'] else '(글자 없음: 이미지 쪽일 수 있음)'}\n{html_block(tables.get((doc, p['page']), []))}")
        (out / f"{n:02d}_{safe}.md").write_text("\n".join(body), encoding="utf-8")
        shutil.copy2(pdfs[doc], out / f"{n:02d}_{safe}.pdf")   # 같은 이름의 원본 PDF 쌍
    print(len(docs), "개 문서 ->", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
