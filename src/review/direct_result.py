"""팀원이 만든 HWP 직접 파싱 결과(01 노트북, hwp_direct.jsonl)를 대조 형식으로 읽는다.

- 표는 마크다운이다. 합친 칸은 같은 글을 되풀이해 채우고, 칸 안의 표는 'a | b / c | d'처럼 한 칸에 편다.
- 쪽 번호가 없으므로 글은 문서 전체를 1쪽으로 둔다.
- 한컴 전용 기호는 코드 그대로 들어 있다. 다른 결과와 같은 기준으로 견주도록 glyphs.plain 으로 보통 글자로 바꾼다.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_text import nfc  # noqa: E402
from glyphs import plain  # noqa: E402


def rows_of(markdown):
    """마크다운 표 -> 행마다 칸 글 목록"""
    lines = markdown.split("\n")
    return [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", ln.strip())[1:-1]]
            for i, ln in enumerate(lines) if not (i == 1 and re.fullmatch(r"\|(?:\s*:?-+:?\s*\|)+", ln.strip()))]


def cells_of(markdown):
    """마크다운 표 -> [(행, 열, 1, 열 합침, 글)]. 한 행에서 같은 글이 이어지면 합친 칸을 되풀이한 것으로 보고 하나로 센다"""
    out = []
    for r, row in enumerate(rows_of(markdown)):
        c = 0
        while c < len(row):
            n = next((k for k in range(c + 1, len(row)) if not row[c] or row[k] != row[c]), len(row)) - c
            out.append((r, c, 1, n, row[c]))
            c += n
    return out


def load(path):
    """(쪽별 글 {문서: [(1, 글)]}, 표 {문서: [(1, 표 번호, 칸 목록)]})"""
    pages, tables = {}, defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for d in map(json.loads, f):
            doc, texts = nfc(d.get("doc") or d["file_name"].rsplit(".", 1)[0]), []  # 01 노트북은 file_name 으로 저장
            for b in d["blocks"]:
                content = plain(nfc(b["content"]))
                if b["type"] == "table":
                    texts += [" | ".join(row) for row in rows_of(content)]
                    tables[doc].append((1, f"b{len(tables[doc]) + 1:04d}", cells_of(content)))
                else:
                    texts.append(content)
            pages[doc] = [(1, "\n".join(texts))]
    return pages, tables
