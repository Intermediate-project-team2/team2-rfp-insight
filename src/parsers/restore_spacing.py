"""HWP 원본 문단을 정답으로 삼아 띄어쓰기와 줄바꿈, 한컴 전용 기호를 되돌린다.

기호: 한컴 전용 기호(네모 안 숫자, 동그라미 안 '인', 겹낫표 등)는 PDF 에서 모두 같은 코드(U+F000)로 뭉개져 있다. 앞뒤 글자가
같은 자리를 원본에서 찾아 어떤 기호인지 알아내고 보통 글자로 적는다(glyphs.HWP_SYMBOL).
띄어쓰기: 그 밖의 글자는 하나도 바꾸지 않는다.

PDF 에는 문단 정보가 없어, 폭이 모자라 넘어간 줄과 진짜 줄바꿈을 구별할 수 없고 줄 끝의 빈칸도 사라진다.
원본 HWP 문단(hwp_reference.py)을 파싱한 글에서 찾아 그 문단의 띄어쓰기를 그대로 옮긴다.
  1) 문단 전체가 이어진 글로 있으면: 그 안의 빈칸을 원본대로 맞추고, 문단 가운데의 줄바꿈(<br>)은 잇는다.
  2) 이웃한 두 문단이 한 줄로 붙어 있으면: 별개의 항목이면 줄을 나누고, 문장 가운데서 나뉜 문단이면 띄어 잇고, 낱말 가운데서 나뉜
     것이면 붙여 잇는다(between). 원본의 다른 곳에 같은 말이 어떻게 적혀 있는지를 먼저 본다.
  3) 문단 전체로는 못 찾은 곳: 앞뒤 5글자가 원본에 있고 원본의 띄어쓰기가 한 가지뿐일 때만 따른다.
원본에 두 가지 띄어쓰기가 다 있어 정할 수 없으면 PDF 를 그대로 둔다. OCR 글은 손대지 않는다.
HWP 가 없는 문서(013, 026, 040, 042)는 띄어쓰기를 그대로 두고, 전용 기호는 줄 머리면 □, 아니면 (인) 으로 적는다(040·042번 그림 확인).

사용: python -I -X utf8 src/parsers/restore_spacing.py <프로젝트 루트>
입력·갱신: parsed/pages_clean.jsonl, parsed/tables.jsonl / 기록: parsed/띄어쓰기_복원.csv
"""
import csv
import html as H
import json
import re
import sys
import unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glyphs import HWP_SYMBOL, UNKNOWN, plain  # noqa: E402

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
TEXT_TOKEN = re.compile(r"<br>|\s+|\||[^\s|<]|<", re.S)
HTML_TOKEN = re.compile(r"<[^>]+>|\s+|&[#\w]+;|.", re.S)


class Stream:
    """글자(content)와 글자 사이(gap)로 나눈 글. gap 은 빈칸·줄바꿈·<br>·칸 경계를 담은 원래 문자열."""

    def __init__(self):
        self.chars, self.raw, self.gaps = [], [], []
        self.pending = ""

    def add(self, text, is_html):
        for m in (HTML_TOKEN if is_html else TEXT_TOKEN).finditer(text):
            t = m.group(0)
            gap = t.isspace() or (t.startswith("<") if is_html else t in ("|", "<br>"))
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


def is_special(ch):
    return ord(ch) in HWP_SYMBOL or "\u1100" <= ch <= "\u11ff"


def fill_symbols(texts, paras, is_html):
    """U+F000 을 원본의 기호로 바꾼 글 목록과 (원본에서 찾은 수, 자리로 정한 수)"""
    if not any(UNKNOWN in t for t in texts):
        return texts, (0, 0)
    src = "\n".join(paras)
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
    """문단 -> (글자들, 각 글자 앞이 띄어져 있는지). 문단 안의 강제 줄바꿈은 None(손대지 않음)."""
    out = []
    for p in paras:
        chars, sp, gap = [], [], False
        for ch in p:
            if ch.isspace():
                gap = None if ch == "\n" or gap is None else True
                continue
            chars.append("/" if ch == "|" else ch)
            sp.append(gap)
            gap = False
        if chars:
            out.append(("".join(chars), tuple(sp)))
    return out


def soft(gap):
    """칸 경계가 아닌, 이어도 되는 사이인가"""
    return "|" not in gap and not re.search(r"</?(?:td|tr|table)", gap)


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
    x, y = ta.split(" ")[-1], tb.split(" ")[0]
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


def align(stream, units, words=None):
    s = "".join(stream.chars)
    gaps = stream.gaps
    decided = [False] * len(gaps)
    n_space = n_join = n_split = 0
    # 같은 글에 띄어쓰기가 다른 문단이 여럿이면 나온 순서대로 짝지을 수 있을 때만 쓴다
    variants = {}
    for i, (c, sp) in enumerate(units):
        variants.setdefault(c, []).append(sp)
    start_at = {}      # 문단이 시작하는 자리 -> 문단 길이 (2단계용)
    for c in sorted(variants, key=len, reverse=True):
        if len(c) < 2:
            continue
        where, k = [], s.find(c)
        while k >= 0:
            ok = all(soft(gaps[j]) for j in range(k + 1, k + len(c)))
            if ok and len(c) < WHOLE:
                end = gaps[k + len(c)] if k + len(c) < len(gaps) else "\n"
                ok = (hard_edge(gaps[k]) or k == 0 or s[k - 1] == "\x00") and (hard_edge(end) or s[k + len(c):k + len(c) + 1] == "\x00")
            if ok:
                where.append(k)
            k = s.find(c, k + (len(c) if ok else 1))
        if not where:
            continue
        kinds = variants[c]
        uniq = set(kinds)
        if len(uniq) == 1:
            plan = [kinds[0]] * len(where)
        elif len(kinds) == len(where):
            plan = kinds
        else:        # 정할 수 없는 자리만 빼고(원본이 모두 같은 자리만) 쓴다
            same = tuple(col[0] if len(set(col)) == 1 else None for col in zip(*kinds))
            plan = [same] * len(where)
        for k, sp in zip(where, plan):
            if len(c) >= WHOLE:
                start_at.setdefault(k, len(c))
            for j in range(1, len(c)):
                pos = k + j
                if decided[pos] or sp[j] is None:
                    continue
                decided[pos] = True
                want = " " if sp[j] else ""
                if gaps[pos] != want:
                    if "<br>" in gaps[pos] or "\n" in gaps[pos]:
                        n_join += 1
                    else:
                        n_space += 1
                    gaps[pos] = want
    # 2) 이웃한 두 문단이 한 줄로 붙어 있는 곳
    follow, idx = {}, build_index(units)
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
                if q < 0 or any(decided[j] for j in range(end, q + 1)) or len(head) < WHOLE and not edge(q + len(head)):
                    continue
                if re.search(r"[가-힣]{2}|[A-Za-z]{2}", s[end:q]) or not all(soft(gaps[j]) for j in range(end, q + 1)):
                    continue
                at = end
                while at < q and s[at] in CLOSER:      # 닫는 괄호·마침표는 앞 문단 몫이다
                    at += 1
                if not any("<br>" in gaps[j] or "\n" in gaps[j] for j in range(end, q + 1)):
                    want = "\r" if at < q else between(a, b, gaps[at], idx, words)      # \r: 아래에서 표 안이면 <br>, 본문이면 줄바꿈으로
                    n_split += want == "\r"
                    n_space += want in ("", " ") and want != gaps[at]
                    gaps[at] = want
                decided[at] = True
                break
            k = s.find(tail, k + 1)
    return decided, n_space, n_join, n_split


def build_index(units):
    """(앞 글자들, 뒤 글자들) -> 띄움 여부. 원본에 두 가지가 다 있으면 None."""
    idx = {}
    for s, sp in units:
        for i in range(1, len(s)):
            if sp[i] is None:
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
    decided, a, b, c = align(st, units, words)
    a += by_context(st, decided, build_index(units))
    out = []
    for piece in st.pieces():
        if "\r" in piece:
            if is_html:
                piece = piece.replace("\r", "<br>")
            else:
                piece = "\n".join(ln.replace("\r", "<br>" if ln.startswith("|") else "\n") for ln in piece.split("\n"))
        out.append(piece)
    return out, (a, b, c)


def squash(t):
    return re.sub(r"\s+|<br>", "", t)


ALL_WORDS = []          # 모든 문서의 낱말. 일꾼 프로세스마다 한 번 만든다


def load_words(path):
    with open(path, encoding="utf-8") as f:
        ALL_WORDS[:] = [Words(u for line in f for u in para_units(plain(unicodedata.normalize("NFC", p)) for p in json.loads(line)["paras"]))]


def one(job):
    doc, paras, pages, htmls = job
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
        return doc, [h + t for h, t in zip(heads, tails)], htmls, (0, 0, 0, *s1), (0, 0, 0, *s2)
    words = (Words(units), ALL_WORDS[0])
    new_heads, n1 = restore(heads, units, False, words)
    new_html, n2 = restore(htmls, units, True, words)
    for old, new in list(zip(heads, new_heads)) + list(zip(htmls, new_html)):
        if squash(old) != squash(new):      # 글자가 바뀌면 안 된다
            raise ValueError(f"{doc}: 글자가 달라짐\n{old[:200]}\n{new[:200]}")
    return doc, [h + t for h, t in zip(new_heads, tails)], new_html, (*n1, *s1), (*n2, *s2)


def html_text(html):
    """HTML 표의 글만 (검색용 text 필드)"""
    cells = re.findall(r"<td[^>]*>(.*?)</td>", html, re.S)
    return " ".join(x for x in (H.unescape(c.replace("<br>", "\n")).strip() for c in cells) if x)


def main(root: Path) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    refs = {}
    with open(root / "parsed/hwp_reference.jsonl", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            refs[r["doc"]] = r["paras"]
    pc, tc = root / "parsed/pages_clean.jsonl", root / "parsed/tables.jsonl"
    pages = [json.loads(l) for l in pc.open(encoding="utf-8")]
    tables = [json.loads(l) for l in tc.open(encoding="utf-8")]
    by_doc = {}
    for i, r in enumerate(pages):
        by_doc.setdefault(unicodedata.normalize("NFC", r["doc"]), ([], []))[0].append(i)
    for i, r in enumerate(tables):
        by_doc[unicodedata.normalize("NFC", r["doc"])][1].append(i)
    jobs = [(d, refs.get(d, []), [pages[i]["text"] for i in a], [tables[i]["html"] for i in b])
            for d, (a, b) in by_doc.items()]
    log = []
    with ProcessPoolExecutor(6, initializer=load_words, initargs=(root / "parsed/hwp_reference.jsonl",)) as ex:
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
    with open(root / "parsed/띄어쓰기_복원.csv", "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["대상", "문서", "고친 빈칸", "이은 줄", "나눈 줄", "원본에서 찾은 기호", "자리로 정한 기호"]] + log)
    for kind in ("본문", "표"):
        rows = [r for r in log if r[0] == kind]
        print(kind, "고친 빈칸", sum(r[2] for r in rows), "/ 이은 줄", sum(r[3] for r in rows),
              "/ 나눈 줄", sum(r[4] for r in rows), "/ 원본에서 찾은 기호", sum(r[5] for r in rows),
              "/ 자리로 정한 기호", sum(r[6] for r in rows), "/ 문서", len(rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
