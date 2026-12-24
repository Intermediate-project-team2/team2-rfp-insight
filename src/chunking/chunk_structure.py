"""구조 기반 청킹: 요구사항 1개 = 청크 1개, 그 밖의 본문은 제목 경계에서 끊고, 표는 되도록 쪼개지 않는다.

- 요구사항 표: '요구사항 번호' 행이 있는 표. 쪽을 넘어가면 이어 붙이고, 한 표에 여럿이면 번호마다 나눈다.
- 일반 표: 앞 쪽이 표로 끝나고 다음 쪽이 표로 시작하며 칸 수가 같고 앞 표의 머리 행이 되풀이되지 않으면 같은 표로 잇는다.
- 본문이 같아도 제목 경로나 요구사항 번호가 다르면 청크를 합치지 않는다(chunk_common.dedup).
- 모든 청크 앞에 '[문서번호 | 기관 | 사업명 | 제목 경로 | 요구사항 번호]' 머리를 붙인다. 길이 상한은 머리를 포함한다.
- 상한보다 긴 표·요구사항은 행 단위로 나누고 조각마다 머리 행(표 첫 행 / 요구사항 번호·명칭 행)을 반복한다.
  한 행이 상한보다 길면 그 행 안에서 자르고 앞쪽 칸(항목 이름)을 반복한다. 조각은 parent_id 로 묶는다.

사용: python -I -X utf8 src/chunking/chunk_structure.py <프로젝트 루트> [MAX=1000] [MAX_REQ=1800]
출력: data/processed/structure_chunks.jsonl
"""
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402
if __package__:
    from . import splitters, overlap
else:
    import splitters, overlap

CODE_ROW = re.compile(r"요구\s*사항\s*(고유\s*)?번호|고유\s*번호|요구\s*사항\s*ID")
# SFR-001, ECR - 009, SFR-포털-004, SFR-P03 …  (하이픈이 있는 것과 SFR001 꼴)
CODE = re.compile(r"(?<![A-Za-z])(?:[A-Z]{2,5}(?:\s?[-_]\s?[가-힣A-Z]{1,12})?\s?[-_]\s?[A-Z]?\d{1,4}|[A-Z]{3}\d{3})(?!\d)")
ROMAN = re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+[.\s]|^제\s*\d+\s*장")
NUM = re.compile(r"^\d{1,2}\.\s*\S")
ROMAN_ONLY = re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+$")
LATIN = re.compile(r"^(?:I{1,3}|IV|VI{0,3}|IX|X)\s*\.\s*\S|^(?:I{1,3}|IV|VI{0,3}|IX|X)\s+[가-힣]")     # 'IV. 제안요청', 'II 현황'
NUM_NODOT = re.compile(r"^\d{1,2}\s+[가-힣](?![^.。]*[다요음함]$)[^.。]*$")                           # '1 추진배경' (점 없는 번호)
NOT_TITLE = re.compile(r"^\d{1,2}\s*(?:년|월|일|명|개|건|원|점|회|인|부|쪽|장|항|호)(?![가-힣])")        # '20 년 월 일', '3 명'


def codes_in(line: str) -> list[str]:
    return [re.sub(r"\s", "", m.group(0)) for m in CODE.finditer(line)] if CODE_ROW.search(line) else []


def unit(kind: str, rows: list, path: list, codes: list = ()) -> dict:
    """rows = [(쪽, 시작, 끝, [표 ID])]. section 은 문단, 나머지는 표의 행."""
    return {"type": kind, "rows": rows, "path": list(path), "codes": list(codes)}


def segs_of(rows: list, sep: str) -> list:
    return [(sep, p, s, e) for p, s, e, _ in rows]


def split_requirements(pages: dict, rows: list, continued: bool = False) -> tuple[list, list[tuple[list, list]]]:
    """요구사항 표의 행을 번호마다 나눈다. 번호 행 바로 앞의 '분류' 행은 뒤 요구사항에 붙인다.
    continued 이면 첫 번호 앞의 행은 앞 쪽 요구사항의 나머지이므로 따로 돌려준다."""
    texts = [pages[p]["text"][s:e] for p, s, e, _ in rows]
    starts, codes, seen = [], [], None
    for i, line in enumerate(texts):
        found = codes_in(line)
        if found and found[0] != seen:
            before = i and "분류" in texts[i - 1][:30] and (not starts or i - 1 > starts[-1])
            starts.append(i - 1 if before else i)
            codes.append(found)
            seen = found[0]
    head = rows[:starts[0]] if continued else []
    if not continued:
        starts[0] = 0
    return head, [(rows[a:b], c) for a, b, c in zip(starts, starts[1:] + [len(rows)], codes)]


def first_cell(line: str) -> str:
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return cells[0] if cells else ""


RUNNING_HEAD = re.compile(r"페\s*이\s*지\s*:?\s*\d+\s*/\s*\d+")                 # 쪽마다 반복되는 머리글 표(문서번호·쪽 n/m)
FORM_TITLE = re.compile(r"^[가-힣\s()]{0,16}(서약서|위임장|확약서|동의서|각서|신청서|계획서)")      # 서식(별지)의 제목 칸으로 시작하는 표
HEADER_WORDS = {"구분", "항목", "단위업무", "업무내역", "내용", "비고", "번호", "명칭", "분류", "세부내용", "기능", "구성", "역할", "담당"}


SEQ_CODE = re.compile(r"([A-Z]{2,4})\s*-\s*(\d{2,4})")


def next_code(last: str, first: str) -> bool:
    """앞 쪽 마지막 행의 번호(예: QUR-001) 바로 다음 번호(QUR-002)가 이 쪽 첫 행에 있는가: 같은 목록이 쪽을 넘어 이어진 것."""
    a, b = SEQ_CODE.findall(last), SEQ_CODE.findall(first)
    return bool(a and b and a[-1][0] == b[0][0] and int(b[0][1]) - int(a[-1][1]) == 1)


def new_table_reason(pages: dict, tbl: dict, first: str, seen_first: set) -> str:
    """다음 쪽 표의 첫 행이 이어지는 행이 아니라 새 표(또는 새 요구사항)의 시작이면 그 이유(규칙 이름), 이어지는 행이면 빈 문자열.
    먼저 '앞 쪽 마지막 행의 첫 칸과 같다'(같은 항목의 다음 행)면 이어지는 것으로 본다. 아니면 다음 중 하나라도 있으면 새 표의 시작이다.
    ① 앞에서 이미 나온 표의 첫 행(머리 행)이 되풀이되거나, 첫 행의 글 칸 둘 이상이 이미 머리 행에 나온 글임
    ② 첫 칸이 앞 표 첫 행의 첫 칸과 같거나 이 표의 앞선 행의 첫 칸으로 이미 나옴(새 기록), 또는 둘 다 요구사항 번호 모양
    ③ 첫 행의 어느 칸이 로마 숫자 제목 모양(앞 쪽 마지막 행에 로마 숫자 칸이 없을 때만)
    ④ 요구사항 번호 모양 칸이 같은 행에 되풀이됨, 첫 칸이 '요구사항…'으로 시작함, '[표 안의 표]' 자리표시."""
    rows = tbl["rows"][1:] if tbl.get("lead") else tbl["rows"]   # 표 위 안내 줄(단위·부가세)은 머리 행이 아니다
    p, s, e, _ = rows[0]
    row0 = pages[p]["text"][s:e]
    lp, ls, le, _ = tbl["rows"][-1]
    last = pages[lp]["text"][ls:le]
    cell, cell0 = first_cell(first), first_cell(row0)
    cells = [c.strip() for c in first.strip().strip("|").split("|") if c.strip()]
    squeeze = lambda t: "".join(t.split())
    if next_code(last, first):
        return ""                                                    # 번호가 하나 이어서 늘어남: 같은 표
    if RUNNING_HEAD.search(first) or FORM_TITLE.match(cell):
        return "쪽 머리글·서식 제목"                                  # 앞 쪽 표의 이어진 행이 아니다
    if len(cells) >= 2 and all(squeeze(c) in HEADER_WORDS for c in cells):
        return "낱말만 있는 머리 행"                                  # 새 표의 머리 행
    if "|".join(squeeze(c) for c in first.strip().strip("|").split("|")) in seen_first:
        return "머리 행 되풀이"
    if len(squeeze(cell)) >= 2 and squeeze(cell) == squeeze(first_cell(last)):
        # 한 행짜리 표(이름 칸+내용 칸)가 쪽마다 같은 이름 칸으로 시작하면 이어진 행이 아니라 새 표
        return "한 행 표의 같은 이름 칸" if len(rows) == 1 and squeeze(cell) == squeeze(cell0) else ""
    heads = {c for f in seen_first for c in f.split("|") if c}
    earlier = {squeeze(first_cell(pages[q]["text"][a:b])) for q, a, b, _ in rows[1:]}
    key = squeeze(cell)
    last_roman = any(ROMAN.match(c.strip()) or LATIN.match(c.strip()) or ROMAN_ONLY.match(c.strip())
                     for c in last.strip().strip("|").split("|") if c.strip())
    codes = [c for c in cells if CODE.fullmatch(c)]
    checks = [
        ("머리 행 글 칸 겹침", len(cells) >= 2 and (hit := sum(squeeze(c) in heads for c in cells)) >= 2 and hit * 2 >= len(cells)),
        ("첫 칸이 앞 표 첫 칸과 같음", len(cell) >= 2 and cell == cell0),
        ("첫 칸이 앞선 행에 이미 나옴", len(key) >= 3 and key in earlier and re.search(r"[가-힣]", key) is not None),
        ("요구사항 번호 두 표 모두 첫 칸", bool(CODE.fullmatch(cell) and CODE.fullmatch(cell0))),
        ("로마 숫자 제목 칸", not last_roman and any(ROMAN.match(c) or LATIN.match(c) or ROMAN_ONLY.match(c) for c in cells)),
        ("같은 행에 요구사항 번호 되풀이", len(codes) >= 2 and len(set(codes)) < len(codes)),
        ("첫 칸이 요구사항…", bool(re.match(r"^요구\s*사항", cell) and squeeze(cell) != "요구사항")),   # 이름 칸이 그냥 '요구사항'이면 앞 쪽에서 이어진 칸일 수 있다
        ("표 안의 표 자리표시", "[표 안의 표]" in first),
    ]
    return next((name for name, hit_ in checks if hit_), "")


def new_table_start(pages: dict, tbl: dict, first: str, seen_first: set) -> bool:
    return bool(new_table_reason(pages, tbl, first, seen_first))


def last_row(pages: dict, u: dict) -> str:
    p, s, e, _ = u["rows"][-1]
    return pages[p]["text"][s:e]


BOUNDARY_LOG: list[dict] = []          # 쪽을 넘는 일반 표 경계마다 판정(이음·분리)과 이유를 쌓는다. 실행기가 파일로 쓴다
OVERRIDE_FILE = Path(__file__).resolve().parents[2] / "docs" / "chunking" / "boundary_overrides.csv"


def find_override_file(explicit: Path | None = None) -> Path | None:
    """검수 판정 파일. 명시한 경로가 있으면 그 파일만 쓰고(없으면 FileNotFoundError), 없으면 저장소의 docs/chunking/ 파일을 쓴다. 둘 다 없으면 None.

    데이터 폴더의 data/processed/boundary_overrides.csv 는 기록용 사본이라 읽지 않는다."""
    if explicit:
        pth = Path(explicit).expanduser().resolve()
        if not pth.is_file():
            raise FileNotFoundError(f"지정한 판정 파일이 없음: {pth.name}")
        return pth
    return OVERRIDE_FILE if OVERRIDE_FILE.is_file() else None


def load_overrides(path: Path = OVERRIDE_FILE) -> dict:
    """검수로 확정한 경계 판정. 열: doc_id, next_page, decision(join|split), input_sha256, reason. 파일이 없으면 비어 있다(기본)."""
    import csv
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {(r["doc_id"], int(r["next_page"])): r for r in csv.DictReader(f)}


OVERRIDES = load_overrides()


def boundary_hash(pages: dict, tbl: dict, first: str) -> str:
    """검수한 두 행(앞 표 마지막 행, 다음 쪽 첫 행)의 글이 바뀌면 달라지는 값. 입력 판본이 바뀐 판정을 걸러낸다."""
    import hashlib
    return hashlib.sha256((last_row(pages, tbl) + "\n" + first).encode("utf-8")).hexdigest()[:16]


def decide_table_boundary(pages: dict, tbl: dict, first: str, seen_first: set, page: int, doc_id: str) -> str:
    """쪽을 넘는 표 경계의 판정: 'join'(이음) 또는 'split'(분리). 근거는 BOUNDARY_LOG 에 남긴다.
    ① 검수 판정(boundary_overrides.csv)이 있고 입력 해시가 같으면 그대로 따른다 ② 해시가 다르면 무시하고 재검수 대상으로 적는다
    ③ 없으면 자동 규칙: 칸 수가 다르면 분리, 새 표 시작 신호가 있으면 분리, 아니면 이음."""
    same_cols = first.count("|") == last_row(pages, tbl).count("|")
    reason = new_table_reason(pages, tbl, first, seen_first) if same_cols else ""
    auto = "join" if same_cols and not reason else "split"
    why = auto_why = "칸 수 다름" if not same_cols else (reason or "새 표 신호 없음")      # auto_why = 규칙이 판정한 이유(검수 판정이 덮어써도 남는다)
    digest = boundary_hash(pages, tbl, first)
    decision, source = auto, "자동"
    ov = OVERRIDES.get((doc_id, page))
    if ov:
        if ov["input_sha256"] == digest:
            decision, source, why = ov["decision"], "검수", ov.get("reason", "")
        else:
            source = "재검수 필요(입력 바뀜)"
    BOUNDARY_LOG.append({"doc_id": doc_id, "next_page": page, "auto": auto, "decision": decision,
                         "source": source, "reason": why, "auto_reason": auto_why, "input_sha256": digest})
    return decision


UNIT_NOTE = re.compile(r"단위\s*[:：]|\(\s*단위|VAT|부가가치세|부가세")


def collect(pages: dict, doc_id: str = "") -> list[dict]:
    """문서를 읽는 순서대로 덩어리(문단 묶음, 표, 요구사항)로 만든다."""
    units, path, section = [], [], []
    req, open_page = None, None          # 쪽 끝까지 이어진 요구사항 표와 그 쪽
    tbl, tbl_page = None, None           # 쪽 끝까지 이어진 일반 표와 그 쪽
    seen_first = set()                   # 지금까지 나온 표의 첫 행(공백 뺀 글자): 머리 행이 다시 나오는지 보려고
    def flush():
        if section:
            units.append(unit("section", list(section), path))
            section.clear()

    for p, page in pages.items():
        text = page["text"]
        blocks = C.blocks_of(text)
        ids = C.table_ids(page, blocks)
        note = None                      # 표 바로 위에 따로 적힌 짧은 '(단위: …)'·'VAT 포함' 줄: 그 표와 같은 덩어리에 넣는다
        for i, (kind, lines) in enumerate(blocks):
            if kind == "table":
                rows = [(p, s, e, ids.get(i, [])) for s, e in lines]
                first = text[lines[0][0]:lines[0][1]]
                lead, note = note, None
                # 앞 쪽 끝까지 이어진 요구사항 표의 나머지인가. 병합 칸 때문에 쪽마다 칸 수가 달라서 칸 수는 보지 않는다
                continued = req is not None and i == 0 and open_page == p - 1 and "요구사항 분류" not in first
                if any(codes_in(text[s:e]) for s, e in lines):
                    flush()
                    head, parts = split_requirements(pages, rows, continued)
                    if head:
                        req["rows"] += head
                    for part, codes in parts:
                        req = unit("requirement", part, path, codes)
                        units.append(req)
                    tbl = None
                elif continued:
                    req["rows"] += rows                     # 쪽을 넘어간 요구사항 표의 나머지
                elif (tbl is not None and i == 0 and tbl_page == p - 1
                      and decide_table_boundary(pages, tbl, first, seen_first, p, doc_id) == "join"):
                    tbl["rows"] += rows                     # 쪽을 넘어간 일반 표: 칸 수가 같고 새 표의 시작처럼 보이지 않으면 같은 표로 본다
                else:
                    flush()
                    tbl = unit("table", ([lead] if lead else []) + rows, path)
                    tbl["lead"] = bool(lead)
                    units.append(tbl)
                    req = None
                seen_first.add("|".join("".join(c.split()) for c in first.strip().strip("|").split("|")))
                if i == len(blocks) - 1:
                    open_page = tbl_page = p
                continue
            req = tbl = None
            note = None
            head = text[lines[0][0]:lines[0][1]].strip()
            top = ROMAN.match(head) or LATIN.match(head)
            sub = NUM.match(head) or (len(head) < 30 and NUM_NODOT.match(head) and not NOT_TITLE.match(head))
            if len(head) < 50 and "…" not in head and (top or sub):
                flush()
                path[:] = path[:0 if top else 1] + [head]
            last = text[lines[-1][0]:lines[-1][1]].strip()
            if (i + 1 < len(blocks) and blocks[i + 1][0] == "table" and len(last) <= 60 and UNIT_NOTE.search(last)
                    and not any(codes_in(text[a:b]) for a, b in blocks[i + 1][1])):
                note = (p, lines[-1][0], lines[-1][1], [])
                lines = lines[:-1]
                if not lines:
                    continue
            section.append((p, lines[0][0], lines[-1][1], []))
    flush()
    return units


SMALL = 200                                             # 본문이 이보다 짧은 꼬리 조각은 앞 조각과 길이를 맞춘다


def balanced(weights: list, cap: int, groups: int) -> list:
    """weights 를 순서를 지킨 채 groups 개의 묶음으로 나눈다. 묶음 합은 cap 이하, 묶음 합이 고르도록(평균과의 차이 제곱합 최소) 동적 계획법으로 고른다.
    불가능하면 None. 돌려주는 값: 각 묶음의 (시작, 끝) 위치."""
    n = len(weights)
    pre = [0]
    for w in weights:
        pre.append(pre[-1] + w)
    target = pre[-1] / groups
    INF = float("inf")
    cost = [[INF] * (n + 1) for _ in range(groups + 1)]
    back = [[0] * (n + 1) for _ in range(groups + 1)]
    cost[0][0] = 0
    for k in range(1, groups + 1):
        for i in range(k, n + 1):
            for j in range(k - 1, i):
                size = pre[i] - pre[j]
                if size > cap or cost[k - 1][j] == INF:
                    continue
                c = cost[k - 1][j] + (size - target) ** 2
                if c < cost[k][i]:
                    cost[k][i], back[k][i] = c, j
    if cost[groups][n] == INF:
        return None
    out, i = [], n
    for k in range(groups, 0, -1):
        j = back[k][i]
        out.append((j, i))
        i = j
    return out[::-1]


def split_table(pages: dict, rows: list, limit: int, keep_n: list[int], *, recursive=False, target=0, excluded=None) -> list[tuple[list, list]]:
    """표를 limit 이하 조각으로 나눈다. keep_n 번째 행을 조각마다 반복한다. -> [(span, 표 ID)]"""
    keep = [rows[i] for i in keep_n]
    while keep and sum(r[2] - r[1] + 1 for r in keep) > limit // 3:
        keep.pop()
    room = limit - sum(r[2] - r[1] + 1 for r in keep)
    kept = {(r[0], r[1]) for r in keep}
    head, head_ids = segs_of(keep, "\n"), {t for r in keep for t in r[3]}
    if excluded is not None:
        excluded.update(seg[1:] for seg in head)
    parts, cur, used = [], [], 0                             # parts 의 원소: ("rows", 행 목록) 또는 ("done", 완성 조각)

    def emit():
        nonlocal cur, used
        if cur:
            parts.append(("rows", cur))
        cur, used = [], 0

    packing_room = room - min(target, room // 2)
    for r in rows:
        p, s, e, ids = r
        if (p, s) in kept:
            continue
        if e - s + 1 > room:                                    # 한 행이 너무 길다
            emit()
            text = pages[p]["text"]
            cells = [s + m.start() for m in re.finditer(r"\|", text[s:e])]
            widest = max(zip(cells, cells[1:]), key=lambda c: c[1] - c[0], default=(s, s))[0] + 1
            label = widest if 1 < widest - s <= limit // 4 else s   # [s, label) = 앞쪽 칸(항목 이름)
            start = label
            while start < e and text[start].isspace():
                start += 1
            if excluded is not None and label > s:
                excluded.add((p, s, label))
            cap = room - (label - s) - 2
            reserve = min(target, max(0, cap // 2))
            previous_end = start
            for a, b in splitters.cut(text, start, e, cap - reserve, recursive, C.cut_span):
                a = max(start, previous_end - reserve) if reserve else a
                a = max(a, b - cap)
                previous_end = b
                extra = [("\n", p, s, label), (" ", p, a, b)] if label > s else [("\n", p, a, b)]
                parts.append(("done", (head + extra, sorted(head_ids | set(ids)))))
            continue
        if used + e - s + 1 > packing_room:
            emit()
        cur.append(r)
        used += e - s + 1
    emit()
    # 이어진 행 묶음(긴 행 조각으로 끊기지 않은 구간)마다 같은 조각 수 안에서 길이가 고르게 되도록 다시 나눈다
    k = 0
    while k < len(parts):
        if parts[k][0] != "rows":
            k += 1
            continue
        end = k
        while end < len(parts) and parts[end][0] == "rows":
            end += 1
        run = [r for _, grp in parts[k:end] for r in grp]
        if end - k >= 2 and len(run) > end - k:
            cuts = balanced([r[2] - r[1] + 1 for r in run], packing_room, end - k)
            if cuts:
                parts[k:end] = [("rows", run[x:y]) for x, y in cuts]
        k = end
    out = []
    for kind, item in parts:
        if kind == "done":
            out.append(item)
        else:
            rows_in = sorted(keep + item, key=lambda r: (r[0], r[1]))        # 원문 순서 (첫 조각에서 분류 행이 번호 행 뒤로 밀리지 않게)
            out.append((segs_of(rows_in, "\n"), sorted({t for r in rows_in for t in r[3]})))
    if not out:                                                 # 반복할 행만 있는 표
        out.append((segs_of(rows, "\n"), sorted({t for r in rows for t in r[3]})))
    return overlap.prepend(out, target, limit, C.size, rows=rows, headers=head)


def split_section(pages: dict, rows: list, limit: int, *, recursive=False, target=0) -> list[tuple[list, list]]:
    cap = limit
    if C.size(segs_of(rows, "\n\n")) > limit:
        limit -= min(target, limit // 2)
    atoms = [(p, a, b) for p, s, e, _ in rows
             for a, b in splitters.cut(pages[p]["text"], s, e, limit, recursive, C.cut_span)]
    parts, cur = [], []
    for p, a, b in atoms:                                       # 먼저 앞에서부터 채워 조각 수를 정한다
        if cur and C.size(cur) + 2 + b - a > limit:
            parts.append(cur)
            cur = []
        cur.append(("\n\n", p, a, b))
    if cur:
        parts.append(cur)
    if len(parts) >= 2 and len(atoms) > len(parts):             # 같은 조각 수 안에서 길이가 고르게 되도록 다시 나눈다
        cuts = balanced([b - a + 2 for _, a, b in atoms], limit + 2, len(parts))
        if cuts:
            parts = [[("\n\n", p, a, b) for p, a, b in atoms[x:y]] for x, y in cuts]
    return overlap.prepend([(x, []) for x in parts], target, cap, C.size)


def header(info: dict, path: list, codes: list) -> str:
    head = f"[{info['doc_id']} | {info['org'][:30]} | {info['biz'].strip()[:60]} | {' > '.join(path)[:60] or '-'}"
    if codes:
        head += " | " + ", ".join(codes[:3])
    return head.replace("\n", " ") + "]"


def attach_small(info: dict, pieces: list, mx: int, mx_req: int, small: int = 200) -> list:
    """제목·도입 문장처럼 본문이 짧은 조각은 뒤(안 되면 앞) 청크에 붙인다. 붙인 뒤에도 상한을 지킨다."""
    def join(first: dict, second: dict, host: dict) -> dict | None:
        cap = mx_req if host["type"] == "requirement" else mx
        length = len(header(info, host["path"], host["codes"])) + 1 + C.size(first["segs"]) + 2 + C.size(second["segs"])
        if length > cap:
            return None
        kind = host["type"] if host["type"] == "requirement" or first["type"] == second["type"] else "mixed"
        return {**host, "type": kind, "tids": sorted({*first["tids"], *second["tids"]}),
                "segs": first["segs"] + [("\n\n", *second["segs"][0][1:])] + second["segs"][1:]}

    out, i = [], 0
    pieces = list(pieces)
    while i < len(pieces):
        x = pieces[i]
        if x["type"] != "requirement" and not x["part"] and C.size(x["segs"]) < small:
            if i + 1 < len(pieces) and (joined := join(x, pieces[i + 1], pieces[i + 1])):
                pieces[i + 1] = joined
                i += 1
                continue
            if out and (joined := join(out[-1], x, out[-1])):
                out[-1] = joined
                i += 1
                continue
        out.append(x)
        i += 1
    return out


def chunk_doc(info: dict, pages: dict, mx: int = 1000, mx_req: int = 1800, *, recursive=False, overlap_percent=0, audit=None) -> list:
    pieces = []
    number = Counter()
    for u in collect(pages, info["doc_id"]):
        req = u["type"] == "requirement"
        limit = (mx_req if req else mx) - len(header(info, u["path"], u["codes"])) - 1
        if limit < 1:
            raise ValueError("필수 헤더가 상한을 초과합니다")
        target = (mx_req if req else mx) * overlap_percent // 100
        excluded = set()
        rows = u["rows"]
        if u["type"] == "section":
            parts = split_section(pages, rows, limit, recursive=recursive, target=target)
        else:
            segs = segs_of(rows, "\n")
            if C.size(segs) <= limit:
                parts = [(segs, sorted({t for r in rows for t in r[3]}))]
            else:
                keep = [0, 1] if u.get("lead") else [0]
                if req:
                    texts = [pages[p]["text"][s:e] for p, s, e, _ in rows]
                    keep = [next(i for i, t in enumerate(texts) if codes_in(t))]
                    keep += [i for i, t in enumerate(texts[:6]) if re.search(r"명\s*칭|요구사항\s*명", t) and i not in keep][:1]
                    keep.sort()
                parts = split_table(pages, rows, limit, keep, recursive=req and recursive,
                                    target=target, excluded=excluded)
        parent = None
        if req:
            number[u["codes"][0]] += 1
            n = number[u["codes"][0]]
            parent = f"{info['doc_id']}:{u['codes'][0]}" + (f"~{n}" if n > 1 else "")
        elif len(parts) > 1:                                    # 나뉜 표·본문 조각은 모두 부모 ID 로 묶는다
            kind = "표" if u["type"] == "table" else "본문"
            number[kind] += 1
            parent = f"{info['doc_id']}:{kind}{number[kind]:04d}"
        if audit is not None and parent:
            audit[parent] = dict(target=target, actual=list(overlap.measured(parts, excluded)))
        many = len(parts) if len(parts) > 1 else None
        for k, (segs, tids) in enumerate(parts):
            pieces.append({"type": u["type"], "segs": segs, "tids": tids, "path": u["path"], "codes": u["codes"],
                           "parent": parent, "part": k + 1 if many else None, "n_parts": many})

    # 같은 큰 제목 아래 붙어 있는 작은 본문·표는 상한 안에서 합친다 (요구사항과 나뉜 표 조각은 그대로)
    merged = []
    for x in pieces:
        m = merged[-1] if merged else None
        if (m and "requirement" not in (m["type"], x["type"]) and not x["part"] and not m["part"]
                and m["path"][:1] == x["path"][:1]
                and len(header(info, m["path"], [])) + 1 + C.size(m["segs"]) + 2 + C.size(x["segs"]) <= mx):
            m["segs"] = m["segs"] + [("\n\n", *x["segs"][0][1:])] + x["segs"][1:]
            m["tids"] = sorted({*m["tids"], *x["tids"]})
            if x["type"] != m["type"]:
                m["type"] = "mixed"
            continue
        merged.append(dict(x))

    merged = attach_small(info, merged, mx, mx_req)

    out = []
    for x in merged:
        body = C.render(pages, x["segs"])
        text = header(info, x["path"], x["codes"]) + "\n" + body
        out.append((body, C.record(info, pages, x["segs"], {
            "chunk_type": x["type"], "heading_path": x["path"], "req_codes": x["codes"], "parent_id": x["parent"],
            "part": x["part"], "n_parts": x["n_parts"], "table_ids": x["tids"],
            "text": text, "n_chars": len(text), "method": "structure_v2"})))
    chunks = C.dedup(out)
    for i, c in enumerate(chunks):
        c["chunk_id"] = f"{info['doc_id']}#{i:04d}"
    return chunks


def main(root: Path, mx: int = 1000, mx_req: int = 1800, require_overrides: bool = True, override_file: Path | None = None) -> Path:
    """기본은 판정 파일이 필수: 못 찾으면 FileNotFoundError(판정 없이 다른 청크가 조용히 만들어지는 것을 막는다). 판정 없는 실험 실행은 require_overrides=False 를 명시할 때만."""
    path = root / "data" / "processed" / "structure_chunks.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    BOUNDARY_LOG.clear()
    OVERRIDES.clear()
    found = find_override_file(override_file)
    if found is None and require_overrides:
        raise FileNotFoundError("boundary_overrides.csv 를 찾지 못함: docs/chunking/ 확인(다른 파일을 쓰려면 RFP_OVERRIDE_FILE)")
    OVERRIDES.update(load_overrides(found) if found else {})
    print("검수 판정 파일:", found.name if found else "없음", "| 판정", len(OVERRIDES), "건")
    chunks = [c for info, pages in C.load(root) for c in chunk_doc(info, pages, mx, mx_req)]
    print(C.write(path, chunks), "| 유형", dict(Counter(c["chunk_type"] for c in chunks)))
    import csv
    log = root / "data" / "processed" / "chunk_table_boundary_log.csv"
    with open(log, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["doc_id", "next_page", "auto", "decision", "source", "reason", "auto_reason", "input_sha256"])
        w.writeheader()
        w.writerows(BOUNDARY_LOG)
    print("표 경계 판정", len(BOUNDARY_LOG), dict(Counter((r["decision"], r["source"]) for r in BOUNDARY_LOG)))
    return path


if __name__ == "__main__":
    a = sys.argv
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from src.config import load_override_file  # noqa: E402  (설정은 진입점에서만 읽는다)

    main(Path(a[1]), *map(int, a[2:4]), override_file=load_override_file())
