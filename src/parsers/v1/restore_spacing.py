"""HWP 원본 문단을 정답으로 삼아 띄어쓰기와 줄바꿈, 한컴 전용 기호를 되돌린다.

기호: 한컴 전용 기호(네모 안 숫자, 동그라미 안 '인', 겹낫표 등)는 글을 뽑을 때 글자 모양으로 이미 정해져 있다(glyph_shape.py). 모양표에
없어 U+F000 으로 남은 것이 있으면, 앞뒤 글자가 같은 자리를 원본에서 찾아 적는다(fill_symbols). 지금의 100개 문서에는 남은 것이 없다.
깨진 글: PDF 에 엉뚱한 글자로 박힌 토막은 앞뒤 글이 같은 원본의 글로 바꾼다(fill_broken, 087번 92쪽 한 곳).
잘린 글: 표 밖으로 넘쳐 PDF 에서 잘린 줄 끝은 앞뒤 글이 같은 원본에서 채운다(fill_clipped, 022번 29쪽과 056번 47쪽의 세 줄).
띄어쓰기: 그 밖의 글자는 하나도 바꾸지 않는다.

PDF 에는 문단 정보가 없어, 폭이 모자라 넘어간 줄과 진짜 줄바꿈을 구별할 수 없고 줄 끝의 빈칸도 사라진다.
원본 HWP 문단(hwp_reference.py)을 파싱한 글에서 찾아 그 문단의 띄어쓰기를 그대로 옮긴다.
  1) 순서 맞추기(in_order): 우리 글과 원본의 글자(한글·영문·숫자)를 앞에서부터 차례로 짝짓는다. 짝지은 자리의 빈칸을 원본대로 맞추고, 문단
     가운데의 줄바꿈(<br>)은 잇는다. 원본에서 문단이 바뀌는데 우리 글에 붙어 있으면 between() 으로 정한다. 같은 말이 여러 곳에
     다르게 적혀 있어도(목차 '…', 제목 '…') 그 자리의 것을 따른다.
  2) 순서가 다르거나 되풀이된 글(합친 칸)은 문단 전체가 이어진 글로 있는 곳을 찾아 맞춘다(whole). 같은 글의 문단이 여럿이면 지금 놓인
     빈칸(PDF)과 가장 가까운 것, 그다음은 자리가 가장 가까운 것을 쓴다.
  3) 이웃한 두 문단이 한 줄로 붙어 있으면: 별개의 항목이면 줄을 나누고, 문장 가운데서 나뉜 문단이면 띄어 잇고, 낱말 가운데서 나뉜
     것이면 붙여 잇는다(between). 원본의 다른 곳에 같은 말이 어떻게 적혀 있는지를 먼저 본다.
  4) 그래도 못 찾은 곳: 앞뒤 글이 가장 길게 같은 원본 자리를 따른다(longest). 앞뒤가 짧으면 3~5글자가 원본에 있고 원본의 띄어쓰기가
     한 가지뿐일 때만 따른다(by_context).
목차의 점선(… 12)은 빈칸으로 보고 맞추되 글에는 그대로 둔다.
원본에 두 가지 띄어쓰기가 다 있어 정할 수 없으면 PDF 를 그대로 둔다. OCR 글은 손대지 않는다.
HWP 가 없는 문서(013, 026, 040, 042)는 PDF 의 띄어쓰기를 그대로 두고, 다음 줄로 넘어가며 붙은 두 낱말만 다른 문서들의 띄어쓰기를 보고
띄운다(part_wraps). 두 낱말이 나란히 적힌 적도 한 낱말로 적힌 적도 없으면 앞뒤 두세 글자 사이의 빈칸을 본다(side_gaps).

사용: python -I -X utf8 src/parsers/v1/restore_spacing.py <데이터 폴더> [PDF 폴더]
입력·갱신: data/parsed/pages_clean.jsonl, data/parsed/tables.jsonl / 기록: data/parsed/spacing_restored.csv
"""
import csv
import html as H
import json
import re
import sys
import unicodedata
from bisect import bisect_left
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402
from glyphs import OLD_HANGUL, UNKNOWN, join_old, plain  # noqa: E402

CONTEXT = 5        # 3)에서 경계 앞뒤로 비교하는 글자 수
MIN_SIDE = 3
WHOLE = 6          # 이보다 짧은 문단은 줄·칸 전체와 같을 때만 쓴다 (다른 낱말의 일부일 수 있다)
CLOSER = ")]}」』>〉》】.,…:;!?”’\"'"
NEW_ITEM = re.compile(r"[^0-9A-Za-z가-힣]|\d{1,2}[.)]|[가-하][.)]")
SENT_END = re.compile(r"(?:[.!?:]|[다함음임됨]\)?)$")
TAIL = 12          # 2)에서 앞 문단의 끝과 뒤 문단의 머리를 찾을 때 견주는 글자 수
# 앞말에 붙여 쓰는 말(조사, '하다·되다'의 꼴). 혼자 쓰이기도 하는 '이·한·일·만' 따위는 넣지 않는다
TIED = re.compile(r"(?:의|을|를|은|는|에|에서|에게|에는|에도|에만|에의|에서의|에서는|로|으로|로서|로써|으로서|으로써|로의|으로의|로는|으로는|로부터|으로부터|와|과|와의|과의"
                  r"|까지|까지의|부터|부터의|보다|라고|이라고|이며|이고|이나|이란|입니다"
                  r"|하여|하여야|하고|하며|하는|하기|하게|하도록|하지|함|함을|함은|합니다|한다|해야|하거나|하면|하되|하였으며|하였음|하여도|하여서는"
                  r"|되어|되어야|되며|되고|되는|되도록|되지|되거나|되면|된|될|됨|됨을|됩니다|된다|시켜|시킬|시키는)[,.)」』”’]*")
# 뒤에 말이 이어지는 꼴로 끝난 낱말
GOES_ON = re.compile(r"[,·ㆍ‧․/(\[「『“‘+&~∼:-]$|(?:하는|하고|하며|하여|하여야|하거나|하도록|하기|하지|하면|하되|되는|되고|되며|되어|되어야|되거나|되도록|되지|된|될|않는|않은|않을|않고"
                     r"|는데|어야|아야|여야|[하되있없쉽크넓르]게|던|려고|면서|거나|도록|으며|이며|므로|[^권기제상하무유시국방]한|[^역분관]할)$")
MORE = set("및 또는 혹은 등 각 본 해당 그 이 모든 같은 있는 없는 아닌 위한 위하여 위해 대한 대하여 대해 따른 따라 관한 관하여 의한 의하여 의해 의거 통한 통하여 통해 인한 인하여 같이 "
           "기타 동일한 때 때에는 때에 후 전 시 중 수 것 바 때문에 경우에 경우에는 약 총 매 최대 최소 즉시 반드시 다만 단".split())
JOSA = re.compile(r"(?:으로|에서|에게|까지|부터|에는|에도|에만)$|(?<=..)[을를이가은는의에로와과도만]$")
OCR_MARK = "[그림 속 글자(OCR)]"
LEADER = r"\s*(?:[·․⋯.‥…]{5,}|…)\s*(?=\d{1,3}\s*(?:\n|$|\||<))"       # 목차의 점선과 쪽 번호 사이
TEXT_TOKEN = re.compile(LEADER + r"|<br>|\s+|\||[^\s|<]|<", re.S)
HTML_TOKEN = re.compile(LEADER + r"|<[^>]+>|\s+|&[#\w]+;|.", re.S)
GRAMS = (24, 12, 8, 5)     # 1)에서 짝의 기준으로 삼는 조각 길이. 긴 것부터 쓴다
RUN = 8            # 1)에서 이만큼은 이어져 같아야 짝으로 인정한다
REACH = 6          # 4)에서 앞뒤로 적어도 이만큼은 같아야 한다 (한글·영문·숫자만 센다)
WIDE = 40          # 4)에서 앞뒤로 견주는 최대 글자 수
FORCED = 2         # 문단 안의 강제 줄바꿈. 빈칸과 같이 있으면 3
PARA = 4           # 문단이 바뀌는 자리
# 제목 앞의 '[서식 10]', '<붙임 1>', '첨부 11', '2.'
LABEL = re.compile(r"[\[<【(〔].{2,14}[\]>】)〕]|(?:별지|별표|별첨|서식|양식|붙임|덧붙임|첨부|참고)\s?(?:제\s?)?[\d\-. ]{0,6}(?:호\s?(?:서식)?)?[.:]?|[\dⅠ-Ⅻ]{1,2}[.)]?|[IVX]{1,4}[.)]?")
TOC = re.compile(r"\s\d{1,3}$")          # 쪽 번호로 끝나는 목차 문단


class Stream:
    """글자(content)와 글자 사이(gap)로 나눈 글. gap 은 빈칸·줄바꿈·<br>·칸 경계를 담은 원래 문자열."""

    def __init__(self):
        self.chars, self.raw, self.gaps = [], [], []
        self.pending = ""

    def add(self, text, is_html):
        for m in (HTML_TOKEN if is_html else TEXT_TOKEN).finditer(text):
            t = m.group(0)
            gap = t.isspace() or (t.startswith("<") and len(t) > 1 if is_html else t in ("|", "<br>")) or len(t) > 1 and t.strip()[0] in "·․⋯.‥…"
            if gap:
                self.pending += t
            else:
                self.gaps.append(self.pending)
                self.pending = ""
                self.raw.append(t)
                c = H.unescape(t) if is_html and t.startswith("&") else t
                self.chars.append(c if len(c) == 1 else "�")

    def cut(self):
        """쪽·표의 끝. 문단이 넘나들지 못하게 막는 글자를 넣는다."""
        self.gaps.append(self.pending)
        self.pending = ""
        self.raw.append("\x00")
        self.chars.append("\x00")

    def pieces(self):
        """cut() 단위로 다시 합친 글 목록"""
        out, cur = [], []
        for g, r in zip(self.gaps, self.raw):
            cur.append(g)
            if r == "\x00":
                out.append("".join(cur))
                cur = []
            else:
                cur.append(r)
        return out


KEY = re.compile(r"[가-힣A-Za-z0-9]")
LEAD = re.compile(r"[·․⋯.‥…]")


def is_special(ch):
    """PDF 에서 U+F000 으로 뭉개지는 글자: 한컴 전용 기호와 (join_old 로 묶은) 옛한글. 기호 글꼴(Wingdings)의 코드는 뭉개지지 않는다"""
    return ord(ch) >= 0xF0000 or 0xE900 <= ord(ch) < 0xE900 + len(OLD_HANGUL)


def fill_broken(texts, paras, is_html):
    """원본 문서 어디에도 없는 한글·한자가 셋 넘게 이어진 토막은 글자 코드가 깨진 것이다(087번 92쪽 '…',
    쪽 그림도 깨져 있다). 앞뒤 일곱 글자가 원본의 한 문단에서 100자 안에 차례로 나오고 그 사이 글이 한 가지뿐이면 그 글을 넣는다.
    돌려주는 것: (글 목록, 고친 곳 수)"""
    src = plain("\n".join(paras))
    known, count, out = set(src), 0, []
    pos = [i for i, ch in enumerate(src) if KEY.match(ch)]
    keys = "".join(src[i] for i in pos)
    for t in texts:
        for m in reversed(list(re.finditer(r"[가-힣\u4e00-\u9fff]{4,}", t)) if known else []):
            bad = [i for i in range(*m.span()) if t[i] not in known]
            if len(bad) < 4 or bad[-1] - bad[0] != len(bad) - 1:
                continue
            a, b = bad[0], bad[-1] + 1
            bare = [re.sub(r"<[^>]*>", "", x) if is_html else x for x in (t[:a], t[b:])]
            left, right = "".join(KEY.findall(bare[0][-60:]))[-7:], "".join(KEY.findall(bare[1][:60]))[:7]
            found, k = set(), keys.find(left) if min(len(left), len(right)) == 7 else -1
            while k >= 0:
                j = keys.find(right, k + 7, k + 7 + 107)
                mid = src[pos[k + 6] + 1:pos[j]] if j >= 0 else "\n"
                if "\n" not in mid:
                    found.add(mid.strip())
                k = keys.find(left, k + 1)
            if len(found) == 1:
                new = found.pop()
                t = t[:a] + (H.escape(new, quote=False) if is_html else new) + t[b:]
                count += 1
        out.append(t)
    return out, count


def fill_clipped(texts, htmls, at, paras):
    """칸보다 긴 줄은 PDF 로 바꿀 때 끝이 잘린다(022번 29쪽 '…', 056번 47쪽 '…'). 표 칸 안의 줄바꿈 앞뒤 여덟 글자가
    원본에는 이어서 나오지 않고, 앞 여덟 글자의 문단이 1~4글자 더 이어진 다음에만 뒤 여덟 글자가 나오면 그 글자를 앞 줄 끝에 붙인다.
    그 줄로 끝나는 문단이 원본에 있으면 다른 표의 같은 항목이므로 두지 않는다(090번 78쪽 '…'). 같은 쪽 본문의 표 줄에도 넣는다.
    돌려주는 것: (본문 목록, 표 목록, 본문에서 채운 줄 수, 표에서 채운 줄 수)"""
    src = plain("\n".join(paras))
    pos = [i for i, ch in enumerate(src) if KEY.match(ch)]
    keys, whole_ = "".join(src[i] for i in pos), ["".join(KEY.findall(x)) for x in src.split("\n")]
    found = {}                                                   # 쪽 -> [(앞 여덟 글자, 채울 글, 뒤 여덟 글자)]

    def tail(line, left, right):
        out, k = set(), keys.find(left)
        while k >= 0:
            more = next((g for g in range(1, 5) if keys.startswith(right, k + 8 + g)), 0)
            if more:
                out.add(src[pos[k + 7] + 1:pos[k + 8 + more]].split("\n")[0].rstrip())
            k = keys.find(left, k + 1)
        new = out.pop() if len(out) == 1 else ""
        return new if KEY.search(new) and not any(x.endswith(line[-20:]) for x in whole_) else ""

    def mend(cell, page):
        parts = cell.split("<br>")
        bare = ["".join(KEY.findall(H.unescape(x))) for x in parts]
        all_, end = "".join(bare), 0
        for n in range(len(parts) - 1):
            end += len(bare[n])
            left, right = all_[max(0, end - 8):end], all_[end:end + 8]
            if min(len(left), len(right)) == 8 and left + right not in keys:
                new = tail(bare[n], left, right)
                if new:
                    parts[n] += H.escape(new, quote=False)
                    found.setdefault(page, []).append((left, new, right))
        return "<br>".join(parts)

    if keys:
        htmls = [re.sub(r"(<td[^>]*>)(.*?)(?=</td>)", lambda m: m[1] + mend(m[2], p), t, flags=re.S) for t, p in zip(htmls, at[1])]
    texts, count = list(texts), 0
    for n, page in enumerate(at[0]):
        for left, new, right in found.get(page, ()):
            where = [i for i, ch in enumerate(texts[n].replace("<br>", "    ")) if KEY.match(ch)]
            k = "".join(texts[n][i] for i in where).find(left + right)
            if k >= 0:
                texts[n] = texts[n][:where[k + 7] + 1] + new + texts[n][where[k + 7] + 1:]
                count += 1
    return texts, htmls, count, sum(map(len, found.values()))


def line_ends(path):
    """쪽마다, 끝에 빈칸 글자가 없이 한글에서 한글로 넘어간 줄들: {쪽: [(앞 줄, 다음 줄, 빈칸이 남은 쪽인지)]}. 칸 안의 짧은 줄('…')은
    보지 않는다. 빈칸이 남은 쪽은 다른 줄 끝에 빈칸 글자가 있는 쪽이다. 그런 쪽에서 빈칸 없이 끝난 줄은 낱말 가운데일 때가 많다.
    PDF 의 글 덩어리가 바뀌는 자리도 본다 (042번 74쪽 '…').
    둘째 값은 이 문서가 한 줄 안에 적은 낱말과 이웃한 두 낱말의 횟수(줄의 첫 낱말과 끝 낱말은 잘렸을 수 있어 한 낱말로는 세지 않는다)."""
    import pymupdf
    from glyphs import line_text, page_blocks
    pymupdf.TOOLS.mupdf_display_errors(False)
    out, own = {}, Words([])
    with pymupdf.open(path) as pdf:
        for no, page in enumerate(pdf, 1):
            lines = [line_text(x) for block in page_blocks(page) for x in block]
            for w in map(str.split, lines):
                own.one.update(w[1:-1])
                own.two.update(zip(w, w[1:]))
            over = [(a, b) for a, b in zip(lines, lines[1:])
                    if len(a.strip()) >= 15 and re.search(r"[가-힣]\s*$", a) and re.match(r"\s*[가-힣]", b)]
            kept = any(a[-1].isspace() for a, _ in over)
            out[no] = [(" ".join(a.split()), " ".join(b.split()), kept) for a, b in over if not a[-1].isspace()]
    return out, own


EDGE = re.compile(r"^[\[(<「『“‘]+|[\])>」』”’,.;:]+$")


SIDES = ((3, 2), (2, 3), (2, 2), (3, 1), (1, 3), (2, 1), (1, 2), (1, 1))      # 경계 앞뒤로 보는 글자 수. 긴 것부터


def side_keys(a, b):
    """두 줄의 경계 앞뒤 글자들: 줄 끝 '작성일자 등이' 와 줄 머리 '명확하게' -> '자등이|명확', '등이|명확하', …"""
    a, b = squash(a), squash(b)
    return [a[-x:] + "|" + b[:y] for x, y in SIDES]


def side_gaps(ends, ref):
    """원본 글 전체에서 앞뒤 글자가 같은 자리가 띄어 적힌 횟수와 붙여 적힌 횟수: {'등이|명확하': [띄움, 붙임]}"""
    seen = {k: [0, 0] for pairs in ends.values() for a, b, _ in pairs for k in side_keys(a, b)}
    with open(ref, encoding="utf-8") as f:
        for line in f:
            for s, sp in para_units(plain(unicodedata.normalize("NFC", p)) for p in json.loads(line)["paras"]):
                for i in range(1, len(s)):
                    if s[i - 1] + "|" + s[i] in seen and not sp[i] & FORCED:
                        for x, y in SIDES:
                            if i >= x and (k := s[i - x:i] + "|" + s[i:i + y]) in seen and i + y <= len(s):
                                seen[k][not sp[i]] += 1
    return seen


def apart_by_sides(a, b, gaps, least):
    """가장 긴 앞뒤 글자부터 보아, 두 번 넘게 적혔고 거의 늘(95%) 한 가지로 적힌 것을 따른다. least: 앞뒤를 합쳐 적어도 몇 글자를 볼지.
    정할 수 없으면 붙은 대로 둔다."""
    for k in side_keys(a, b):
        if len(k) - 1 < least:
            break
        split, joined = gaps[k]
        if split + joined >= 2 and max(split, joined) >= 0.95 * (split + joined):
            return split > joined
    return False


def part_wraps(texts, at, ends, words, gaps):
    """원본이 없는 문서에서, 다음 줄로 넘어가며 붙은 두 낱말을 다른 문서와 이 문서의 다른 줄에 더 자주 적힌 대로 띄운다
    (040번 44쪽 '…', 042번 68쪽 '…'). 줄 끝에 빈칸 글자가 있으면 언제나 낱말의 끝이었지만(96개 문서 4,866곳),
    없을 때는 낱말 가운데일 수도 끝일 수도 있다. 빈칸이 남은 쪽에서는 거의 늘(95%) 띄어 적힌 것만 띄운다.
    원본이 있는 96개 문서의 26,875곳에 이 규칙을 쓰면 97.7% 가 원본과 같다(모두 붙이면 81.3%. 2026-12-17, 그 문서 원본의 낱말은 빼고 셈).
    texts: 글들, at: 글마다 쪽 번호, words: 낱말 횟수들, gaps: side_gaps 의 결과. 돌려주는 것: (글 목록, 띄운 곳 수)"""
    count, out = 0, []
    for t, no in zip(texts, at):
        for a, b, kept in ends.get(no, ()):
            x, y = a.split()[-1], b.split()[0]
            pairs = {(x, y), tuple(EDGE.sub("", EDGE.sub("", w)) for w in (x, y))}
            spot = t.find(a[-8:] + b[:4])
            two, one_word = sum(w.two[p] for w in words for p in pairs), sum(w.one[p[0] + p[1]] for w in words for p in pairs)
            if kept:
                split = two > 19 * one_word or two == one_word == 0 and apart_by_sides(a, b, gaps, 3)
            else:
                split = two > one_word or two == one_word and apart_by_sides(a, b, gaps, 2)
            if spot >= 0 and split:
                spot += len(a[-8:])
                t = t[:spot] + " " + t[spot:]
                count += 1
        out.append(t)
    return out, count


def fill_symbols(texts, paras, is_html):
    """U+F000 을 원본의 기호로 바꾼 글 목록과 (원본에서 찾은 수, 자리로 정한 수)"""
    if not any(UNKNOWN in t for t in texts):
        return texts, (0, 0)
    src = join_old("\n".join(paras))
    pos = [i for i, ch in enumerate(src) if KEY.match(ch)]
    keys = "".join(src[i] for i in pos)
    alone = {plain(p.strip()) for p in paras if p.strip() and all(is_special(c) for c in p if not c.isspace())}
    st = Stream()
    for t in texts:
        st.add(t, is_html)
        st.cut()
    ours = [i for i, ch in enumerate(st.chars) if KEY.match(ch) or ch == "\x00"]      # 글자와 쪽 경계의 자리
    n_found = n_rule = 0
    for a, b in zip([-1] + ours, ours + [len(st.chars)]):
        holes = [i for i in range(a + 1, b) if st.chars[i] == UNKNOWN]
        if not holes:
            continue
        before, after = "", ""                          # 앞뒤로 이어지는 글자 (쪽을 넘지 않는다)
        for i in range(a, -1, -1):
            if st.chars[i] == "\x00" or len(before) >= 9:
                break
            before = st.chars[i] + before if KEY.match(st.chars[i]) else before
        for i in range(b, len(st.chars)):
            if st.chars[i] == "\x00" or len(after) >= 9:
                break
            after += st.chars[i] if KEY.match(st.chars[i]) else ""
        got = None
        for left, right in ((before[-4:], after[:5]), ("", after), (before, "")):
            q, vote = left + right, Counter()
            k = keys.find(q) if len(q) >= 5 else -1
            while k >= 0:
                m = k + len(left)
                lo, hi = (pos[m - 1] + 1 if m else 0), (pos[m] if m < len(pos) else len(src))
                sym = "".join(c for c in src[lo:hi] if is_special(c))
                if len(sym) > len(holes):
                    sym = sym[:len(holes)] if not right else sym[-len(holes):]
                if sym:
                    vote[sym] += 1
                k = keys.find(q, k + 1)
            if vote:
                got = vote.most_common(1)[0][0]
                break
        n_found += len(holes) if got else 0
        n_rule += 0 if got else len(holes)
        for n, i in enumerate(holes):
            if got:
                st.raw[i] = got[min(n, len(got) - 1)]
                continue
            head = i == 0 or hard_edge(st.gaps[i]) or st.chars[i - 1] == "\x00"
            tail = i + 1 >= len(st.chars) or hard_edge(st.gaps[i + 1]) or st.chars[i + 1] == "\x00"
            st.raw[i] = next(iter(alone)) if head and tail and len(alone) == 1 else "□" if head and not tail else "(인)"
    return [plain(t) for t in st.pieces()], (n_found, n_rule)


def para_units(paras):
    """문단 -> (글자들, 각 글자 앞의 사이). 사이: 0 붙음, 1 띄움, 2 강제 줄바꿈, 3 빈칸과 강제 줄바꿈."""
    out = []
    for p in paras:
        p = re.sub(LEADER, " ", p)
        chars, sp, gap = [], [], 0
        for ch in p:
            if ch.isspace():
                gap |= FORCED if ch == "\n" else 1
                continue
            chars.append("/" if ch == "|" else ch)
            sp.append(gap)
            gap = 0
        if chars:
            out.append(("".join(chars), tuple(sp)))
    return out


def soft(gap):
    """칸 경계가 아닌, 이어도 되는 사이인가"""
    return "|" not in gap and not re.search(r"</?(?:td|tr|table)", gap)


def broken(gap):
    return "\n" in gap or "<br>" in gap


def hard_edge(gap):
    return "\n" in gap or "<" in gap or "|" in gap


def spaced(unit):
    """문단을 띄어쓰기가 든 글로"""
    return "".join((" " if sp else "") + c for c, sp in zip(*unit))


class Words:
    """원본에 적힌 낱말과, 이웃한 두 낱말의 횟수"""

    def __init__(self, units):
        self.one, self.two = Counter(), Counter()
        for u in units:
            w = spaced(u).split(" ")
            self.one.update(w)
            self.two.update(zip(w, w[1:]))


def between(a, b, gap, idx, words):
    """한 줄에 붙어 있는 이웃한 두 문단 a, b 사이에 둘 것: ''(붙여 잇기), ' '(띄어 잇기), '\r'(줄 나누기). gap: 지금 놓인 것
    words: (이 문서의 낱말, 모든 문서의 낱말)"""
    ta, tb = spaced(a), spaced(b)
    if TOC.search(ta) and TOC.search(tb):
        return "\r"
    x, y = ta.split(" ")[-1], tb.split(" ")[0]
    if gap and (min(len(a[0]), len(b[0])) < 2 or b[0] == "귀하" or re.fullmatch(r"\d{1,3}", b[0]) or LABEL.fullmatch(ta) and not NEW_ITEM.match(b[0])):
        return gap                                              # '…', '…', '…' 처럼 옆 칸에 나눠 적은 한 줄
    if y[0] == ":" and len(a[0]) >= 20 and re.search("[가-힣]{2}", b[0]):     # 쌍점으로 시작하는 항목. 짧은 이름 뒤의 ': 값'은 한 줄이다 (030번 11쪽)
        return "\r"
    if y[0] in ")]」』”’,.:;" or x[-1] == "@":
        return "" if x[-1] == "@" else gap
    if NEW_ITEM.match(b[0]) or SENT_END.search(a[0][-2:]):      # 새 항목(글머리표·번호·괄호)이 시작되거나 앞 문장이 끝났다
        return gap if y[0] == "(" and len(b[0]) < WHOLE else "\r"
    josa = JOSA.search(x)
    word = not GOES_ON.search(x) and x not in MORE and not (josa and (len(josa.group()) > 1 or any(w.one[x[:josa.start()]] for w in words)))
    tied = word and TIED.fullmatch(y) and re.search(r"[가-힣A-Za-z0-9%)」』”’]$", x)
    if gap == " ":                                              # 이미 띄어져 있으면 조사 따위만 붙인다
        if tied:
            return ""
    for k in range(CONTEXT, MIN_SIDE - 1, -1):                  # 같은 문서의 다른 문단에 적힌 띄어쓰기
        got = idx.get(a[0][-k:] + "\x01" + b[0][:k]) if min(len(a[0]), len(b[0])) >= k else None
        if got is not None:
            return " " if got or gap == " " else ""
    for w, least in zip(words, (1, 2)):                         # 낱말로 견준다. 짧은 두 이름은 우연히 같을 수 있어 다른 문서의 것은 쓰지 않는다
        if least == 2 and word and len(ta) < 15 and len(tb) < 15 or len(re.findall("[가-힣A-Za-z0-9]", x + y)) < 3:
            continue
        one, two = w.one[x + y], w.two[(x, y)]
        if one or two:
            return " " if two >= one or gap == " " else ""
    if tied:
        return ""
    return "\r" if word else " "


def after_break(x, y, words):
    """원본이 강제로 줄을 바꾼 자리가 한 줄로 붙어 있을 때: 낱말 가운데면 붙여 두고 아니면 띄운다."""
    return "" if any(w.one[x + y] and not w.two[(x, y)] for w in words) else " "


def put(gaps, pos, flag, x, y, words, count):
    """pos 앞의 사이를 원본(flag)대로 고친다. x, y: 그 앞뒤 낱말. count: [빈칸, 이은 줄] 을 센다."""
    now = gaps[pos]
    if "…" in now or LEAD.search(now):                           # 목차의 점선은 둔다
        return
    if flag >= FORCED:                                          # 원본도 줄을 바꾼 자리: 줄바꿈은 두고, 붙어 있으면 띄운다
        want = now if now else " " if flag > FORCED else after_break(x, y, words)
    else:
        want = " " if flag else ""
    if now != want:
        count[1 if broken(now) else 0] += 1
        gaps[pos] = want


def word_at(unit, j):
    """문단의 j 번째 글자 바로 앞 낱말과, 거기서 시작하는 낱말"""
    c, sp = unit
    a = j - 1
    while a > 0 and not sp[a]:
        a -= 1
    b = j + 1
    while b < len(c) and not sp[b]:
        b += 1
    return c[a:j], c[j:b]


def rising(hits):
    """(i, j) 목록(i 순)에서 j 도 커지는 가장 긴 짝들"""
    tops, ends, prev = [], [], []
    for n, (_, j) in enumerate(hits):
        k = bisect_left(tops, j)
        prev.append(ends[k - 1] if k else -1)
        tops[k:k + 1], ends[k:k + 1] = [j], [n]
    out, n = [], ends[-1] if ends else -1
    while n >= 0:
        out.append(hits[n])
        n = prev[n]
    return out[::-1]


def pair(a, b):
    """두 글자열을 앞에서부터 차례로 짝짓는다. a 의 글자마다 짝인 b 의 자리, 없으면 -1.
    양쪽에 한 번씩만 나오는 긴 조각을 기준으로 먼저 맞추고, 그 사이를 더 짧은 조각으로 좁혀 간다."""
    m = [-1] * len(a)
    todo = [(0, len(a), 0, len(b), 0)]
    while todo:
        a0, a1, b0, b1, step = todo.pop()
        while a0 < a1 and b0 < b1 and a[a0] == b[b0]:
            m[a0] = b0
            a0, b0 = a0 + 1, b0 + 1
        while a1 > a0 and b1 > b0 and a[a1 - 1] == b[b1 - 1]:
            a1, b1 = a1 - 1, b1 - 1
            m[a1] = b1
        if a0 >= a1 or b0 >= b1 or step >= len(GRAMS):
            continue
        k = GRAMS[step]
        if k < 8 and max(a1 - a0, b1 - b0) > 3000:       # 넓은 곳에서 짧은 조각은 우연히 같을 수 있다
            continue
        mine, other = {}, {}
        for i in range(a0, a1 - k + 1):
            g = a[i:i + k]
            mine[g] = -1 if g in mine else i
        for j in range(b0, b1 - k + 1):
            g = b[j:j + k]
            if g in mine:
                other[g] = -1 if g in other else j
        hits = rising(sorted((i, other[g]) for g, i in mine.items() if i >= 0 and other.get(g, -1) >= 0))
        if not hits:
            todo.append((a0, a1, b0, b1, step + 1))
            continue
        for i, j in hits:
            if i < a0 or j < b0:
                if i - a0 != j - b0:                      # 앞 조각과 어긋나게 겹친다
                    continue
            elif i > a0 or j > b0:
                todo.append((a0, i, b0, j, step))
            for n in range(max(i, a0), i + k):
                m[n] = n - i + j
            a0, b0 = i + k, j + k
        todo.append((a0, a1, b0, b1, step))
    return m


def key_letters(units):
    """원본의 글자(한글·영문·숫자)들과 그 자리 (문단 번호, 문단 안 자리)"""
    src, at = [], []
    for n, (c, _) in enumerate(units):
        for j, ch in enumerate(c):
            if KEY.match(ch):
                src.append(ch)
                at.append((n, j))
    return "".join(src), at


def in_order(stream, units, src, at, idx, words, decided, count):
    """1) 순서 맞추기. (우리 글자의 자리들, 짝인 원본 문단 번호들, 나눈 줄 수)를 돌려준다."""
    s, gaps = "".join(stream.chars), stream.gaps
    pos = [i for i, ch in enumerate(s) if KEY.match(ch)]
    m = pair("".join(s[i] for i in pos), src)
    n_split, a = 0, 0
    while a < len(m):
        b = a + 1
        while b < len(m) and m[a] >= 0 and m[b] == m[b - 1] + 1:
            b += 1
        for i in range(a + 1, b) if b - a >= RUN else ():
            lo, hi = pos[i - 1] + 1, pos[i]
            if not all(soft(gaps[k]) for k in range(lo, hi + 1)) or "\x00" in s[lo:hi]:
                continue
            (n1, j1), (n2, j2) = at[m[i] - 1], at[m[i]]
            (c1, sp1), (c2, sp2) = units[n1], units[n2]
            if n1 == n2:
                mark, flags = c1[j1 + 1:j2], sp1[j1 + 1:j2 + 1]
            elif n2 == n1 + 1:
                mark, flags = c1[j1 + 1:] + c2[:j2], sp1[j1 + 1:] + (PARA,) + sp2[1:j2 + 1]
            else:
                continue
            if len(mark) != hi - lo or n1 != n2 and mark != s[lo:hi]:       # 사이에 낀 기호가 다르다(자동 글머리표 등)
                continue
            for k, flag in zip(range(lo, hi + 1), flags):
                # 좁은 칸에 '요구<br>사항'처럼 문단을 나눠 적은 이름은 whole() 이 같은 이름의 문단을 보고 잇는다
                decided[k] = not (flag == PARA and "<br>" in gaps[k] and "\n" not in gaps[k])
                if flag != PARA:
                    put(gaps, k, flag, *(word_at(units[n2], j2 - (hi - k)) if flag == FORCED else ("", "")), words, count)
                elif not broken(gaps[k]) and "…" not in gaps[k]:
                    want = between(units[n1], units[n2], gaps[k], idx, words)
                    n_split += want == "\r"
                    count[0] += want in ("", " ") and want != gaps[k]
                    gaps[k] = want
        a = b
    known = [(p, at[q][0]) for p, q in zip(pos, m) if q >= 0]
    return [p for p, _ in known], [n for _, n in known], n_split


def whole_places(s, gaps, c, toc):
    """문단 c 가 이어진 글로 통째로 놓인 자리들. toc: 목차 줄('1. 사업개요 1')인지"""
    where, k = [], s.find(c)
    while k >= 0:
        ok = all(soft(gaps[j]) for j in range(k + 1, k + len(c)))
        end = gaps[k + len(c)] if k + len(c) < len(gaps) else "\n"
        at_end = hard_edge(end) or s[k + len(c):k + len(c) + 1] == "\x00"
        if ok and len(c) < WHOLE:
            ok = (hard_edge(gaps[k]) or k == 0 or s[k - 1] == "\x00") and at_end
        if ok and toc:       # '1. 사업개요 1' 이 본문의 '1. 사업개요' 와 다음 줄 '1) …' 에 걸쳐 맞는 것을 막는다
            ok = at_end and not any(broken(gaps[j]) for j in range(k + 1, k + len(c)))
        if ok:
            where.append(k)
        k = s.find(c, k + (len(c) if ok else 1))
    return where


def closest_spacing(c, kinds, gaps, k, near):
    """글자는 같고 띄어쓰기가 다른 문단들 가운데 자리 k 에 쓸 것. kinds: [(문단 번호, 띄어쓰기)],
    near: 자리 k 가 원본의 몇 번째 문단쯤인지"""
    def far(kind):
        """지금 놓인 빈칸과 다른 수, 자리의 거리"""
        u = kind[1]
        return (sum((gaps[k + j] == " ") != (u[j] % 2 == 1) for j in range(1, len(c)) if gaps[k + j] in ("", " ") and u[j] < FORCED),
                abs(kind[0] - near))

    return min(kinds, key=far)[1]


def fill_whole(c, sp, k, gaps, decided, inside, words, count):
    """자리 k 에 놓인 문단 c 의 글자 사이를 띄어쓰기 sp 대로 적는다."""
    # 이미 정한 띄어쓰기와 어긋나는 문단이면 나뉜 줄을 잇지 않는다 ('입 찰 공 고<br>번 호' 와 '입찰공고번호')
    fits = all(sp[j] >= FORCED or (gaps[k + j] == " ") == (sp[j] == 1) for j in range(1, len(c)) if decided[k + j] and not broken(gaps[k + j]))
    for j in range(1, len(c)):
        pos = k + j
        inside[pos] = True
        if decided[pos] or broken(gaps[pos]) and not fits:
            continue
        decided[pos] = True
        put(gaps, pos, sp[j], *(word_at((c, sp), j) if sp[j] == FORCED else ("", "")), words, count)


def split_stuck(s, gaps, decided, inside, start_at, end_at):
    """원본에서 떨어져 있는 두 문단이 빈칸도 없이 붙어 있는 곳을 나눈다 (087번 92쪽에 모아 찍은 메모 글 '…').
    나눈 줄 수를 돌려준다."""
    n_split = 0
    for k in start_at.keys() & end_at:
        if gaps[k] == "" and not decided[k] and not inside[k] and start_at[k] >= 10 and re.fullmatch("[가-힣A-Za-z0-9]{2}", s[k - 1:k + 1]):
            gaps[k], decided[k] = "\r", True
            n_split += 1
    return n_split


def join_neighbors(s, gaps, units, idx, words, decided, inside, start_at, count):
    """3) 이웃한 두 문단이 한 줄로 붙어 있는 곳. 나눈 줄 수를 돌려준다."""
    n_split = 0
    follow = {}
    for a, b in zip(units, units[1:]):
        if min(len(a[0]), len(b[0])) >= 2 and len(a[0]) + len(b[0]) >= WHOLE:
            follow.setdefault(a[0][-TAIL:], {}).setdefault(b[0][:TAIL], (a, b))

    def edge(k):
        return k == 0 or k >= len(s) or "\x00" in (s[k - 1], s[k]) or hard_edge(gaps[k]) or k in start_at

    for tail, nxt in follow.items():
        k = s.find(tail)
        while k >= 0:
            end = k + len(tail)
            for head, (a, b) in nxt.items() if len(tail) == TAIL or edge(k) else ():
                # 자동 번호·글머리표("1)", "○", "가.")는 HWP 글에 없으므로 4글자까지 건너뛴다
                q = s.find(head, end, end + 4 + len(head))
                if q < 0 or any(decided[j] or inside[j] for j in range(end, q + 1)) or len(head) < WHOLE and not edge(q + len(head)):
                    continue
                if re.search(r"[가-힣]{2}|[A-Za-z]{2}", s[end:q]) or not all(soft(gaps[j]) for j in range(end, q + 1)):
                    continue
                at = end
                while at < q and s[at] in CLOSER:      # 닫는 괄호·마침표는 앞 문단 몫이다
                    at += 1
                if not any(broken(gaps[j]) or "…" in gaps[j] for j in range(end, q + 1)):
                    want = "\r" if at < q else between(a, b, gaps[at], idx, words)      # \r: 아래에서 표 안이면 <br>, 본문이면 줄바꿈으로
                    n_split += want == "\r"
                    count[0] += want in ("", " ") and want != gaps[at]
                    gaps[at] = want
                decided[at] = True
                break
            k = s.find(tail, k + 1)
    return n_split


def whole(stream, units, idx, words, decided, count, known):
    """2) 문단 전체가 이어진 글로 있는 곳, 3) 이웃한 두 문단이 한 줄로 붙어 있는 곳. 나눈 줄 수를 돌려준다.
    known: 1)에서 짝지은 (우리 자리들, 원본 문단 번호들)"""
    s = "".join(stream.chars)
    gaps = stream.gaps
    inside = [False] * len(gaps)       # 문단 전체를 찾은 곳의 안쪽. 띄어쓰기를 못 정했어도 줄은 나누지 않는다
    variants = {}
    for n, (c, sp) in enumerate(units):
        variants.setdefault(c, []).append((n, sp))

    def about(k):
        """자리 k 가 원본의 몇 번째 문단쯤인지"""
        i = bisect_left(known[0], k)
        return known[1][min(i, len(known[1]) - 1)] if known[1] else 0

    start_at = {}      # 문단이 시작하는 자리 -> 문단 길이 (3단계용)
    end_at = set()     # 10글자가 넘는 문단이 끝난 바로 뒤의 자리
    for c in sorted(variants, key=len, reverse=True):
        if len(c) < 2:
            continue
        kinds = variants[c]
        uniq = {sp for _, sp in kinds}
        toc = all(TOC.search(spaced((c, sp))) for sp in uniq)
        for k in whole_places(s, gaps, c, toc):
            sp = closest_spacing(c, kinds, gaps, k, about(k)) if len(uniq) > 1 else kinds[0][1]
            if len(c) >= WHOLE:
                start_at.setdefault(k, len(c))
            if len(c) >= 10:
                end_at.add(k + len(c))
            fill_whole(c, sp, k, gaps, decided, inside, words, count)
    n_split = split_stuck(s, gaps, decided, inside, start_at, end_at)
    return n_split + join_neighbors(s, gaps, units, idx, words, decided, inside, start_at, count)


def build_index(units):
    """(앞 글자들, 뒤 글자들) -> 띄움 여부. 원본에 두 가지가 다 있으면 None."""
    idx = {}
    for s, sp in units:
        for i in range(1, len(s)):
            if sp[i] >= FORCED:
                continue
            for left in range(MIN_SIDE, CONTEXT + 1):
                if i < left:
                    break
                for right in range(MIN_SIDE, CONTEXT + 1):
                    if i + right > len(s):
                        break
                    key = s[i - left:i] + "\x01" + s[i:i + right]
                    if idx.setdefault(key, sp[i]) != sp[i]:
                        idx[key] = None
    return idx


def longest(stream, decided, units, src, at, words, count):
    """4) 아직 못 정한 사이마다, 앞뒤 글이 가장 길게 같은 원본 자리를 찾아 따른다. 같은 칸(쪽) 안에서 글자만 견주고,
    사이에 낀 기호가 원본과 같을 때만 고친다. 원본이 문단을 바꾼 자리는 손대지 않는다."""
    s, gaps = "".join(stream.chars), stream.gaps
    pos, part, seg = [], [], 0         # 우리 글자의 자리, 그 글자가 든 칸의 번호
    for i, ch in enumerate(s):
        seg += ch == "\x00" or not soft(gaps[i])
        if KEY.match(ch):
            pos.append(i)
            part.append(seg)
    own = "".join(s[i] for i in pos)
    todo = [m for m in range(1, len(pos)) if part[m] == part[m - 1] and not all(decided[pos[m - 1] + 1:pos[m] + 1])]
    if not todo:
        return
    index = {}
    for q in range(REACH, len(src) - REACH + 1):
        index.setdefault(src[q - REACH:q + REACH], []).append(q)
    for m in todo:
        if m < REACH or part[m - REACH] != part[m] or m + REACH > len(pos) or part[m + REACH - 1] != part[m]:
            continue
        best, got = (0, 0), {}
        for q in index.get(own[m - REACH:m + REACH], ())[:500]:
            a = b = REACH
            while a < WIDE and m > a and q > a and part[m - a - 1] == part[m] and own[m - a - 1] == src[q - a - 1]:
                a += 1
            while b < WIDE and m + b < len(pos) and q + b < len(src) and part[m + b] == part[m] and own[m + b] == src[q + b]:
                b += 1
            if (min(a, b), a + b) < best:
                continue
            if (min(a, b), a + b) > best:
                best, got = (min(a, b), a + b), {}
            (n1, j1), (n2, j2) = at[q - 1], at[q]
            c, sp = units[n2]
            got[("\n", ()) if n1 != n2 else (c[j1 + 1:j2], sp[j1 + 1:j2 + 1])] = (n2, j2)
        if len(got) != 1:
            continue
        (between_, flags), (n2, j2) = next(iter(got.items()))
        lo, hi = pos[m - 1] + 1, pos[m]
        if between_ != s[lo:hi]:
            continue
        for k, flag in zip(range(lo, hi + 1), flags):
            if not decided[k]:
                decided[k] = True
                x = word_at(units[n2], j2 - (hi - k)) if flag == FORCED else ("", "")
                put(gaps, k, flag, *x, words, count)


def hangul(ch):
    return "가" <= ch <= "힣"


def by_context(stream, decided, idx):
    """문단 전체로 못 찾은 경계를 앞뒤 글자로 판단한다 (빈칸만. 줄바꿈은 그대로)."""
    s, gaps, n = "".join(stream.chars), stream.gaps, 0
    line = [0]         # 각 글자가 속한 줄의 시작
    for i in range(1, len(s)):
        line.append(i if "\n" in gaps[i] or "<" in gaps[i] or "|" in gaps[i] or s[i - 1] == "\x00" else line[-1])
    end = len(s)
    ends = [0] * len(s)
    for i in range(len(s) - 1, -1, -1):
        ends[i] = end
        if line[i] == i:
            end = i
    for i in range(1, len(s)):
        if decided[i] or line[i] == i or gaps[i] not in ("", " ") or not (hangul(s[i - 1]) or hangul(s[i])):
            continue
        left, right = min(CONTEXT, i - line[i]), min(CONTEXT, ends[i] - i)
        if left < MIN_SIDE or right < MIN_SIDE:
            continue
        want = idx.get(s[i - left:i] + "\x01" + s[i:i + right])
        if want is not None and want != (gaps[i] == " "):
            gaps[i] = " " if want else ""
            n += 1
    return n


def restore(texts, units, is_html, words):
    """글 목록을 고친 목록과 (빈칸, 이은 줄, 나눈 줄) 수"""
    st = Stream()
    for t in texts:
        st.add(t, is_html)
        st.cut()
    decided, count, idx = [False] * len(st.gaps), [0, 0], build_index(units)
    src, at = key_letters(units)
    *known, n_split = in_order(st, units, src, at, idx, words, decided, count)
    n_split += whole(st, units, idx, words, decided, count, known)
    longest(st, decided, units, src, at, words, count)
    count[0] += by_context(st, decided, idx)
    out = []
    for piece in st.pieces():
        if "\r" in piece:
            if is_html:
                piece = piece.replace("\r", "<br>")
            else:
                piece = "\n".join(ln.replace("\r", "<br>" if ln.startswith("|") else "\n") for ln in piece.split("\n"))
        out.append(piece)
    return out, (*count, n_split)


def squash(t):
    return re.sub(r"\s+|<br>", "", t)


ALL_WORDS = []          # 모든 문서의 낱말. 일꾼 프로세스마다 한 번 만든다


def load_words(path):
    with open(path, encoding="utf-8") as f:
        ALL_WORDS[:] = [Words(u for line in f for u in para_units(plain(unicodedata.normalize("NFC", p)) for p in json.loads(line)["paras"]))]


def one(job):
    doc, paras, pages, htmls, at, path, ref = job
    paras = [unicodedata.normalize("NFC", p) for p in paras]
    units = para_units(plain(p) for p in paras)
    heads, tails = [], []
    for t in pages:
        if t.startswith("[OCR]"):
            heads.append("")
            tails.append(t)
        else:
            h, sep, tail = t.partition(OCR_MARK)
            body = h.rstrip()
            heads.append(body)
            tails.append(h[len(body):] + sep + tail)
    heads, s1 = fill_symbols(heads, paras, False)
    htmls, s2 = fill_symbols(htmls, paras, True)
    if not units:                                # HWP 가 없는 문서
        ends, own = line_ends(path)
        gaps = side_gaps(ends, ref)
        heads, w1 = part_wraps(heads, at[0], ends, (ALL_WORDS[0], own), gaps)
        htmls, w2 = part_wraps(htmls, at[1], ends, (ALL_WORDS[0], own), gaps)
        return doc, [h + t for h, t in zip(heads, tails)], htmls, (w1, 0, 0, *s1, 0, 0), (w2, 0, 0, *s2, 0, 0)
    heads, b1 = fill_broken(heads, paras, False)
    htmls, b2 = fill_broken(htmls, paras, True)
    heads, htmls, c1, c2 = fill_clipped(heads, htmls, at, paras)
    words = (Words(units), ALL_WORDS[0])
    new_heads, n1 = restore(heads, units, False, words)
    new_html, n2 = restore(htmls, units, True, words)
    for old, new in list(zip(heads, new_heads)) + list(zip(htmls, new_html)):
        if squash(old) != squash(new):      # 글자가 바뀌면 안 된다
            raise ValueError(f"{doc}: 글자가 달라짐\n{old[:200]}\n{new[:200]}")
    return doc, [h + t for h, t in zip(new_heads, tails)], new_html, (*n1, *s1, b1, c1), (*n2, *s2, b2, c2)


def html_text(html):
    """HTML 표의 글만 (검색용 text 필드)"""
    cells = re.findall(r"<td[^>]*>(.*?)</td>", html, re.S)
    return " ".join(x for x in (H.unescape(c.replace("<br>", "\n")).strip() for c in cells) if x)


def main(root: Path, pdfs: Path) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    refs = {}
    with open(root / P.HWP_REFERENCE, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            refs[r["doc"]] = r["paras"]
    pc, tc = root / P.PAGES_CLEAN, root / P.TABLES
    pages = [json.loads(l) for l in pc.open(encoding="utf-8")]
    tables = [json.loads(l) for l in tc.open(encoding="utf-8")]
    by_doc = {}
    for i, r in enumerate(pages):
        by_doc.setdefault(unicodedata.normalize("NFC", r["doc"]), ([], []))[0].append(i)
    for i, r in enumerate(tables):
        by_doc[unicodedata.normalize("NFC", r["doc"])][1].append(i)
    paths = {unicodedata.normalize("NFC", p.stem): str(p) for p in pdfs.glob("*.pdf")}
    jobs = [(d, refs.get(d, []), [pages[i]["text"] for i in a], [tables[i]["html"] for i in b],
             ([pages[i]["page"] for i in a], [tables[i]["page"] for i in b]), paths.get(d), root / P.HWP_REFERENCE) for d, (a, b) in by_doc.items()]
    log = []
    with ProcessPoolExecutor(6, initializer=load_words, initargs=(root / P.HWP_REFERENCE,)) as ex:
        for doc, texts, htmls, n1, n2 in ex.map(one, jobs):
            a, b = by_doc[doc]
            for i, t in zip(a, texts):
                pages[i]["text"] = t
            for i, h in zip(b, htmls):
                tables[i]["html"] = h
            log += [["본문", doc, *n1], ["표", doc, *n2]]
    for t in tables:
        t["text"] = html_text(t["html"])
    for path, rows in ((pc, pages), (tc, tables)):
        with path.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(root / P.SPACING_RESTORED, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["대상", "문서", "고친 빈칸", "이은 줄", "나눈 줄", "원본에서 찾은 기호", "자리로 정한 기호", "되돌린 깨진 글", "채운 줄 끝"]] + log)
    for kind in ("본문", "표"):
        rows = [r for r in log if r[0] == kind]
        print(kind, "고친 빈칸", sum(r[2] for r in rows), "/ 이은 줄", sum(r[3] for r in rows),
              "/ 나눈 줄", sum(r[4] for r in rows), "/ 원본에서 찾은 기호", sum(r[5] for r in rows),
              "/ 자리로 정한 기호", sum(r[6] for r in rows), "/ 되돌린 깨진 글", sum(r[7] for r in rows),
              "/ 채운 줄 끝", sum(r[8] for r in rows), "/ 문서", len(rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else Path(sys.argv[1]) / P.PDF)
