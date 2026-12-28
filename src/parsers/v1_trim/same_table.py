"""V1 의 줄마다 HWP 원본의 어느 표에 있는 글인지 찾는다.

HWP 에는 쪽을 넘는 표도, 칸 안에 다른 표가 든 표도 한 표로 저장되어 있다. V1 은 PDF 에서 쪽마다 따로 읽으므로 이런 표가 조각난다.
조각의 글이 HWP 의 같은 표에 있으면 같은 표다. 글과 쪽은 V1 의 것을 그대로 쓰고, HWP 에서는 어느 표인지만 가져온다.
"""
import re
import unicodedata
import zlib
from bisect import bisect_left, bisect_right

import olefile

from ..v1.hwp_reference import records, text_of, visible

SIZE = 10                                                         # 이만큼 이어진 글자가 HWP 에 한 번만 나오면 자리를 믿는다
SLACK = 300                                                       # 앞뒤에서 찾은 자리보다 이만큼 벗어난 곳까지 본다. 칸을 읽는 순서가 HWP 와 조금 다르다
letters = lambda s: re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", s))


def read_paragraphs(path):
    """HWP 의 문단을 순서대로 [(글, 표)]. 표는 바깥부터 안쪽까지의 표 번호이고, 본문이면 빈 튜플이다."""
    with olefile.OleFileIO(str(path)) as f:
        packed = f.openstream("FileHeader").read()[36] & 1
        names = sorted((e for e in f.listdir() if e[0] == "BodyText"), key=lambda e: int(e[1][7:]))
        sections = [f.openstream(e).read() for e in names]
    out, count = [], 0
    for data in sections:
        items, opened = list(records(zlib.decompress(data, -15) if packed else data)), []       # opened: 열린 표의 (깊이, 번호)
        for k, (tag, level, body) in enumerate(items):
            while opened and level <= opened[-1][0]:
                opened.pop()
            if tag == 71 and body[:4] == b" lbt":                 # 표
                opened.append((level, count))
                count += 1
            elif tag == 67:                                       # 문단 글
                marks = next((b for t, _, b in items[k + 1 : k + 4] if t == 70), b"")
                out.append((text_of(visible(body, marks)), tuple(n for _, n in opened)))
    return out


def rising(points):
    """[(줄, 자리)] 가운데 자리가 줄 순서대로 커지는 가장 긴 것. 순서가 어긋난 것은 앞뒤를 가늠하는 데 쓰지 않는다."""
    tails, back = [], {}
    for p in points:
        j = bisect_left([t[1] for t in tails], p[1])
        back[p] = tails[j - 1] if j else None
        tails[j : j + 1] = [p]
    out, p = [], tails[-1] if tails else None
    while p:
        out.append(p)
        p = back[p]
    return out[::-1]


class Source:
    """HWP 의 글을 한 줄로 이어 두고, 글자 토막이 있는 자리와 표를 찾는다."""

    def __init__(self, paragraphs):
        self.starts, self.tables, parts, size = [], [], [], 0
        for text, table in paragraphs:
            if key := letters(text):
                self.starts.append(size)
                self.tables.append(table)
                parts.append(key)
                size += len(key)
        self.text, self.once = "".join(parts), {}
        for i in range(len(self.text) - SIZE + 1):
            piece = self.text[i : i + SIZE]
            self.once[piece] = -1 if piece in self.once else i    # 두 번 넘게 나오면 -1

    def table_at(self, at):
        return self.tables[bisect_right(self.starts, at) - 1]

    def sure(self, pieces):
        """한 번만 나오는 토막이 있는 자리들"""
        spots = [self.once.get(p[i : i + SIZE], -1) for p in pieces if len(p) >= SIZE for i in {0, (len(p) - SIZE) // 2, len(p) - SIZE}]
        return sorted(at for at in spots if at >= 0)

    def between(self, piece, low, high):
        """low 와 high 사이에서 토막이 나오는 자리들"""
        out, at = [], self.text.find(piece, max(0, low), max(0, high))
        while at >= 0:
            out.append(at)
            at = self.text.find(piece, at + 1, high)
        return out


def owner(tables):
    """한 줄의 토막들이 있는 표에서 줄의 표를 정한다. 안쪽 표의 글이 섞여 있으면 함께 든 바깥 표로 본다. 정할 수 없으면 None"""
    tables = set(tables)
    if not tables:
        return None
    short = min(tables, key=len)
    if all(t[: len(short)] == short for t in tables):
        return short if short or len(tables) == 1 else None       # 본문과 표가 섞인 줄은 모른다
    return None


def tables_of_lines(lines, source):
    """줄마다 HWP 의 표. [3, 4]면 3번 표의 칸 안에 든 4번 표, []면 본문, None 이면 찾지 못했거나 확실하지 않은 것"""
    pieces = [[k for part in re.split(r"\||<br>", line) if (k := letters(part))] for line in lines]
    found = [source.sure(p) for p in pieces]
    out = [owner(map(source.table_at, spots)) for spots in found]
    points = rising([(n, spots[len(spots) // 2]) for n, spots in enumerate(found) if spots])
    where = [n for n, _ in points]
    for n, keys in enumerate(pieces):
        if out[n] is not None or found[n] or not keys:            # 이미 찾았거나, 찾았는데 서로 어긋난 줄, 글자가 없는 줄
            continue
        i = bisect_left(where, n)
        low = points[i - 1][1] - SLACK if i else 0
        high = points[i][1] + SLACK if i < len(points) else len(source.text)
        long = [k for k in keys if len(k) >= 2]
        seen = [set(map(source.table_at, source.between(k, low, high))) for k in long]
        if seen and all(seen):                                    # 모든 칸이 함께 나오는 표가 하나뿐일 때만 믿는다
            shared = set.intersection(*seen)
            out[n] = shared.pop() if len(shared) == 1 else None
    return [None if t is None else list(t) for t in out]
