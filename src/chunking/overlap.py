"""같은 구조 단위 안에서만 앞 조각의 원문을 재사용한다."""


def prepend(parts, target, limit, size, *, rows=None, headers=()):
    if not target:
        return parts
    row_ids = {(p, s, e): ids for p, s, e, ids in rows or []}
    out = []
    for i, (current, ids) in enumerate(parts):
        extra = []
        tids = set(ids)
        remaining = target
        if i:
            for seg in reversed(parts[i-1][0]):
                sep, p, a, b = seg
                if seg in headers:
                    continue
                first = (extra or current)[0]
                contiguous = not extra and rows is None and p == first[1] and b == first[2]
                gap = 0 if contiguous else len(first[0])
                room = min(remaining, limit - size(extra + current) - gap)
                if room <= 0:
                    break
                if rows is not None:
                    # 긴 행 내부의 겹침은 cut 단계에서 처리한다.
                    if (p, a, b) not in row_ids or b - a > room:
                        break
                    tids.update(row_ids[p, a, b])
                start = max(a, b - room)
                if contiguous:
                    current = [(sep, p, start, first[3]), *current[1:]]
                else:
                    extra.insert(0, (sep, p, start, b))
                remaining -= b - start
                if start > a:
                    break
        combined = extra + current
        if extra and rows is not None:
            combined.sort(key=lambda span: span[1:3])
        out.append((combined, sorted(tids)))
    return out


def measured(parts, excluded):
    """반복 머리 행과 긴 행의 항목명은 겹침에서 제외한다."""
    prev = []
    for segments, _ in parts:
        body = [s for s in segments if s[1:] not in excluded]
        yield sum(max(0, min(b, d) - max(a, c))
                  for _, p, a, b in body for _, q, c, d in prev if p == q)
        prev = body
