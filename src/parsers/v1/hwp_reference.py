"""HWP 5.0 원본에서 문단 글과 표(셀 행·열·병합·글)를 꺼내 data/parsed/hwp_reference.jsonl 로 저장한다.

PDF 파싱의 정답 대조와 띄어쓰기 복원(restore_spacing.py)에 쓴다. HWP 파일 구조는 olefile 로 읽어 리눅스에서도 돈다.
사용: python -I -X utf8 src/parsers/v1/hwp_reference.py <데이터 폴더>
"""
import json
import struct
import sys
import unicodedata
import zlib
from pathlib import Path

import olefile

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402

# 8글자를 차지하는 제어 문자 (본문 글자가 아니다)
LONG = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23}
DELETED = 17      # 글자 범위 표시 가운데 '변경 추적으로 지운 글'. 파일에는 남아 있지만 화면과 PDF 에는 보이지 않는다


def records(data):
    i = 0
    while i + 4 <= len(data):
        h = struct.unpack_from("<I", data, i)[0]
        i += 4
        tag, level, size = h & 0x3FF, (h >> 10) & 0x3FF, h >> 20
        if size == 0xFFF:
            size = struct.unpack_from("<I", data, i)[0]
            i += 4
        yield tag, level, data[i:i + size]
        i += size


def text_of(raw):
    codes = struct.unpack(f"<{len(raw) // 2}H", raw[:len(raw) // 2 * 2])
    out, k = [], 0
    while k < len(codes):
        c = codes[k]
        if c in LONG:
            if c == 9:  # 탭
                out.append(" ")
            k += 8
            continue
        if c >= 32:
            out.append(chr(c))
        elif c in (30, 31):  # 묶음 빈칸·고정폭 빈칸
            out.append(" ")
        elif c == 10:
            out.append("\n")
        elif c == 24:
            out.append("-")
        k += 1
    return "".join(out).encode("utf-16", "surrogatepass").decode("utf-16", "ignore")


def visible(raw, marks):
    """변경 추적으로 지운 글을 뺀 문단. 두면 지운 '10'과 새로 쓴 '5'가 붙어 배점이 '105점'이 된다 (065번 42쪽)"""
    ranges = [struct.unpack_from("<III", marks, i) for i in range(0, len(marks) - 11, 12)]
    for start, end, kind in sorted(ranges, reverse=True):
        if kind >> 24 == DELETED:
            raw = raw[:start * 2] + raw[end * 2:]
    return raw


def parse(path):
    with olefile.OleFileIO(path) as f:
        compressed = f.openstream("FileHeader").read()[36] & 1
        names = sorted((e for e in f.listdir() if e[0] == "BodyText"), key=lambda e: int(e[1][7:]))
        sections = [f.openstream(e).read() for e in names]
    paras, tables = [], []
    for data in sections:
        if compressed:
            data = zlib.decompress(data, -15)
        stack = []  # 열린 표
        items = list(records(data))
        for k, (tag, level, body) in enumerate(items):
            while stack and level <= stack[-1]["level"]:
                stack.pop()
            if tag == 71 and body[:4] == b" lbt":  # 표 컨트롤
                t = {"level": level, "cells": [], "cur": None, "parent": None, "id": len(tables)}
                if stack and stack[-1]["cur"] is not None:
                    t["parent"] = [stack[-1]["id"], len(stack[-1]["cells"]) - 1]
                tables.append(t)
                stack.append(t)
            elif tag == 72 and stack and level == stack[-1]["level"] + 1 and len(body) >= 16:  # 칸
                col, row, cs, rs = struct.unpack_from("<HHHH", body, 8)
                if cs >= 1 and rs >= 1 and col < 200 and row < 2000:
                    cell = [row, col, rs, cs, []]
                    stack[-1]["cells"].append(cell)
                    stack[-1]["cur"] = cell
                else:
                    stack[-1]["cur"] = None
            elif tag == 67:  # 문단 글
                marks = next((b for t, _, b in items[k + 1:k + 4] if t == 70), b"")     # 같은 문단의 글자 범위 표시
                s = text_of(visible(body, marks)).strip()
                if s:
                    paras.append(s)
                    if stack and stack[-1]["cur"] is not None:
                        stack[-1]["cur"][4].append(s)
    return paras, [{"id": t["id"], "parent": t["parent"],
                    "cells": [[r, c, rs, cs, "\n".join(x)] for r, c, rs, cs, x in t["cells"]]} for t in tables]


def main(root: Path) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    out = root / P.HWP_REFERENCE
    n, failed = 0, []
    with out.open("w", encoding="utf-8") as w:
        # 파일 순서가 운영체제에 따라 달라지지 않게 소문자 이름으로 정렬한다
        for p in sorted((root / P.ORIGINALS).glob("*.hwp"), key=lambda p: p.name.lower()):
            if p.name.startswith("tmp"):
                continue
            try:
                paras, tables = parse(str(p))
            except Exception as ex:  # 실패한 파일은 알리고 계속. 끝에서 종료 코드 1 로 알린다
                failed.append((p.name, str(ex)))
                continue
            w.write(json.dumps({"doc": unicodedata.normalize("NFC", p.stem), "paras": paras, "tables": tables},
                               ensure_ascii=False) + "\n")
            n += 1
    for name, why in failed:
        print("실패:", name, why)
    print(f"HWP {n}개 -> {out}")
    if failed:      # 읽지 못한 문서가 '원본 없는 문서'로 처리된 채 다음 단계로 넘어가지 않게 한다
        sys.exit(1)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
