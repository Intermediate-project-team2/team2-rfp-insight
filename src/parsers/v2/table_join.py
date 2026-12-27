"""PDF 에서 쪽을 넘어가며 잘린 표를 한 표로 잇는다. 같은 모양이 되풀이되는 표(요구사항 표 등. 아래에서는 '반복 표')는 하나씩 나눈다."""
import re
from collections import Counter

from .text import squash

MIN_REPEAT = 3          # 같은 모양이 이만큼 나오면 '반복 표'로 본다


def first_labels(rows, n=2):
    labels = [squash(r[0]) for r in rows[:n]]
    ok = (len(labels) == n and len(set(labels)) == n and 2 <= len(rows[0]) <= 6
          and all(0 < len(l) <= 20 and not re.fullmatch(r"[\W\d]+", l) for l in labels))
    return tuple(labels) if ok else None


def find_forms(blocks):
    """첫 열의 첫 두 항목명이 같은 표가 여러 번 나오면 그 문서의 반복 표로 본다.
    반환: {반복 표의 첫 두 항목명: 그 표에 나오는 나머지 항목명}"""
    groups = {}
    for b in blocks:
        if b["type"] == "table" and (k := first_labels(b["rows"])):
            groups.setdefault(k, []).append(b["rows"])
    forms = {}
    for k, tables in sorted(groups.items(), key=lambda x: -len(x[1])):
        if len(tables) < MIN_REPEAT:
            continue
        # 항목|값 구조인지 확인한다. 머리글 행과 여러 값 열이 있는 통계표는 반복 표가 아니다.
        filled = [[sum(bool(c.strip()) for c in r) for r in rows] for rows in tables]
        first = Counter(row[0] for row in filled).most_common(1)[0][0]
        counts = [n for row in filled for n in row]
        if first not in (2, 4) or sum(n in (1, 2, 4) for n in counts) < len(counts) * 0.6:
            continue
        if len({squash("".join(rows[0][1:])) for rows in tables} | {squash("".join(rows[1][1:])) for rows in tables}) <= 2:
            continue                    # 표마다 값이 같으면 값이 아니라 머리글이다
        # 더 흔한 반복 표의 중간부터 시작하는 표는 쪽 넘김으로 잘린 조각이다.
        if any(k[1] in inner and any(k[0] in l for l in inner) for inner in forms.values()):
            continue
        seen = Counter(l for rows in tables for l in {squash(r[0]) for r in rows[1:]} if l)
        inner = {l for l, n in seen.items() if n >= max(2, len(tables) * 0.3)}
        if inner - {k[1]}:              # 항목이 셋 이상이고 되풀이돼야 반복 표
            forms[k] = inner
    return forms


def same_row(a, b):
    return [squash(x) for x in a] == [squash(x) for x in b]


def box_to_text(blocks, forms):
    """한 행짜리 표는 글상자로 보고 글로 바꾼다. 단, 앞쪽 끝의 표에서 이어지는 행은 표로 둔다."""
    out = []
    for i, b in enumerate(blocks):
        prev, after = out[-1] if out else None, blocks[i + 1] if i + 1 < len(blocks) else None
        if (b["type"] == "table" and after and after["type"] == "table" and after["pages"][0] == b["pages"][0] + 1
                and squash(b["rows"][0][0]) in {k[0] for k in forms}):
            out.append(b)               # 반복 표의 첫 행만 쪽 끝에 남은 경우
            continue
        goes_on = (prev and prev["type"] == b["type"] == "table" and b["pages"][0] == prev["pages"][-1] + 1
                   and (len(b["rows"][0]) == len(prev["rows"][-1])
                        or any(squash(b["rows"][0][0]) in inner for inner in forms.values())))
        if b["type"] == "table" and not goes_on and sum(any(r) for r in b["rows"]) <= 1:
            text = " ".join(c for r in b["rows"] for c in r if c)
            out += [{"type": "text", "pages": b["pages"], "text": l.strip()} for l in text.split("\n") if l.strip()]
        else:
            out.append(b)
    return out


def split_forms(blocks, forms):
    """한 표에 반복 표가 여러 번 이어져 있으면 첫 항목명이 나올 때마다 나눈다."""
    out = []
    for b in blocks:
        labels = [squash(r[0]) for r in b["rows"]] if b["type"] == "table" else []
        key = next((k for k, inner in forms.items() if len(set(labels) & (inner | set(k))) >= 2), None)
        if key is None:
            out.append(b)
            continue
        known, start = forms[key] | set(key), 0
        for i, label in enumerate(labels):
            if label == key[0] and set(labels[start:i]) & known:
                out.append(dict(b, rows=b["rows"][start:i])); start = i
        out.append(dict(b, rows=b["rows"][start:]))
    return out


def join_tables(blocks, forms):
    """앞쪽 마지막 블록과 다음 쪽 첫 블록이 모두 표이고 열 수가 같으면 한 표로 잇는다."""
    out, repeated = [], []
    for b in blocks:
        if b["type"] != "table":
            out.append(b)
            continue
        prev = out[-1] if out else None
        key = first_labels(b["rows"])
        joins = False
        if prev and prev["type"] == "table" and b["pages"][0] == prev["pages"][-1] + 1 and key not in forms:
            head = squash(b["rows"][0][0])
            if prev["form"]:
                # 이미 나온 항목명이 다시 나오면 이어지는 표가 아니라 새 항목이다.
                inner = forms[prev["form"]]
                seen = {squash(r[0]) for r in prev["rows"]}
                joins = not (head in inner and head in seen) and (
                    len(b["rows"][0]) == len(prev["rows"][-1]) or any(head and head in l for l in inner))
                if not joins and head in inner:
                    key = prev["form"]
            else:
                joins = len(b["rows"][0]) == len(prev["rows"][-1])
        if joins:
            again = same_row(b["rows"][0], prev["rows"][0])      # 다음 쪽에 되풀이된 머리글 행은 뺀다
            rows = b["rows"][1:] if again else b["rows"]
            if again:
                repeated.append(b["rows"][0])
            filled = [i for i, cell in enumerate(rows[0]) if cell] if rows else []
            last = prev["rows"][-1]
            if (len(filled) == 1 and filled[0] > 0 and len(rows[0]) == len(last) and last[filled[0]]
                    and (len(last) == 2 or sum(map(bool, last)) > 1)):
                # 첫 열이 비고 한 칸에만 글이 있으면 앞쪽에서 잘린 칸의 나머지다
                i = filled[0]
                prev["rows"] = prev["rows"][:-1] + [last[:i] + [last[i] + "\n" + rows[0][i]] + last[i + 1:]]
                rows = rows[1:]
            prev["grid"] = prev["grid"] + b["grid"][1 if again else 0 :] if prev["grid"] and b["grid"] else None
            prev["breaks"].append(len(prev["rows"]))
            prev["rows"] = prev["rows"] + rows
            prev["pages"].append(b["pages"][0])
        else:
            if key not in forms:            # 첫 항목 없이 시작해도 항목명이 둘 이상 겹치면 같은 반복 표
                labels = {squash(r[0]) for r in b["rows"]}
                key = next((k for k, inner in forms.items() if len(labels & (inner | set(k))) >= 2
                            or (len(b["rows"]) == 1 and k[0] in labels)), None)
            out.append({"type": "table", "pages": [b["pages"][0]], "rows": b["rows"], "breaks": [],
                        "form": key if key in forms else None, "grid": b.get("grid")})
    return out, repeated
