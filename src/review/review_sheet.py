"""검수표(쪽 단위)의 AI판정·원문근거·수정후재검증결과를 채운다.

사용: python -I -X utf8 src/review/review_sheet.py <프로젝트 루트> <수정 전 parsed 폴더> [수정 후 parsed 폴더]
입력: 공유자료/최종/검수표_쪽단위.csv, 공유자료/최종/그림대조_기록.csv (AI 가 쪽 그림을 보고 적은 기록)
- 표       그 쪽 표의 행·열이 HWP 원본 표와 같은가 (compare_tables)
- 텍스트   PDF 글자와 줄이 모두 있는가 (pdf_coverage), HWP 문단이 끊기지 않는가 (compare_text)
- 띄어쓰기 같은 자리의 HWP 원본 표기와 같은가
자동으로 정할 수 없는 행(HWP 가 없는 문서, 일부가 다른 행)은 그림대조_기록.csv 의 판정을 쓰고, 기록도 없으면 '사람 확인 필요'로 남긴다.
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_tables  # noqa: E402
import compare_text  # noqa: E402
import pdf_coverage  # noqa: E402
from compare_text import KEEP, nfc  # noqa: E402
from glyphs import plain  # noqa: E402

GLUED, SPACE, BREAK, MARK = range(4)      # 글자 앞의 사이: 붙음, 빈칸, 줄·칸 경계, 기호
FEW = 30                                  # PDF 글자가 이보다 적으면 글자 수로는 판정하지 않는다 (그림 쪽)
OLD_OPEN = re.compile(r"대기|미검증|추가 검사에서 확인|사람 확인 필요")      # 다시 판정할 예전 문구


class Result:
    """한 번의 파싱 결과와 그 대조 결과"""
    def __init__(self, root, parsed, hwp):
        self.text, self.tables, self.removed = {}, defaultdict(list), Counter()
        with open(parsed / "pages_clean.jsonl", encoding="utf-8") as f:
            for r in map(json.loads, f):
                self.text[(nfc(r["doc"]), r["page"])] = r["text"]
        with open(parsed / "tables.jsonl", encoding="utf-8") as f:
            for t in map(json.loads, f):
                self.tables[(nfc(t["doc"]), t["page"])].append(t)
        with open(parsed / "정제_삭제상세.csv", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                self.removed[(nfc(r["문서"]), int(r["쪽"]))] += 1
        self.rows = compare_tables.compare(hwp, compare_tables.load_tables(parsed / "tables.jsonl"))
        self.paras = compare_text.compare(hwp, compare_text.load_pages(parsed / "pages_clean.jsonl"))
        self.cover = pdf_coverage.coverage(root, parsed)

    def page_tables(self, doc, page):
        """그 쪽의 표: [(크기, 글이 있는 행 수, HWP 와 같은 행 수, 어긋난 곳 수)]"""
        info = self.rows.get(doc, {"tables": {}, "odd": []})
        odd = Counter(o["table"] for o in info["odd"])
        return [(f"{t['n_rows']}×{t['n_cols']}", *info["tables"].get(t["table_id"], [0, 0, 0])[1:3], odd[t["table_id"]])
                for t in self.tables.get((doc, page), [])]

    def page_text(self, doc, page):
        """(PDF 글자 수, 모자란 글자 수, 없는 줄 수, 이 쪽에서 끊기거나 빠진 HWP 문단들)"""
        n, lack, gone = self.cover[doc][page]
        return n, len(lack), len(gone), [o["para"] for o in self.paras.get(doc, {"odd": []})["odd"] if o["page"] == page]


def letters(text):
    """글자들, 글자마다 바로 앞의 사이, 원문, 글자마다 원문에서의 자리"""
    text = plain(nfc(text)).replace("<br>", "\n").replace("[표 안의 표]", " ").replace("■", " ")
    chars, gaps, at, gap = [], [], [], BREAK
    for i, ch in enumerate(text):
        if KEEP.match(ch):
            chars.append(ch)
            gaps.append(gap)
            at.append(i)
            gap = GLUED
        elif ch in "\n|":
            gap = max(gap, BREAK)
        else:
            gap = max(gap, SPACE) if ch.isspace() else MARK
    return "".join(chars), gaps, text, at


def spots(text, word):
    """word 의 글자들이 나오는 곳마다 (띄어쓰기 모양, 앞 10자, 뒤 10자, 원문). 모양에서 '/'는 줄·칸 경계, '·'는 기호"""
    chars, gaps, raw, where = text
    key, out = "".join(KEEP.findall(word)), []
    at = chars.find(key)
    while at >= 0:
        shape = key[0] + "".join(["", " ", "/", "·"][gaps[at + j]] + key[j] for j in range(1, len(key)))
        source = " ".join(re.sub(r"\s*(?:[|\n]\s*)+", " / ", raw[where[at]:where[at + len(key) - 1] + 1]).split())
        out.append((shape, chars[max(0, at - 10):at], chars[at + len(key):at + len(key) + 10], source))
        at = chars.find(key, at + 1)
    return out


def tidy(shape):
    """견줄 띄어쓰기: 줄이 바뀐 자리는 띄운 것으로, 기호는 없는 것으로 본다"""
    return shape.replace("/", " ").replace("·", "")


def same_place(paras, word, before, after):
    """HWP 문단에서 앞뒤 글이 가장 길게 같은 자리의 {모양: 원문}"""
    best, source = Counter(), {}
    for p in paras:
        for shape, a, b, raw in spots(p, word):
            x = next((i for i, (s, t) in enumerate(zip(reversed(a), reversed(before))) if s != t), min(len(a), len(before)))
            y = next((i for i, (s, t) in enumerate(zip(b, after)) if s != t), min(len(b), len(after)))
            shape = tidy(shape)
            score = 100 * ((x == len(a)) + (y == len(b))) + x + y
            if score >= best[shape]:
                best[shape], source[shape] = score, raw
    return {s: source[s] for s, v in best.items() if v == max(best.values())}


def two_parts(paras, word):
    """원본에서 두 문단으로 나뉘는 자리 (앞 문단의 끝, 뒤 문단의 처음)"""
    key = "".join(KEEP.findall(word))
    return next(((key[:i], key[i:]) for i in range(1, len(key))
                 if any(p[0].endswith(key[:i]) for p in paras) and any(p[0].startswith(key[i:]) for p in paras)), None)


def judge_spacing(word, doc, page, before, after, paras):
    """(AI판정, 원문근거, 재검증) 또는 None"""
    was, now = ([(s, raw, same_place(paras, word, a, b)) for s, a, b, raw in spots(letters(r.text.get((doc, page), "")), word)]
                for r in (before, after))
    if now and all(tidy(s) in h for s, _, h in now):
        s, raw, h = now[0]
        bad = next((r for s1, r, h1 in was if tidy(s1) not in h1), None)
        verdict = f"확정 — 수정 전 표기 '{bad}', 원본과 띄어쓰기가 다름" if bad else "오탐 — HWP 원본과 띄어쓰기가 같음"
        return verdict, f"HWP 원본 표기 '{h[tidy(s)]}'", f"통과 — 결과 표기 '{raw}', HWP 원본과 같음"
    parts = two_parts(paras, word)
    if not now and parts:
        return (f"확정 — 원본에서 서로 다른 칸이나 문단인 '{parts[0][-15:]} / {parts[1][:15]}'를 붙여 적었음",
                f"HWP 원본에 문단 두 개로 있음: '…{parts[0][-15:]}' / '{parts[1][:15]}…'", "통과 — 두 글이 나뉘어 나옴")
    if now and all("/" in s and all(tidy(x) in same_place(paras, x, "", "") for x in s.split("/") if x) for s, _, _ in now):
        raw = now[0][1]                      # 줄·칸 경계로 나뉜 조각마다 원본과 같다
        return "확정 — 원본에서 서로 다른 칸이나 문단의 글을 붙여 적었음", f"HWP 원본에 따로 있음: '{raw}'", f"통과 — '{raw}'로 나뉘어 나옴"
    return None


def judge_tables(kind, was, now, first, seen):
    if not now or any(not n or ok < n or odd for _, n, ok, odd in now):
        return None
    sizes = ", ".join(t[0] for t in now[:5]) + (f" 외 {len(now) - 5}개" if len(now) > 5 else "")
    n, bad = sum(t[1] for t in now), sum(t[1] - t[2] for t in was)
    if bad:
        fault = f"글이 있는 행 {sum(t[1] for t in was)}개 중 {bad}개가 HWP 원본과 다름"
    elif [t[0] for t in was] != [t[0] for t in now]:
        fault = ("이 쪽의 표가 없음" if not was else f"표 {len(now)}개 중 {len(now) - len(was)}개가 없음" if len(was) < len(now)
                 else f"표 모양이 다름({', '.join(t[0] for t in was)})")
    else:
        fault = ""
    if "역방향" in kind:
        verdict = "오탐 — 이 쪽에 표가 있고 HWP 원본에도 같은 표가 있음" + (f". 확인 중 수정 전 결과의 오류를 찾음: {fault}" if fault else "")
    else:
        verdict = f"확정 — 수정 전 결과에 {fault}" if fault else "오탐 — 수정 전 결과에도 표가 있고 HWP 원본과 같음"
    return (verdict, f"HWP 원본 표와 행 {n}개 대조. 첫 행: {first}",
            f"통과 — 표 {sizes}, 글이 있는 행 {n}개와 열이 HWP 원본과 같음" + (" (쪽 그림과도 대조)" if seen else ""))


def judge_text(was, now, first, removed, has_hwp):
    n, lack, gone, broken = now
    if n < FEW or lack or gone or broken:
        return None
    faults = [s for s in (f"글자 {was[1]}개가 모자람" if was[1] else "", f"줄 {was[2]}개가 없음" if was[2] else "",
                          f"문단 {len(was[3])}개가 끊김(예: '{was[3][0][:30]}')" if was[3] else "") if s]
    verdict = "확정 — 수정 전 결과에서 " + ", ".join(faults) if faults else f"오탐 — PDF 글자 {n:,}개와 줄이 모두 결과에 있음"
    note = f" (되풀이되는 머리말·꼬리말 {removed}줄은 지움)" if removed else ""
    return (verdict, f"PDF 첫 줄: '{first}'",
            f"통과 — PDF 글자 {n:,}개와 줄이 모두 있음{note}" + (", 이 쪽에서 끊긴 HWP 문단 없음" if has_hwp else "")
            + ". 어긋난 조각은 줄과 줄 사이에 걸친 것")


def main(root, old, new):
    hwp = compare_text.load_hwp(root)
    before, after = Result(root, old, hwp), Result(root, new, hwp)
    with open(root / "공유자료/doc_id_대조표.csv", encoding="utf-8-sig", newline="") as f:
        name = {int(r["doc_id"]): nfc(r["doc"]) for r in csv.DictReader(f)}
    with open(root / "공유자료/최종/그림대조_기록.csv", encoding="utf-8-sig", newline="") as f:
        seen = {(int(r["문서ID"]), int(r["PDF쪽"]), r["대상"]): r for r in csv.DictReader(f)}
    looked = {(no, page) for (no, page, _), r in seen.items() if r["방법"] == "쪽 그림"}
    sheet = root / "공유자료/최종/검수표_쪽단위.csv"
    with open(sheet, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    paras, count = {}, Counter()
    for r in rows:
        no, page, kind = int(r["문서ID"]), int(r["PDF쪽"]), r["검수유형"]
        doc = name[no]
        if doc not in paras:
            paras[doc] = [letters(p) for p in hwp[doc]["paras"]] if doc in hwp else []
        tables = after.tables.get((doc, page), [])
        if kind.startswith("표 구조"):
            target = "표"
            first = " | ".join(c[4].replace("\n", " ") for t in tables[:1] for c in compare_tables.cells_of(t["html"]) if c[0] == 0 and c[4].strip())[:80]
            found = judge_tables(kind, before.page_tables(doc, page), after.page_tables(doc, page), first, (no, page) in looked)
        elif kind.startswith("텍스트"):
            target = "글"
            first = next((s.strip(" |") for s in after.text[(doc, page)].split("\n") if s.strip(" |")), "")[:40]
            found = judge_text(before.page_text(doc, page), after.page_text(doc, page), first, after.removed[(doc, page)], doc in hwp)
        else:
            target = r["자동탐지결과"].split("토큰:")[1].strip()
            found = judge_spacing(target, doc, page, before, after, paras[doc]) if doc in hwp else None
        eye = seen.get((no, page, target))
        if eye and eye["AI판정"]:            # 쪽 그림을 보고 적은 판정이 먼저다
            found = eye["AI판정"], eye["원문근거"], eye["재검증"]
        if not found:
            found = "사람 확인 필요 — 자동 대조로 정하지 못함", "", "미확인"
        keep = r["AI판정"] and not OLD_OPEN.search(r["AI판정"])
        if not keep:
            r["AI판정"], r["원문근거"] = found[0], found[1] or r["원문근거"]
        r["원문근거"] = r["원문근거"] or found[1]
        r["수정후재검증결과"] = found[2]
        count[(kind, r["AI판정"].split(" — ")[0], r["수정후재검증결과"].split(" — ")[0])] += 1
    with open(sheet, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for k, v in sorted(count.items()):
        print(*k, v)
    print(f"{len(rows)}행 -> {sheet}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    base = Path(sys.argv[1])
    main(base, Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else base / "parsed")
