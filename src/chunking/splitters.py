"""원문 인덱스를 유지하는 재귀 분할. 구분자는 앞 조각에 포함한다."""
SEPARATORS = ("\n\n", "\n", "<br>", ". ", " ")


def recursive_spans(text, start, end, limit, separators=SEPARATORS):
    if limit < 1:
        raise ValueError("분할 공간 부족")
    if end - start <= limit:
        return [(start, end)] if end > start else []
    if not separators:
        return [(i, min(i + limit, end)) for i in range(start, end, limit)]
    sep, *rest = separators
    spans = []
    while start < end:
        pos = text.find(sep, start, end)
        stop = end if pos < 0 else pos + len(sep)
        for a, b in recursive_spans(text, start, stop, limit, rest):
            if spans and b - spans[-1][0] <= limit:
                spans[-1] = spans[-1][0], b
            else:
                spans.append((a, b))
        start = stop
    return spans


def cut(text, start, end, limit, recursive, original):
    if limit < 1:
        raise ValueError("머리말과 항목명을 제외한 공간 부족")
    if recursive:
        return recursive_spans(text, start, end, limit)
    return original(text, start, end, limit, even=True)
