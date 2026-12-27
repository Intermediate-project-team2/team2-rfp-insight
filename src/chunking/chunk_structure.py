"""구조 기반 청킹: 요구사항 1개 = 청크 1개, 그 밖의 본문은 제목 경계에서 끊고, 표는 되도록 쪼개지 않는다.

- 요구사항 표: '요구사항 번호' 행이 있는 표. 쪽을 넘어가면 이어 붙이고, 한 표에 여럿이면 번호마다 나눈다.
- 일반 표: 앞 쪽이 표로 끝나고 다음 쪽이 표로 시작하며 칸 수가 같고 앞 표의 머리 행이 되풀이되지 않으면 같은 표로 잇는다.
- 본문이 같아도 제목 경로나 요구사항 번호가 다르면 청크를 합치지 않는다(chunk_common.dedup).
- 모든 청크 앞에 '[문서번호 | 기관 | 사업명 | 제목 경로 | 요구사항 번호]' 머리를 붙인다. 길이 상한은 머리를 포함한다.
- 상한보다 긴 표·요구사항은 행 단위로 나누고 조각마다 머리 행(표 첫 행 / 요구사항 번호·명칭 행)을 반복한다.
  한 행이 상한보다 길면 그 행 안에서 자르고 앞쪽 칸(항목 이름)을 반복한다. 조각은 parent_id 로 묶는다.

사용: python -I -X utf8 src/chunking/chunk_structure.py <데이터 폴더> [MAX=1000] [MAX_REQ=1800] [--parse-version 이름] [--chunk-version 이름]
출력: data/processed/structure_chunks.jsonl (--chunk-version 을 주면 data/processed/chunks/<버전>/)
"""
import csv
import hashlib
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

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


OVERRIDE_FILE = Path(__file__).resolve().parents[2] / "docs" / "chunking" / "boundary_overrides.csv"
LOG_COLUMNS = ["doc_id", "next_page", "auto", "decision", "source", "reason", "auto_reason", "input_sha256"]


@dataclass
class Rules:
    """쪽을 넘는 표 경계를 판정할 때 읽고 쓰는 것. 청킹과 검사가 같은 것을 넘겨받아야 같은 표 덩어리가 나온다."""
    overrides: dict = field(default_factory=dict)       # 검수로 확정한 판정: (문서 번호, 다음 쪽) -> 판정 파일의 한 줄
    log: list = field(default_factory=list)             # 경계마다 내린 판정(이음·분리)과 이유. 실행기가 파일로 쓴다
    file: Path | None = None                            # 판정을 읽은 파일(없으면 None)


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
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {(r["doc_id"], int(r["next_page"])): r for r in csv.DictReader(f)}


def load_rules(override_file: Path | None = None, require_overrides: bool = True) -> Rules:
    """판정 파일을 찾아 읽는다. 기본은 판정 파일이 필수: 못 찾으면 FileNotFoundError(판정 없이 다른 청크가 조용히 만들어지는 것을 막는다).
    판정 없는 실험 실행은 require_overrides=False 를 명시할 때만."""
    found = find_override_file(override_file)
    if found is None and require_overrides:
        raise FileNotFoundError("boundary_overrides.csv 를 찾지 못함: docs/chunking/ 확인(다른 파일을 쓰려면 RFP_OVERRIDE_FILE)")
    return Rules(overrides=load_overrides(found) if found else {}, file=found)


def configured_override_file() -> Path | None:
    """설정(RFP_OVERRIDE_FILE)으로 지정한 판정 파일. 없으면 None. 설정은 스크립트로 실행할 때만 읽는다."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from src.config import load_override_file

    return load_override_file()


def write_boundary_log(path: Path, log: list) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
        w.writeheader()
        w.writerows(log)


def boundary_hash(pages: dict, tbl: dict, first: str) -> str:
    """검수한 두 행(앞 표 마지막 행, 다음 쪽 첫 행)의 글이 바뀌면 달라지는 값. 입력 판본이 바뀐 판정을 걸러낸다."""
    return hashlib.sha256((last_row(pages, tbl) + "\n" + first).encode("utf-8")).hexdigest()[:16]


def decide_table_boundary(pages: dict, tbl: dict, first: str, seen_first: set, page: int, doc_id: str, rules: Rules, same: bool | None = None) -> str:
    """쪽을 넘는 표 경계의 판정: 'join'(이음) 또는 'split'(분리). 근거는 rules.log 에 남긴다. same = 원본 HWP 에서 한 표인가(모르면 None).
    ① 검수 판정(boundary_overrides.csv)이 있고 입력 해시가 같으면 그대로 따른다 ② 해시가 다르면 무시하고 재검수 대상으로 적는다
    ③ 없으면 자동 규칙: 원본에서 한 표면 이음. 아니면(다른 표이거나 모름) 칸 수가 다르거나 새 표 시작 신호가 있으면 분리, 없으면 이음.
    원본에서 다른 표라는 것만으로는 나누지 않는다. 작성자가 이어지는 한 표를 둘로 나눠 그린 문서가 있어, 나누면 뒤쪽이 머리 행을 잃는다."""
    same_cols = first.count("|") == last_row(pages, tbl).count("|")
    reason = new_table_reason(pages, tbl, first, seen_first) if same_cols else ""
    auto = "join" if same_cols and not reason else "split"
    why = auto_why = "칸 수 다름" if not same_cols else (reason or "새 표 신호 없음")      # auto_why = 규칙이 판정한 이유(검수 판정이 덮어써도 남는다)
    if same:
        auto, why, auto_why = "join", "원본에서 한 표", "원본에서 한 표"
    elif same is False:
        why = auto_why = "원본에서 다른 표" if auto == "split" else "새 표 신호 없음(원본에서는 다른 표)"
    digest = boundary_hash(pages, tbl, first)
    decision, source = auto, "자동"
    ov = rules.overrides.get((doc_id, page))
    if ov:
        if ov["input_sha256"] == digest:
            decision, source, why = ov["decision"], "검수", ov.get("reason", "")
        else:
            source = "재검수 필요(입력 바뀜)"
    rules.log.append({"doc_id": doc_id, "next_page": page, "auto": auto, "decision": decision,
                      "source": source, "reason": why, "auto_reason": auto_why, "input_sha256": digest})
    return decision


def source_tables(pages: dict) -> dict:
    """{(쪽, 줄의 시작): 원본 HWP 의 표}. 쪽 기록에 line_tables 가 있을 때만 채워진다(src/parsers/v1_trim). 기준 최종본에는 없어 빈 dict 이다.
    표는 바깥부터 안쪽까지의 번호 튜플이고 본문이면 빈 튜플이다. 원본에서 찾지 못한 줄은 넣지 않는다."""
    out = {}
    for p, page in pages.items():
        if "line_tables" not in page:
            continue
        at = 0
        for line, table in zip(page["text"].split("\n"), page["line_tables"], strict=True):
            if table is not None:
                out[p, at] = tuple(table)
            at += len(line) + 1
    return out


UNIT_NOTE = re.compile(r"단위\s*[:：]|\(\s*단위|VAT|부가가치세|부가세")


class Collector:
    """문서를 읽는 순서대로 덩어리를 모으는 동안 들고 다니는 상태."""

    def __init__(self, pages: dict, doc_id: str, rules: Rules):
        self.pages, self.doc_id, self.rules = pages, doc_id, rules
        self.units, self.path, self.section = [], [], []
        self.req, self.open_page = None, None          # 쪽 끝까지 이어진 요구사항 표와 그 쪽
        self.tbl, self.tbl_page = None, None           # 쪽 끝까지 이어진 일반 표와 그 쪽
        self.seen_first = set()                        # 지금까지 나온 표의 첫 행(공백 뺀 글자): 머리 행이 다시 나오는지 보려고
        self.note = None                               # 표 바로 위에 따로 적힌 짧은 '(단위: …)'·'VAT 포함' 줄: 그 표와 같은 덩어리에 넣는다
        self.source = source_tables(pages)             # 줄마다 원본의 표. 없으면 아래 둘은 쓰이지 않는다
        self.last_req, self.owner = None, None         # 마지막 요구사항과, 그 번호 행이 있는 원본의 표

    def in_last_requirement(self, p: int, lines: list) -> bool:
        """이 줄들이 원본에서 마지막 요구사항의 표(그 칸 안의 표 포함)에 있는가. 절반 넘게 확인되고 어긋나는 줄이 없어야 한다."""
        found = [self.source[p, s] for s, _ in lines if (p, s) in self.source]
        return bool(self.owner) and len(found) * 2 > len(lines) and all(t[:len(self.owner)] == self.owner for t in found)

    def same_source_table(self, p: int, start: int) -> bool | None:
        """앞 표의 마지막 행과 이 행이 원본에서 한 표에 있는가. 한쪽이라도 모르거나, 한쪽이 다른 쪽의 칸 안에 든 표면 None."""
        lp, ls, _, _ = self.tbl["rows"][-1]
        a, b = self.source.get((lp, ls)), self.source.get((p, start))
        if not a or not b or (a != b and a[:len(b)] == b[:len(a)]):
            return None
        return a == b

    def flush(self) -> None:
        if self.section:
            self.units.append(unit("section", list(self.section), self.path))
            self.section.clear()

    def table(self, p: int, text: str, lines: list, ids: list, at_top: bool) -> None:
        """표 덩어리 하나: 요구사항 표, 앞 쪽에서 이어진 표, 새 표 가운데 하나로 넣는다. at_top = 쪽의 첫 덩어리인가."""
        rows = [(p, s, e, ids) for s, e in lines]
        first = text[lines[0][0]:lines[0][1]]
        lead, self.note = self.note, None
        # 앞 쪽 끝까지 이어진 요구사항 표의 나머지인가. 병합 칸 때문에 쪽마다 칸 수가 달라서 칸 수는 보지 않는다
        continued = self.req is not None and at_top and self.open_page == p - 1 and "요구사항 분류" not in first
        first_code = next((i for i, (s, e) in enumerate(lines) if codes_in(text[s:e])), None)
        if not continued and self.in_last_requirement(p, lines[:first_code]):
            continued, self.req = True, self.last_req   # 사이에 다른 글이 있거나 칸 안의 표가 떨어져 나왔어도 원본에서는 같은 표다
            self.req["rows"] += [lead] if lead else []
        if first_code is not None:
            self.flush()
            head, parts = split_requirements(self.pages, rows, continued)
            if head:
                self.req["rows"] += head
            for part, codes in parts:
                self.req = self.last_req = unit("requirement", part, self.path, codes)
                self.owner = next((self.source[q, s] for q, s, e, _ in part if codes_in(text[s:e]) and (q, s) in self.source), None)
                self.units.append(self.req)
            self.tbl = None
        elif continued:
            self.req["rows"] += rows                    # 쪽을 넘어간 요구사항 표의 나머지
            self.tbl = None
        elif (self.tbl is not None and at_top and self.tbl_page == p - 1
              and decide_table_boundary(self.pages, self.tbl, first, self.seen_first, p, self.doc_id, self.rules,
                                        self.same_source_table(p, lines[0][0])) == "join"):
            self.tbl["rows"] += rows                    # 쪽을 넘어간 일반 표: 칸 수가 같고 새 표의 시작처럼 보이지 않으면 같은 표로 본다
        else:
            self.flush()
            self.tbl = unit("table", ([lead] if lead else []) + rows, self.path)
            self.tbl["lead"] = bool(lead)
            self.units.append(self.tbl)
            self.req = None
        self.seen_first.add("|".join("".join(c.split()) for c in first.strip().strip("|").split("|")))

    def paragraph(self, p: int, text: str, lines: list, following: tuple | None) -> None:
        """글 덩어리 하나: 제목이면 제목 경로를 바꾸고, 끝 줄이 다음 표의 안내 줄이면 떼어 둔다. following = 바로 뒤 덩어리."""
        self.req = self.tbl = None
        self.note = None
        if self.in_last_requirement(p, lines):          # 표로 읽히지 않았지만 원본에서는 요구사항 표의 칸이다
            self.req = self.last_req
            self.req["rows"] += [(p, s, e, []) for s, e in lines]
            return
        head = text[lines[0][0]:lines[0][1]].strip()
        top = ROMAN.match(head) or LATIN.match(head)
        sub = NUM.match(head) or (len(head) < 30 and NUM_NODOT.match(head) and not NOT_TITLE.match(head))
        if len(head) < 50 and "…" not in head and (top or sub):
            self.flush()
            self.path[:] = self.path[:0 if top else 1] + [head]
        last = text[lines[-1][0]:lines[-1][1]].strip()
        if (following is not None and following[0] == "table" and len(last) <= 60 and UNIT_NOTE.search(last)
                and not any(codes_in(text[a:b]) for a, b in following[1])):
            self.note = (p, lines[-1][0], lines[-1][1], [])
            lines = lines[:-1]
            if not lines:
                return
        self.section.append((p, lines[0][0], lines[-1][1], []))


def collect(pages: dict, doc_id: str = "", rules: Rules | None = None) -> list[dict]:
    """문서를 읽는 순서대로 덩어리(문단 묶음, 표, 요구사항)로 만든다. rules 를 주지 않으면 검수 판정 없이 자동 규칙만 쓴다."""
    c = Collector(pages, doc_id, rules or Rules())
    for p, page in pages.items():
        text = page["text"]
        blocks = C.blocks_of(text)
        ids = C.table_ids(page, blocks)
        c.note = None
        for i, (kind, lines) in enumerate(blocks):
            if kind == "table":
                c.table(p, text, lines, ids.get(i, []), at_top=i == 0)
            else:
                c.paragraph(p, text, lines, blocks[i + 1] if i + 1 < len(blocks) else None)
            if i == len(blocks) - 1 and (kind == "table" or c.req is not None):
                c.open_page = c.tbl_page = p
    c.flush()
    return c.units


MAX = 1000                                              # 청크 길이 상한(머리 포함)
MAX_REQ = 1800                                          # 요구사항 청크의 길이 상한(머리 포함)
SMALL = 200                                             # 본문이 이보다 짧은 조각은 이웃 청크에 붙인다(attach_small)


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


def row_size(r: tuple) -> int:
    return r[2] - r[1] + 1                                      # 행 끝의 줄바꿈까지


def ids_of(rows: list) -> list:
    return sorted({t for r in rows for t in r[3]})


def in_order(rows: list) -> list:
    return sorted(rows, key=lambda r: (r[0], r[1]))             # 원문 순서 (첫 조각에서 분류 행이 번호 행 뒤로 밀리지 않게)


def cut_long_row(pages: dict, r: tuple, limit: int, room: int, head: list, head_ids: set) -> list[tuple[list, list]]:
    """room 보다 긴 행 하나를 칸 안에서 자른다. 조각마다 머리 행(head)과 앞쪽 칸(항목 이름)을 되풀이한다."""
    p, s, e, ids = r
    text = pages[p]["text"]
    cells = [s + m.start() for m in re.finditer(r"\|", text[s:e])]
    widest = max(zip(cells, cells[1:]), key=lambda c: c[1] - c[0], default=(s, s))[0] + 1
    label = widest if 1 < widest - s <= limit // 4 else s       # [s, label) = 앞쪽 칸(항목 이름)
    start = label
    while start < e and text[start].isspace():
        start += 1
    out = []
    for a, b in C.cut_span(text, start, e, room - (label - s) - 2, even=True):
        extra = [("\n", p, s, label), (" ", p, a, b)] if label > s else [("\n", p, a, b)]
        out.append((head + extra, sorted(head_ids | set(ids))))
    return out


def rebalance(parts: list, room: int) -> None:
    """이어진 행 묶음(긴 행 조각으로 끊기지 않은 구간)마다 같은 조각 수 안에서 길이가 고르게 되도록 다시 나눈다."""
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
            cuts = balanced([row_size(r) for r in run], room, end - k)
            if cuts:
                parts[k:end] = [("rows", run[x:y]) for x, y in cuts]
        k = end


def split_table(pages: dict, rows: list, limit: int, keep_n: list[int]) -> list[tuple[list, list]]:
    """표를 limit 이하 조각으로 나눈다. keep_n 번째 행을 조각마다 반복한다. -> [(span, 표 ID)]"""
    keep = [rows[i] for i in keep_n]
    while keep and sum(map(row_size, keep)) > limit // 3:
        keep.pop()
    room = limit - sum(map(row_size, keep))
    kept = {(r[0], r[1]) for r in keep}
    head, head_ids = segs_of(keep, "\n"), {t for r in keep for t in r[3]}
    parts, cur, used = [], [], 0                             # parts 의 원소: ("rows", 행 목록) 또는 ("done", 완성 조각)

    def emit():
        nonlocal cur, used
        if cur:
            parts.append(("rows", cur))
        cur, used = [], 0

    for r in rows:
        if (r[0], r[1]) in kept:
            continue
        size = row_size(r)
        if size > room:                                         # 한 행이 너무 길다
            emit()
            parts += [("done", piece) for piece in cut_long_row(pages, r, limit, room, head, head_ids)]
            continue
        if used + size > room:
            emit()
        cur.append(r)
        used += size
    emit()
    rebalance(parts, room)
    out = [item if kind == "done" else (segs_of(in_order(keep + item), "\n"), ids_of(keep + item)) for kind, item in parts]
    return out or [(segs_of(rows, "\n"), ids_of(rows))]         # 반복할 행만 있는 표


def split_section(pages: dict, rows: list, limit: int) -> list[tuple[list, list]]:
    atoms = [(p, a, b) for p, s, e, _ in rows for a, b in C.cut_span(pages[p]["text"], s, e, limit, even=True)]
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
    return [(x, []) for x in parts]


def header(info: dict, path: list, codes: list) -> str:
    head = f"[{info['doc_id']} | {info['org'][:30]} | {info['biz'].strip()[:60]} | {' > '.join(path)[:60] or '-'}"
    if codes:
        head += " | " + ", ".join(codes[:3])
    return head.replace("\n", " ") + "]"


def attach_small(info: dict, pieces: list, mx: int, mx_req: int, small: int = SMALL) -> list:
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


def repeated_rows(pages: dict, u: dict) -> list[int]:
    """상한보다 긴 표·요구사항을 나눌 때 조각마다 되풀이할 행의 번호."""
    rows = u["rows"]
    if u["type"] == "requirement":                              # 번호 행과 명칭 행
        texts = [pages[p]["text"][s:e] for p, s, e, _ in rows]
        keep = [next(i for i, t in enumerate(texts) if codes_in(t))]
        keep += [i for i, t in enumerate(texts[:6]) if re.search(r"명\s*칭|요구사항\s*명", t) and i not in keep][:1]
        return sorted(keep)
    return [0, 1] if u.get("lead") else [0]                     # 표 위 안내 줄이 있으면 그 줄과 머리 행


def split_unit(info: dict, pages: dict, u: dict, mx: int, mx_req: int) -> list[tuple[list, list]]:
    """덩어리 하나를 상한 이하 조각으로 나눈다. -> [(span, 표 ID)]"""
    limit = (mx_req if u["type"] == "requirement" else mx) - len(header(info, u["path"], u["codes"])) - 1
    rows = u["rows"]
    if u["type"] == "section":
        return split_section(pages, rows, limit)
    segs = segs_of(rows, "\n")
    if C.size(segs) <= limit:
        return [(segs, ids_of(rows))]
    return split_table(pages, rows, limit, repeated_rows(pages, u))


def parent_of(info: dict, u: dict, n_parts: int, number: Counter) -> str | None:
    """조각들을 묶는 부모 ID. 요구사항은 번호로(같은 번호가 또 나오면 ~2, ~3), 나뉜 표·본문은 순번으로 짓는다. 나뉘지 않은 표·본문은 None."""
    if u["type"] == "requirement":
        code = u["codes"][0]
        number[code] += 1
        return f"{info['doc_id']}:{code}" + (f"~{number[code]}" if number[code] > 1 else "")
    if n_parts > 1:
        kind = "표" if u["type"] == "table" else "본문"
        number[kind] += 1
        return f"{info['doc_id']}:{kind}{number[kind]:04d}"
    return None


def cut_units(info: dict, pages: dict, units: list, mx: int, mx_req: int) -> list:
    """덩어리마다 상한에 맞춰 나눈 조각 목록. 조각 = 청크 하나가 될 span 묶음과 그 맥락(제목 경로·번호·부모)."""
    pieces, number = [], Counter()
    for u in units:
        parts = split_unit(info, pages, u, mx, mx_req)
        parent = parent_of(info, u, len(parts), number)
        many = len(parts) if len(parts) > 1 else None
        for k, (segs, tids) in enumerate(parts):
            pieces.append({"type": u["type"], "segs": segs, "tids": tids, "path": u["path"], "codes": u["codes"],
                           "parent": parent, "part": k + 1 if many else None, "n_parts": many})
    return pieces


def merge_neighbors(info: dict, pieces: list, mx: int) -> list:
    """같은 큰 제목 아래 붙어 있는 작은 본문·표는 상한 안에서 합친다 (요구사항과 나뉜 표 조각은 그대로)."""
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
    return merged


def to_chunks(info: dict, pages: dict, pieces: list) -> list:
    """조각마다 머리를 붙여 청크 기록으로 만들고, 똑같은 청크는 합친 뒤 번호를 매긴다."""
    out = []
    for x in pieces:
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


def chunk_doc(info: dict, pages: dict, mx: int = MAX, mx_req: int = MAX_REQ, rules: Rules | None = None) -> list:
    """문서 하나를 청크로: 덩어리 만들기 -> 상한에 맞춰 나누기 -> 작은 조각 합치기 -> 청크 기록.
    rules 를 주지 않으면 검수 판정 없이 자동 규칙만 쓴다. 기준 청크와 같게 만들려면 load_rules() 를 넘긴다."""
    pieces = cut_units(info, pages, collect(pages, info["doc_id"], rules), mx, mx_req)
    pieces = merge_neighbors(info, pieces, mx)
    pieces = attach_small(info, pieces, mx, mx_req)
    return to_chunks(info, pages, pieces)


def main(root: Path, mx: int = MAX, mx_req: int = MAX_REQ, require_overrides: bool = True, override_file: Path | None = None,
         parse_version: str | None = None, chunk_version: str | None = None) -> Path:
    """판정 파일은 load_rules 가 찾는다(기본은 필수, 없으면 FileNotFoundError).
    parse_version = 읽을 파싱본, chunk_version = 쓸 버전 폴더. 생략하면 기준 최종본을 읽어 data/processed 에 쓴다.
    같은 폴더의 version.json 에 무엇으로 만들었는지 남긴다."""
    path = C.out_dir(root, parse_version, chunk_version) / C.P.STRUCTURE_CHUNKS
    C.keep_existing(path, chunk_version)
    path.parent.mkdir(parents=True, exist_ok=True)
    rules = load_rules(override_file, require_overrides)
    print("검수 판정 파일:", rules.file.name if rules.file else "없음", "| 판정", len(rules.overrides), "건")
    chunks = [c for info, pages in C.load(root, parse_version) for c in chunk_doc(info, pages, mx, mx_req, rules)]
    print(C.write(path, chunks), "| 유형", dict(Counter(c["chunk_type"] for c in chunks)))
    write_boundary_log(path.parent / C.P.BOUNDARY_LOG, rules.log)
    record = C.write_record(path, chunks, root, parse_version, chunk_version, {"max": mx, "max_req": mx_req}, rules.file)
    print("출처 기록:", record.name)
    print("표 경계 판정", len(rules.log), dict(Counter((r["decision"], r["source"]) for r in rules.log)))
    return path


if __name__ == "__main__":
    a = C.arguments(__doc__, "mx", "mx_req")
    main(a.root, *C.given(a.mx, a.mx_req), override_file=configured_override_file(), parse_version=a.parse_version, chunk_version=a.chunk_version)
