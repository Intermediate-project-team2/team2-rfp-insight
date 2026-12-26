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
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

FILE = "structure_chunks.jsonl"
METHOD = "structure_v2"                 # 청크마다 적는 방식 이름. configs/*.toml 의 [chunking] method 와 같아야 색인·평가가 읽는다
MAX, MAX_REQ = 1000, 1800               # 청크 길이 상한(머리 포함): 일반 청크, 요구사항 청크


def long_row_limit(mx: int = MAX, mx_req: int = MAX_REQ) -> int:
    """표의 긴 행을 자르지 않고 통째로 둘 때와, 짧은 조각을 이웃에 붙일 때 허용하는 상한."""
    return min(mx_req, mx * 3 // 2)


def limit_of(chunk: dict, mx: int = MAX, mx_req: int = MAX_REQ) -> int:
    """만들어진 청크 한 개가 지켜야 하는 길이 상한 (검사에서 쓴다)."""
    if chunk["chunk_type"] == "requirement":
        return mx_req
    return long_row_limit(mx, mx_req) if chunk.get("long_row") else mx


CODE_ROW = re.compile(r"요구\s*사항\s*(고유\s*)?번호|고유\s*번호|요구\s*사항\s*ID")
# SFR-001, ECR - 009, SFR-포털-004, SFR-P03 …  (하이픈이 있는 것과 SFR001 꼴)
CODE = re.compile(r"(?<![A-Za-z])(?:[A-Z]{2,5}(?:\s?[-_]\s?[가-힣A-Z]{1,12})?\s?[-_]\s?[A-Z]?\d{1,4}|[A-Z]{3}\d{3})(?!\d)")
# 번호 줄에 '번호'라는 말이 없는 양식: '요구사항 분류 | SFR-001', '요구사항 | ID | SFR-001', 칸 전체가 같은 번호인 머리 줄
ALT_ROW = re.compile(r"^\s*\|\s*(?:(?:요구\s*사항\s*분류\s*\|\s*)+|요구\s*사항\s*\|\s*ID\s*\|\s*)(?:" + CODE.pattern + r")\s*\|"
                     r"|^\s*\|\s*(" + CODE.pattern + r")\s*\|(?:\s*\1\s*\|)+\s*$")
ROMAN = re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+[.\s]|^제\s*\d+\s*장")
NUM = re.compile(r"^\d{1,2}\.\s*\S")
ROMAN_ONLY = re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+$")
LATIN = re.compile(r"^(?:I{1,3}|IV|VI{0,3}|IX|X)\s*\.\s*\S|^(?:I{1,3}|IV|VI{0,3}|IX|X)\s+[가-힣]")     # 'IV. 제안요청', 'II 현황'
NUM_NODOT = re.compile(r"^\d{1,2}\s+[가-힣](?![^.。]*[다요음함]$)[^.。]*$")                           # '1 추진배경' (점 없는 번호)
NOT_TITLE = re.compile(r"^\d{1,2}\s*(?:년|월|일|명|개|건|원|점|회|인|부|쪽|장|항|호)(?![가-힣])")        # '20 년 월 일', '3 명'


# 서식 표시 줄: [별지 제1호 서식], [Ⅰ-13] …
FORM_MARK = re.compile(r"^\s*[\[【<〔]\s*(?:별\s*지|별\s*첨|별\s*표|첨\s*부|붙\s*임|서\s*식|양\s*식|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\s*[-–]\s*\d+|제?\s*\d+\s*호)[^\]】>〕]{0,20}[\]】>〕]")
# 소괄호 표기는 '(별지 제2호 서식)'처럼 별지·서식 + 번호 하나로 시작할 때만 인정 ('(서식 17, 서식 18)' 같은 나열은 제외)
PAREN_MARK = re.compile(r"^\s*\(\s*(?:별\s*지|서\s*식)\s*(?:제\s*)?\d[^),，]{0,20}\)")
# 괄호 없이 적은 서식 번호('붙임 5', '별첨 Ⅱ 계약서 관련 서식', '서식23 : …'). 문단 첫 줄일 때만 인정
BARE_MARK = re.compile(r"^\s*(?:붙\s*임|별\s*첨|첨\s*부|별\s*표|서\s*식)\s*(?:제\s*)?(?:\d{1,2}|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ])(?:\s*-\s*\d{1,2})?\s*(?:호)?(?:\s*[:：.]\s*\S.{0,30}|\s+[가-힣].{0,30})?\s*$")
FORM_NO = re.compile(r"^\s*(?:제\s*\d{1,2}\s*호\s*서\s*식|참\s*고\s*\d{1,2})\s*$")         # 이 말만 적힌 줄
# '번호. 항목 : 값'에서 값이 빈칸·서식 문구면 제목이 아님
BLANK_VALUE = re.compile(r"^\s*$|원정|년\s*월\s*일|[○□]|%|\(\s*(?:인)?\s*\)")


def is_form_line(t: str) -> bool:
    t = t.strip()
    if not (FORM_MARK.match(t) or PAREN_MARK.match(t)) or len(t) >= 60:
        return False
    return "…" not in t and "··" not in t and not re.search(r"참조|참고|다\.$|[,，]$", t)      # 목차 줄·문장은 제외


def is_form_head(t: str) -> bool:
    """문단 첫 줄에서 서식 시작으로 보는 줄: 괄호 표시 또는 괄호 없는 번호 표시."""
    t = t.strip()
    return is_form_line(t) or bool(FORM_NO.match(t)) or (bool(BARE_MARK.match(t)) and "…" not in t and not re.search(r"참조|참고|[다요음함]\.?$", t))


def is_form_field(head: str) -> bool:
    m = re.match(r"^\d{1,2}\s*\.?\s*[^:：]{1,30}[:：](.*)$", head)
    return bool(m) and bool(BLANK_VALUE.search(m.group(1).strip()))


def split_forms(pages_text: str, blocks: list) -> list:
    """문단 중간에 서식 표시 줄이 있으면 거기서 나눔. 표시 줄이 잇달아 나오는 목록은 나누지 않음."""
    out = []
    for kind, lines in blocks:
        if kind == "table":
            out.append((kind, lines))
            continue
        marks = [is_form_line(pages_text[a:b]) for a, b in lines]
        cur = [lines[0]]
        for i in range(1, len(lines)):
            listed = marks[i - 1] or (i + 1 < len(lines) and marks[i + 1])
            if marks[i] and not listed:
                out.append((kind, cur))
                cur = []
            cur.append(lines[i])
        out.append((kind, cur))
    return out


# 문장이나 쉼표로 끝나는 번호 줄('1. …인정한다.')은 제목이 아님
SENTENCE = re.compile(r"(한다|된다|있다|없다|않다|이다|니다|였다|하였음|해야 함|할 것|하여야 함)\s*[.。]?$|다\.$|[,，]$")


# 작성 요령·지시문으로 끝나는 번호 줄('1. … 연도순으로 기재')은 제목이 아님. '제안서 제출'처럼 명사로 끝나는 제목은 남겨야 해서
# '제출'·'명시'·'첨부'·'작성'은 앞말(…는, …를, …하여, 별도, 필수, …만)로 지시문인지 가림. 끝의 괄호 설명은 빼고 봄. 큰 제목(Ⅰ.)에는 적용하지 않음
INSTRUCTION = re.compile(
    r"(?:(?<![포결명])함|(?:겠|같|없|있|않)음|것(?:\s*등)?|기재|표기"
    r"|(?:(?:는|은|에서|을|를)\s.*(?:제출|명시|첨부|작성)|(?:하여|별도)\s*제출|필수\s*명시|(?:만|하여|씩)\s*작성))\s*[.。]?(?:\s*\([^()]*\))?$")


NO_VALUE = re.compile(r"[:：]\s*(?:해당\s*)?(?:사항\s*)?없음\s*[.。]?$")       # '제안서 보상 : 없음'은 항목 제목


DOTTED = re.compile(r"^\d{1,2}\.\d{1,2}")          # '3.2.3 기능 요구사항' 같은 본문 번호는 서식 속 항목이 아님


TOC_PAGES = 3          # 10쪽이 넘는 문서에서 앞 3쪽의 '별첨' 같은 줄은 목차 항목이므로 서식 시작으로 보지 않음


# 이어지는 번호 목록('10. …' 다음 줄이 '11. …')은 제목이 아니라 본문 항목
LIST_NO = re.compile(r"^(\d{1,2})\s*[.)]\s*(?!\d)\S")
# 조건절로 끝나는 번호 줄('1. …동의하는 경우')은 제목이 아님
CLAUSE = re.compile(r"경우\s*[.。]?$")
TOC_LEADER = re.compile(r"(?:·{3,}|…{2,}|\.{5,})\s*\d{1,3}\s*$", re.M)
TOC_LEADER_ONE = re.compile(r"(?:·{3,}|…+|\.{5,})\s*\d{1,3}\s*$", re.M)        # '목차' 표제가 있는 쪽에서만 씀
TOC_NUMBERED = re.compile(r"^\s*(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩIVX]+\.?|\d{1,2}(?:\.\d{1,2})?\.?|[가-힣]\.)\s*\S.*\s\d{1,3}\s*$", re.M)
TOC_WORD = re.compile(r"^\s*(?:목\s*차|차\s*례|CONTENTS)\s*$", re.M | re.I)


def is_toc(page: int, text: str, n_pages: int) -> bool:
    """앞쪽의 목차 쪽: 점선+쪽번호 5줄 이상, 또는 '번호 제목 쪽번호' 8줄 이상, 또는 '목차'와 그런 줄 3줄 이상."""
    if n_pages <= 10 or page > 10:
        return False
    head = bool(TOC_WORD.search(text))
    dots = len(TOC_LEADER.findall(text))
    one = [int(re.search(r"\d+\s*$", m).group()) for m in TOC_LEADER_ONE.findall(text)]
    # 말줄임표 하나짜리 줄은 '목차' 표제가 있거나, 숫자가 뒤쪽 쪽번호처럼 올라갈 때만 점선으로 셈
    if head or one and one == sorted(one) and one[0] > page and one[-1] >= 10:
        dots = len(one)
    nums = len(TOC_NUMBERED.findall(text))
    return dots >= 5 or nums >= 8 or head and dots + nums >= 3


# 안내문 모양의 번호 줄은 제목이 아님
GUIDE = re.compile(r"(?:(?:은|는)\s.*(?:부과|않도록)|도 동일한 경우.*|필요한 모든.*|[:：]\s.{18,})$")
PLACEHOLDER = re.compile(r"[○ㅇ]\s*[○ㅇ]\s*[○ㅇ]|\d+\s*Point|줄간격")      # 빈칸 채움·편집 안내 줄은 제목이 아님
CLASS_ROW = re.compile(r"^\|\s*요구\s*사항\s*분류\s*\|[^\n]*\|\s*$")


def move_class_rows(info: dict, pages: dict, pieces: list, mx_req: int) -> list:
    """앞 조각 끝에 남은 '요구사항 분류' 행은 바로 뒤 요구사항 앞으로 옮긴다."""
    out = []
    for i, x in enumerate(pieces):
        nxt = pieces[i + 1] if i + 1 < len(pieces) else None
        if nxt and nxt["type"] == "requirement" and x["type"] != "requirement":
            sep, p, s, e = x["segs"][-1]
            k = max(pages[p]["text"].rfind("\n", s, e) + 1, s)
            if CLASS_ROW.match(pages[p]["text"][k:e]):
                segs = [("\n", p, k, e), ("\n", *nxt["segs"][0][1:])] + nxt["segs"][1:]
                if length(info, nxt["path"], nxt["codes"], segs) <= mx_req:
                    pieces[i + 1] = {**nxt, "segs": segs}
                    head = x["segs"][:-1] + ([(sep, p, s, k - 1)] if k - 1 > s else [])
                    if head:
                        out.append({**x, "segs": head})
                    pieces[i + 1]["tids"] = sorted({*nxt["tids"], *x["tids"]})     # 옮긴 행의 표 ID 가 빠지지 않게
                    continue
        out.append(x)
    return out


TITLE_MARK = re.compile(r"^(?:(?P<paren>\(?\d{1,2}\))|(?P<letter>[가나다라마바사아자차카타파하][.)])|(?P<bullet>[○〇◦□■❍◎])|(?P<num>\d{1,2}\.))\s*\S")
BULLET_TITLE = re.compile(r"(?:요구사항|현황|내역|개요|목록|목록표|계획|기준|방법|절차|구성|구성도|일정|평가표)\s*(?:\([^()]*\))?$")
LETTERS = "가나다라마바사아자차카타파하"


def title_mark(line: str) -> str | None:
    """'5) 사업지원 요구사항', '나. 요구사항 목록', '□ H/W 상세내역'처럼 제목으로 보이는 짧은 줄이면 번호 종류를, 아니면 None."""
    line = line.strip()
    m = TITLE_MARK.match(line)
    short = re.sub(r"\s*\([^()]*\)$", "", line)             # 끝의 영문 이름 괄호는 길이에서 뺀다
    if not m or len(short) > 50 or len(line) > 100 or "|" in line or "…" in line or SENTENCE.search(line) or INSTRUCTION.search(line) or PLACEHOLDER.search(line) \
            or CLAUSE.search(line) or re.search(r"[다요음함임]\s*[.。]?$", line) or re.search(r"[:：]\s*\S", short):
        return None
    if m.lastgroup == "bullet" and not BULLET_TITLE.search(line):
        return None
    return m.lastgroup


def merge_path(a: list, b: list) -> list:
    """이웃한 두 절을 한 청크에 담을 때의 제목 경로. 마지막 제목만 다르면 함께 적고, 다섯 개 이상이라 길어지면 공통 상위 제목만 남긴다."""
    if a == b or len(a) != len(b) or a[:-1] != b[:-1]:
        return a
    names = list(dict.fromkeys(n for name in (a[-1], b[-1]) for n in name.split(" · ")))
    room = (60 - 3 * (len(names) - 1)) // len(names)
    title = " · ".join(names)
    if len(title) > 60 and room >= 12:                          # 이름을 줄여서라도 모두 남긴다
        title = " · ".join(n[:room].strip() for n in names)
    return a[:-1] + [title] if len(title) <= 60 else a[:-1] or a


def is_top(t: str) -> bool:
    return bool(ROMAN.match(t) or LATIN.match(t))


def codes_in(line: str) -> list[str]:
    found = [re.sub(r"\s", "", m.group(0)) for m in CODE.finditer(line)]
    if CODE_ROW.search(line):
        return found
    return list(dict.fromkeys(found)) if ALT_ROW.search(line) else []        # 병합 칸이라 같은 번호가 여러 번 적힌 줄은 한 번만


def unit(kind: str, rows: list, path: list, codes: list = (), form: tuple | None = None) -> dict:
    """rows = [(쪽, 시작, 끝, [표 ID])]. section 은 문단, 나머지는 표의 행. form 은 속한 서식의 시작 위치(쪽, 자리)."""
    return {"type": kind, "rows": rows, "path": list(path), "codes": list(codes), "form": form, "of": None, "title": False}


NESTED = "[표 안의 표]"                                  # 파싱이 바깥 표의 칸에 남긴 자리 표시. 안쪽 표는 바로 뒤에 따로 나온다


def boxes_of(page: dict, ids: list) -> list:
    return [t["bbox"] for t in page["tables"] if t["table_id"] in ids and t.get("bbox")]


def is_inside(inner: list, outer: list, part: float = 0.8) -> bool:
    """안쪽 표의 넓이 대부분이 바깥 표 안에 있는가 (쪽 좌표)."""
    w = min(inner[2], outer[2]) - max(inner[0], outer[0])
    h = min(inner[3], outer[3]) - max(inner[1], outer[1])
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return w > 0 and h > 0 and area > 0 and w * h >= part * area


def belongs(kind: str, rows: list, host: dict) -> dict:
    """요구사항 host 에 딸린 덩어리(칸 안의 표, 쪽을 넘어온 나머지). 번호와 제목 경로를 host 에서 물려받는다."""
    return {**unit(kind, rows, host["path"], host["codes"], host["form"]), "of": host}


def is_cell_rest(text: str, lines: list) -> bool:
    """쪽 맨 위의 글이 앞 쪽 요구사항 칸에서 이어진 것인가: 줄바꿈으로 붙은 여러 줄이고 새 제목으로 시작하지 않는다.
    (칸에서 나온 글은 줄이 한 덩어리로 붙어 있고, 표 밖의 문단은 빈 줄로 나뉘어 있다.)"""
    first = text[lines[0][0]:lines[0][1]].strip()
    return (len(lines) >= 2 and not title_mark(first) and not is_top(first) and not is_form_head(first)
            and not NUM.match(first) and not re.match(r"^(?:\[|<|【|\()", first)
            and (not first.startswith("※") or any(re.match(r"\s*[○❍◦□-]", text[a:b]) for a, b in lines[1:])))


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
            before = (i and ("분류" in texts[i - 1][:30] or (not CODE_ROW.search(line) and CODE_ROW.search(texts[i - 1]) and not codes_in(texts[i - 1])))
                      and (not starts or i - 1 > starts[-1]))
            starts.append(i - 1 if before else i)
            codes.append(found)
            seen = found[0]
    head = rows[:starts[0]] if continued else []
    if not continued:
        starts[0] = 0
    return head, [(rows[a:b], c) for a, b, c in zip(starts, starts[1:] + [len(rows)], codes)]


def cells_of(line: str) -> list[str]:
    """표 한 행의 칸 글(앞뒤 공백 뺌). 빈 칸도 자리를 지킨다."""
    return [c.strip() for c in line.strip().strip("|").split("|")]


def first_cell(line: str) -> str:
    return cells_of(line)[0]


def row_key(line: str) -> str:
    """표 한 행에서 공백을 모두 뺀 글: 같은 머리 행이 다시 나오는지 볼 때 쓴다."""
    return "|".join(C.squeeze(c) for c in cells_of(line))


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
    cells = [c for c in cells_of(first) if c]
    squeeze = C.squeeze
    if next_code(last, first):
        return ""                                                    # 번호가 하나 이어서 늘어남: 같은 표
    if RUNNING_HEAD.search(first) or FORM_TITLE.match(cell):
        return "쪽 머리글·서식 제목"                                  # 앞 쪽 표의 이어진 행이 아니다
    if len(cells) >= 2 and all(squeeze(c) in HEADER_WORDS for c in cells):
        return "낱말만 있는 머리 행"                                  # 새 표의 머리 행
    if row_key(first) in seen_first:
        return "머리 행 되풀이"
    if len(squeeze(cell)) >= 2 and squeeze(cell) == squeeze(first_cell(last)):
        # 한 행짜리 표(이름 칸+내용 칸)가 쪽마다 같은 이름 칸으로 시작하면 이어진 행이 아니라 새 표
        return "한 행 표의 같은 이름 칸" if len(rows) == 1 and squeeze(cell) == squeeze(cell0) else ""
    heads = {c for f in seen_first for c in f.split("|") if c}
    earlier = {squeeze(first_cell(pages[q]["text"][a:b])) for q, a, b, _ in rows[1:]}
    key = squeeze(cell)
    last_roman = any(ROMAN.match(c) or LATIN.match(c) or ROMAN_ONLY.match(c) for c in cells_of(last) if c)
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


def last_row(pages: dict, u: dict) -> str:
    p, s, e, _ = u["rows"][-1]
    return pages[p]["text"][s:e]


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


def load_overrides(path: Path) -> dict:
    """검수로 확정한 경계 판정. 열: doc_id, next_page, decision(join|split), input_sha256, reason. 파일이 없으면 비어 있다."""
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {(r["doc_id"], int(r["next_page"])): r for r in csv.DictReader(f)}


def boundary_hash(pages: dict, tbl: dict, first: str) -> str:
    """검수한 두 행(앞 표 마지막 행, 다음 쪽 첫 행)의 글이 바뀌면 달라지는 값. 입력 판본이 바뀐 판정을 걸러낸다."""
    return hashlib.sha256((last_row(pages, tbl) + "\n" + first).encode("utf-8")).hexdigest()[:16]


def decide_table_boundary(pages: dict, tbl: dict, first: str, seen_first: set, page: int, doc_id: str, rules: "Rules") -> str:
    """쪽을 넘는 표 경계의 판정: 'join'(이음) 또는 'split'(분리). 근거는 rules.log 에 남긴다.
    ① 검수 판정(boundary_overrides.csv)이 있고 입력 해시가 같으면 그대로 따른다 ② 해시가 다르면 무시하고 재검수 대상으로 적는다
    ③ 없으면 자동 규칙: 칸 수가 다르면 분리, 새 표 시작 신호가 있으면 분리, 아니면 이음."""
    same_cols = first.count("|") == last_row(pages, tbl).count("|")
    reason = new_table_reason(pages, tbl, first, seen_first) if same_cols else ""
    auto = "join" if same_cols and not reason else "split"
    why = auto_why = "칸 수 다름" if not same_cols else (reason or "새 표 신호 없음")      # auto_why = 규칙이 판정한 이유(검수 판정이 덮어써도 남는다)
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


UNIT_NOTE = re.compile(r"단위\s*[:：]|\(\s*단위|VAT|부가가치세|부가세")


NOT_TITLES_FILE = Path(__file__).resolve().parents[2] / "docs" / "chunking" / "not_titles.csv"


def title_key(head: str) -> str:
    return hashlib.sha256(C.squeeze(head).encode("utf-8")).hexdigest()[:16]


def load_not_titles(path: Path = NOT_TITLES_FILE) -> set:
    """사람이 읽고 '제목이 아님'으로 판정한 줄. 저장소에는 원문 대신 해시만 둔다."""
    if not path.is_file():
        return set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["title_sha256"] for r in csv.DictReader(f)}


@dataclass
class Rules:
    """사람이 확정한 판정과, 청킹하면서 쌓는 표 경계 판정 기록. 청킹과 검사가 같은 것을 쓴다."""
    overrides: dict = field(default_factory=dict)       # (doc_id, 다음 쪽) -> 검수 판정 행 (boundary_overrides.csv)
    not_titles: set = field(default_factory=set)        # 제목이 아니라고 판정한 줄의 해시 (not_titles.csv)
    override_file: Path | None = None                   # overrides 를 읽은 파일
    log: list = field(default_factory=list)             # 쪽을 넘는 일반 표 경계마다 판정(이음·분리)과 이유. main 이 파일로 쓴다


def load_rules(override_file: Path | None = None, require_overrides: bool = False) -> Rules:
    """판정 파일들을 읽는다. override_file 을 주지 않으면 저장소의 docs/chunking/ 파일을 쓴다.
    require_overrides 이면 판정 파일을 못 찾을 때 FileNotFoundError(판정 없이 다른 청크가 조용히 만들어지는 것을 막는다)."""
    found = find_override_file(override_file)
    if found is None and require_overrides:
        raise FileNotFoundError("boundary_overrides.csv 를 찾지 못함: docs/chunking/ 확인(다른 파일을 쓰려면 RFP_OVERRIDE_FILE)")
    return Rules(load_overrides(found) if found else {}, load_not_titles(), found)


def configured_override_file() -> Path | None:
    """RFP_OVERRIDE_FILE(환경변수·.env)로 지정한 판정 파일. 설정은 진입점(__main__)에서만 읽는다."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from src.config import load_override_file  # noqa: E402

    return load_override_file()

ROMAN_VALUE = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}


def chapter_no(head: str) -> int | None:
    m = re.match(r"^([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ])(?![ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ])", head)
    if m:
        return "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ".index(m[1]) + 1
    m = re.match(r"^(VIII|VII|VI|IV|IX|III|II|I|V|X)(?![A-Za-z])", head)
    return ROMAN_VALUE[m[1]] if m else None


def outline_lines(tops: list, total: int) -> set:
    """큰 번호 줄 중 장 제목이 아닌 것(평가표 항목, '제안서 목차'의 번호 등)을 고른다.

    번호가 줄지 않는 흐름 가운데 거느린 본문이 가장 많은 것을 장 제목으로 보고 나머지를 돌려준다.
    tops = [(자리, 번호, 열쇠)] 읽는 순서. 거느린 본문 = 다음 큰 번호 줄까지의 글자 수."""
    listed, high, i = set(), 0, 0
    while i < len(tops):
        j = i + 1
        while j < len(tops) and tops[j][0] - tops[j - 1][0] < 600:
            j += 1
        if tops[i][1] < high:                      # 앞 번호로 되돌아간 뒤 이어 오르는 번호(평가표의 Ⅰ~Ⅳ 등)
            k = i + 1
            while k < len(tops) and tops[k][1] == tops[k - 1][1] + 1 and tops[k][0] - tops[k - 1][0] < 3000:
                k += 1
            j = max(j, k) if k - i >= 3 else j
        group = tops[i:j]
        if len(group) >= 3 and any(t[1] < high for t in group):     # 붙어 있는 번호 묶음이 앞 번호로 되돌아감 = 목차 나열
            listed |= {t[2] for t in group}
        else:
            high = max([high, *(t[1] for t in group)])
        i = j
    rest = [t for t in tops if t[2] not in listed]
    return listed | _off_chain(rest, total)


def _off_chain(tops: list, total: int) -> set:
    if not tops:
        return set()
    weight = [(tops[i + 1][0] if i + 1 < len(tops) else total) - t[0] for i, t in enumerate(tops)]
    skip_cost = max(8000, total // 10)          # 장 번호 하나를 건너뛰는 감점
    best, back = [], []
    for i, (_, no, _) in enumerate(tops):
        score, prev = -skip_cost * (no - 1), None
        for j in range(i):
            if tops[j][1] <= no and best[j] - skip_cost * max(0, no - tops[j][1] - 1) > score:
                score, prev = best[j] - skip_cost * max(0, no - tops[j][1] - 1), j
        best.append(score + weight[i])
        back.append(prev)
    i, keep = max(range(len(tops)), key=best.__getitem__), set()
    while i is not None:
        keep.add(i)
        i = back[i]
    size = [weight[i] for i in range(len(tops))]
    i = 0
    while i < len(tops):
        j = i + 1
        while j < len(tops) and tops[j][1] == tops[j - 1][1] + 1:
            j += 1
        if tops[i][1] == 1 and any(k not in keep for k in range(i, j)) and j - i >= 3 and all(size[k] >= 5000 for k in range(i, j)):
            keep.update(range(i, j))          # Ⅰ부터 다시 시작해 셋 이상이 저마다 긴 본문을 가짐
        i = j
    return {t[2] for i, t in enumerate(tops) if i not in keep}


def collect(pages: dict, doc_id: str = "", rules: Rules | None = None) -> list[dict]:
    """큰 번호 줄을 먼저 모아 장 제목이 아닌 것을 가린 뒤 덩어리를 만든다. rules 를 주지 않으면 저장소의 판정 파일을 읽는다."""
    if rules is None:
        rules = load_rules()
    tops = []
    walk(pages, doc_id, set(), tops, replace(rules, log=[]))      # 첫 훑기의 판정 기록은 버린다
    start, total = {}, 0
    for p, page in pages.items():
        start[p] = total
        total += len(page["text"])
    skip = outline_lines([(start[p] + at, no, (p, at)) for p, at, no in tops], total)
    return walk(pages, doc_id, skip, [], rules)


def walk(pages: dict, doc_id: str, skip: set, tops: list, rules: Rules) -> list[dict]:
    """문서를 읽는 순서대로 덩어리(문단 묶음, 표, 요구사항)로 만든다."""
    return Walker(pages, doc_id, skip, tops, rules).run()


def is_heading_text(head: str, top: bool, sub: bool) -> bool:
    """글만 보고 제목 줄인가: 큰 번호(top)나 번호(sub)로 시작하는 짧은 줄이고, 문장·안내문·빈칸 서식이 아니다."""
    if not (top or sub) or len(head) >= 50 or "…" in head:
        return False
    if PLACEHOLDER.search(head) or is_form_field(head) or SENTENCE.search(head):
        return False
    if top:
        return True
    return not (CLAUSE.search(head) or GUIDE.search(head)) and bool(not INSTRUCTION.search(head) or NO_VALUE.search(head))


class Walker:
    """문서를 쪽·덩어리 순서로 한 번 훑으며 units 를 쌓는다. 쪽을 넘어 이어지는 것(요구사항 표, 일반 표, 서식, 제목 경로)을 기억한다.

    skip = 장 제목이 아니라고 가려낸 큰 번호 줄의 (쪽, 자리). tops = 훑으면서 만난 큰 번호 줄 [(쪽, 자리, 번호)] (collect 가 읽는다)."""

    def __init__(self, pages: dict, doc_id: str, skip: set, tops: list, rules: Rules):
        self.pages, self.doc_id, self.skip, self.tops, self.rules = pages, doc_id, skip, tops, rules
        self.units, self.path, self.section = [], [], []       # 만든 덩어리, 지금의 제목 경로, 아직 덩어리로 묶지 않은 문단
        self.form, self.form_head = None, None                 # 지금 속한 서식의 시작 위치(쪽, 자리)와 그 서식 이름
        self.req, self.open_page = None, None                  # 쪽 끝까지 이어진 요구사항 표와 그 쪽
        self.tbl, self.tbl_page = None, None                   # 쪽 끝까지 이어진 일반 표와 그 쪽
        self.letter = None                                     # 마지막으로 나온 '가.' 제목의 (순번, 경로를 바꿔도 되는지)
        self.seen_first = set()                                # 지금까지 나온 표의 첫 행(공백 뺀 글자): 머리 행이 다시 나오는지 보려고
        # 쪽마다 새로 채운다
        self.p, self.page, self.text, self.blocks, self.ids = 0, {}, "", [], {}
        self.toc = False                                       # 목차 쪽인가
        self.inner = []                                        # 이 쪽에서 안쪽 표를 기다리는 자리: [(요구사항, 바깥 표 좌표 목록)]
        self.note = None                                       # 표 바로 위에 따로 적힌 짧은 줄('(단위: …)', 서식 이름): 그 표와 같은 덩어리에 넣는다

    def run(self) -> list[dict]:
        toc_before = False
        for p, page in self.pages.items():
            self.p, self.page, self.text = p, page, page["text"]
            self.blocks = split_forms(self.text, C.blocks_of(self.text))
            self.ids = C.table_ids(page, self.blocks)
            self.toc = toc_before = (is_toc(p, self.text, len(self.pages))
                                     or (toc_before and p <= 10 and len(TOC_LEADER.findall(self.text)) >= 2))
            if self.toc:                         # 목차 쪽은 제목을 '목차'로 두고, 여기의 번호 줄은 제목으로 삼지 않음
                self.flush()
                kept = self.path, self.form
                self.path, self.form = ["목차"], None
            self.inner, self.note = [], None
            for i, (kind, lines) in enumerate(self.blocks):
                if kind == "table":
                    self.table(i, lines)
                else:
                    self.paragraph(i, lines)
            if self.toc:
                self.flush()
                self.path, self.form = kept
        self.flush()
        return self.units

    # ---------- 덩어리 쌓기 ----------

    def flush(self) -> None:
        if self.section:
            self.units.append(unit("section", list(self.section), self.path, form=self.form))
            self.section.clear()

    def add_title(self, row: tuple) -> None:
        """제목 줄 하나를 따로 둔다(뒤 내용에 붙일 수 있게 표시)."""
        self.units.append({**unit("section", [row], self.path, form=self.form), "title": True})

    def add_rest(self, rows: list) -> None:
        """쪽을 넘어온 표의 나머지 행. 사이에 안쪽 표나 글이 끼었으면 순서를 지키려고 따로 둔다."""
        if self.units and self.units[-1] is self.req:
            self.req["rows"] += rows
        else:
            self.units.append(belongs("table", rows, self.req))

    def under_chapter(self, title: str) -> list:
        """큰 제목(장)이 있으면 그 아래에, 없으면 홀로 두는 제목 경로. 앞 번호 제목은 상위로 남기지 않는다."""
        return [x for x in self.path[:1] if is_top(x)] + [title]

    # ---------- 이 쪽의 덩어리 보기 ----------

    def of(self, span: tuple) -> str:
        return self.text[span[0]:span[1]]

    def line(self, j: int, k: int = 0) -> str:
        return self.of(self.blocks[j][1][k])

    def is_text(self, j: int) -> bool:
        return 0 <= j < len(self.blocks) and self.blocks[j][0] == "text"

    def single(self, j: int) -> bool:
        return 0 <= j < len(self.blocks) and len(self.blocks[j][1]) == 1

    def table_follows(self, i: int) -> bool:
        return i + 1 < len(self.blocks) and self.blocks[i + 1][0] == "table"

    def plain_table_follows(self, i: int) -> bool:
        """바로 뒤가 요구사항 번호가 없는 표인가."""
        return self.table_follows(i) and not any(codes_in(self.of(span)) for span in self.blocks[i + 1][1])

    def number_of(self, j: int, k: int = 0) -> int | None:
        """j 번째 문단의 k 번째 줄이 '3. …' 꼴이면 그 번호."""
        if not (self.is_text(j) and k < len(self.blocks[j][1])):
            return None
        m = LIST_NO.match(self.line(j, k).strip())
        return int(m.group(1)) if m else None

    def run_length(self, i: int, no: int) -> int:
        """앞뒤로 번호가 이어지는 한 줄짜리 문단 수(자신 포함)."""
        count = 1
        for step in (-1, 1):
            k = 1
            while self.single(i + step * k) and self.number_of(i + step * k) == no + step * k:
                count, k = count + 1, k + 1
        return count

    def in_numbered_list(self, i: int, lines: list) -> bool:
        """이어지는 번호 목록('10. …' 다음이 '11. …')의 한 항목인가: 제목이 아니라 본문이다."""
        no = self.number_of(i)
        if no is None:
            return False
        return self.number_of(i, 1) == no + 1 if len(lines) > 1 else self.run_length(i, no) >= 3

    def mark_only(self, j: int) -> bool:
        return self.is_text(j) and len(self.blocks[j][1]) == 1 and is_form_head(self.line(j))

    # ---------- 표 ----------

    def table(self, i: int, lines: list) -> None:
        p, text = self.p, self.text
        ids = self.ids.get(i, [])
        rows = [(p, s, e, ids) for s, e in lines]
        boxes = boxes_of(self.page, ids)
        first = self.of(lines[0])
        lead, self.note = self.note, None

        def nested(part: list) -> int:           # 이 행들에 남은 '[표 안의 표]' 자리 수
            return sum(text[a:b].count(NESTED) for _, a, b, _ in part)

        # 앞 쪽 끝까지 이어진 요구사항 표의 나머지인가. 병합 칸 때문에 쪽마다 칸 수가 달라서 칸 수는 보지 않는다
        continued = self.req is not None and i == 0 and self.open_page == p - 1 and "요구사항 분류" not in first
        if any(codes_in(self.of(span)) for span in lines):
            self.flush()
            head, parts = split_requirements(self.pages, rows, continued)
            if head:
                self.add_rest(head)
            waits = [self.req] * nested(head)
            for part, codes in parts:
                self.req = unit("requirement", part, self.path, codes, self.form)
                self.units.append(self.req)
                waits += [self.req] * nested(part)
            self.inner = [(host, boxes) for host in waits]
            self.tbl = None
        elif continued:
            self.add_rest(rows)                          # 쪽을 넘어간 요구사항 표의 나머지
            self.inner = [(self.req, boxes)] * nested(rows)
        elif (at := next((k for k, (_, outer) in enumerate(self.inner) if any(is_inside(x, y) for x in boxes for y in outer)), None)) is not None:
            host = self.inner.pop(at)[0]                 # 요구사항 칸 안에 있던 표: 그 요구사항에 붙인다
            self.units.append(belongs("table", rows, host))
            self.inner += [(host, boxes)] * nested(rows)
            self.tbl = None
        elif (self.tbl is not None and i == 0 and self.tbl_page == p - 1
              and decide_table_boundary(self.pages, self.tbl, first, self.seen_first, p, self.doc_id, self.rules) == "join"):
            self.tbl["rows"] += rows                     # 쪽을 넘어간 일반 표: 칸 수가 같고 새 표의 시작처럼 보이지 않으면 같은 표로 본다
        else:
            self.flush()
            self.tbl = unit("table", ([lead] if lead else []) + rows, self.path, form=self.form)
            self.tbl["lead"] = bool(lead)
            self.units.append(self.tbl)
            self.req = None
        self.seen_first.add(row_key(first))
        if i == len(self.blocks) - 1:
            self.open_page = self.tbl_page = p

    # ---------- 문단 ----------

    def paragraph(self, i: int, lines: list) -> None:
        p = self.p
        if i == 0 and self.req is not None and self.open_page == p - 1 and is_cell_rest(self.text, lines):
            self.units.append(belongs("section", [(p, lines[0][0], lines[-1][1], [])], self.req))     # 앞 쪽 요구사항 칸에서 넘어온 글
            self.tbl, self.inner = None, []
            if len(self.blocks) == 1:
                self.open_page = p
            return
        self.req = self.tbl = None
        self.note, self.inner = None, []

        head = self.of(lines[0]).strip()
        if head == "[OCR]" and len(lines) > 1 and ROMAN.match(self.of(lines[1]).strip()):
            head = self.of(lines[1]).strip()
        top = bool(ROMAN.match(head) or LATIN.match(head)) and (p, lines[0][0]) not in self.skip      # skip = 장 제목이 아닌 큰 번호 줄
        sub = bool(NUM.match(head) or (len(head) < 30 and NUM_NODOT.match(head) and not NOT_TITLE.match(head)))
        if self.starts_form(i, lines, head):
            head = self.open_form(i, lines, head)
            if len(lines) == 1 and self.plain_table_follows(i):
                self.note = (p, lines[0][0], lines[0][1], [])      # 서식 이름 한 줄은 바로 뒤 표에 붙임
                return
        in_list = not top and self.in_numbered_list(i, lines)
        if not self.toc and not in_list and title_key(head) not in self.rules.not_titles and is_heading_text(head, top, sub):
            self.open_heading(i, lines, head, top)

        last = self.of(lines[-1]).strip()
        if self.plain_table_follows(i) and len(last) <= 60 and UNIT_NOTE.search(last):
            self.note = (p, lines[-1][0], lines[-1][1], [])        # 표 바로 위의 '(단위: …)' 줄은 그 표에 붙임
            lines = lines[:-1]
            if not lines:
                return
        if not self.toc and len(lines) == 1 and self.form is None and title_mark(last) == "letter":
            self.letter_title(last)
        last = self.of(lines[-1]).strip()
        if not self.toc and self.table_follows(i) and title_mark(last):       # 표 바로 위의 제목 줄은 표와 함께 움직인다
            if len(lines) > 1:
                self.section.append((p, lines[0][0], lines[-2][1], []))
            self.flush()
            self.add_title((p, lines[-1][0], lines[-1][1], []))
            return
        self.section.append((p, lines[0][0], lines[-1][1], []))

    def starts_form(self, i: int, lines: list, head: str) -> bool:
        """이 문단의 첫 줄이 서식의 시작인가. 서식 표시 줄이 잇달아 나오는 목록과, 긴 문서 앞쪽(목차)의 것은 아니다."""
        if not is_form_head(head) or (self.p <= TOC_PAGES and len(self.pages) > 10):
            return False
        if len(lines) > 1:
            return not is_form_head(self.of(lines[1]))
        return not (self.mark_only(i - 1) or self.mark_only(i + 1))

    def open_form(self, i: int, lines: list, head: str) -> str:
        """서식이 시작됨: 제목 경로를 서식 이름으로 바꾸고 그 이름을 돌려준다."""
        self.flush()
        if FORM_NO.match(head) and self.is_text(i + 1):       # '참고 3' 다음 줄의 이름까지 제목으로
            name = self.line(i + 1).strip()
            head += " " + name if len(name) <= 30 and not SENTENCE.search(name) else ""
        self.form, self.form_head = (self.p, lines[0][0]), head
        self.path = self.under_chapter(head)
        return head

    def open_heading(self, i: int, lines: list, head: str, top: bool) -> None:
        """제목 줄을 만남: 쌓인 문단을 덩어리로 묶고 제목 경로를 바꾼다."""
        if not top and self.number_of(i) == 1 and len(self.section) > 1:       # '3) 별첨' 다음에 '1.'부터 새로 시작: 앞 끝의 제목은 뒤 목록의 것
            tp, ts, te, _ = self.section[-1]
            bp, bs, be, _ = self.section[-2]
            before = self.pages[bp]["text"][bs:be].strip().split("\n")[-1]
            tail = self.pages[tp]["text"][ts:te]
            kind = title_mark(tail) if "\n" not in tail else None
            if kind in ("paren", "letter") and title_mark(before) != kind:
                moved = self.section.pop()
                self.flush()
                self.add_title(moved)
        self.flush()
        if self.letter:
            self.letter = (self.letter[0], True) if not top else None
        if top or DOTTED.match(head):
            self.form = None
        if top:
            self.path = [head]
            if chapter_no(head) is not None:
                self.tops.append((self.p, lines[0][0], chapter_no(head)))
        elif self.form is not None and self.form_head in self.path:       # 서식 안의 번호 줄은 서식 이름 아래에 둠
            self.path = self.path[:self.path.index(self.form_head) + 1] + [head]
        else:                                                             # 큰 제목이 없는 문서는 앞 번호 제목을 상위로 남기지 않음
            self.path = self.under_chapter(head)

    def letter_title(self, last: str) -> None:
        """'바.' 아래 '1.~13.'이 나온 뒤의 '사.': 번호 제목이 끝나고 상위 순서로 돌아온 것이므로 경로를 바꾼다."""
        k = LETTERS.index(last[0])
        if self.letter and self.letter[1] and (k == self.letter[0] + 1 or k > self.letter[0] and self.path and title_mark(self.path[-1]) == "letter"):
            self.flush()
            self.path = self.under_chapter(last)
        self.letter = (k, self.path[-1:] == [last])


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
    for a, b in C.cut_span(text, start, e, room - (label - s) - 2, even=True, recursive=True):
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


def split_table(pages: dict, rows: list, limit: int, keep_n: list[int], whole: int = 0) -> list[tuple[list, list]]:
    """표를 limit 이하 조각으로 나눈다. keep_n 번째 행을 조각마다 반복한다. -> [(span, 표 ID)]"""
    keep = [rows[i] for i in keep_n]
    whole = max(whole, limit)                                 # 머리 행·긴 행을 통째로 둘 때의 상한
    while keep and sum(map(row_size, keep)) > (whole - 500 if whole > limit else limit // 3):
        keep.pop()
    kept_size = sum(map(row_size, keep))
    room = limit - kept_size
    if whole > limit and room < 500 and kept_size > limit // 3:  # 머리 행이 길면 행을 담을 자리를 500자 확보
        room = min(500, whole - kept_size)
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
            if whole > limit and kept_size + size <= whole:     # 머리 행과 함께 통째로 둘 수 있다
                rows_in = in_order(keep + [r])
                parts.append(("done", (segs_of(rows_in, "\n"), ids_of(rows_in))))
            else:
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
    atoms = [(p, a, b) for p, s, e, _ in rows for a, b in C.cut_span(pages[p]["text"], s, e, limit, even=True, recursive=True)]
    glued = []                                                  # 제목 줄은 바로 뒤 문단과 한 덩어리로 묶어 나눈다
    for p, a, b in atoms:
        seg = ("\n\n", p, a, b)
        if glued and title_mark(C.render(pages, glued[-1][-1:])) and C.size(glued[-1]) + 2 + b - a <= limit:
            glued[-1].append(seg)
        else:
            glued.append([seg])
    parts, cur = [], []
    for g in glued:                                             # 먼저 앞에서부터 채워 조각 수를 정한다
        if cur and C.size(cur) + 2 + C.size(g) > limit:
            parts.append(cur)
            cur = []
        cur = cur + g
    if cur:
        parts.append(cur)
    if len(parts) >= 2 and len(glued) > len(parts):             # 같은 조각 수 안에서 길이가 고르게 되도록 다시 나눈다
        cuts = balanced([C.size(g) + 2 for g in glued], limit + 2, len(parts))
        if cuts:
            parts = [[s for g in glued[x:y] for s in g] for x, y in cuts]
    return [(x, []) for x in parts]


def header(info: dict, path: list, codes: list) -> str:
    label = " > ".join(path)
    if len(label) > 60 and len(path) >= 2:      # 길면 위 칸을 줄이고 마지막 제목은 그대로 둠
        label = " > ".join([x[:14] for x in path[:-1]] + [path[-1]])
    head = f"[{info['doc_id']} | {info['org'][:30]} | {info['biz'].strip()[:100]} | {label[:90] or '-'}"
    if codes:
        head += " | " + ", ".join(codes[:3])
    return head.replace("\n", " ") + "]"


def length(info: dict, path: list, codes: list, *bodies: list) -> int:
    """머리와 본문들(빈 줄로 이음)을 합친 청크의 길이."""
    return len(header(info, path, codes)) + 1 + sum(C.size(b) for b in bodies) + 2 * (len(bodies) - 1)


def glue(a: list, b: list) -> list:
    """두 span 묶음을 빈 줄을 사이에 두고 잇는다."""
    return a + [("\n\n", *b[0][1:])] + b[1:]


def attach_small(info: dict, pages: dict, pieces: list, mx: int, mx_req: int, small: int = C.SMALL) -> list:
    """제목·도입 문장처럼 본문이 짧은 조각은 뒤(안 되면 앞) 청크에 붙인다. 붙인 뒤에도 상한을 지킨다."""
    def is_tail(x: dict) -> bool:               # 앞 요구사항 표 뒤에 이어지는 글머리표 문장
        t = C.render(pages, x["segs"]).strip()
        return bool(re.match(r"[❍○●◦•▪※]", t) and re.search(r"(다|함|음|것|제출|요망)\s*[.。]?$", t))

    def has_title(x: dict) -> bool:             # 다음 절의 제목이 섞인 글
        t = C.render(pages, x["segs"]).strip()
        return any(title_mark(line) in ("num", "paren", "letter") for line in t.split("\n"))

    def join(first: dict, second: dict, host: dict) -> dict | None:
        if host is first and host["type"] == "requirement" and has_title(second):      # 앞 요구사항에 다음 절을 붙이지 않는다
            return None
        cap = mx_req if host["type"] == "requirement" else mx
        if min(C.size(first["segs"]), C.size(second["segs"])) < small:     # 200자 미만 조각을 붙일 때만 긴 행과 같은 상한까지 허용
            cap = max(cap, long_row_limit(mx, mx_req))
        if length(info, host["path"], host["codes"], first["segs"], second["segs"]) > cap or (first["path"] == ["목차"]) != (second["path"] == ["목차"]) or (first["form"] != second["form"] and min(C.size(first["segs"]), C.size(second["segs"])) >= small):
            return None
        kind = host["type"] if host["type"] == "requirement" or first["type"] == second["type"] else "mixed"
        other = second if host is first else first
        if len(other["path"]) == len(host["path"]) >= 1 and other["path"] != host["path"] and "requirement" != host["type"] \
                and other["path"][:-1] == host["path"][:-1]:
            if min(C.size(first["segs"]), C.size(second["segs"])) >= 40:      # 두 절의 내용이 다 있으면 제목을 함께 적음
                host = {**host, "path": merge_path(first["path"], second["path"])}
            elif C.size(other["segs"]) > C.size(host["segs"]):                # 한쪽이 제목 줄뿐이면 내용이 긴 쪽
                host = {**host, "path": other["path"]}
            if length(info, host["path"], host["codes"], first["segs"], second["segs"]) > cap:
                return None
        return {**host, "type": kind, "tids": sorted({*first["tids"], *second["tids"]}),
                "segs": glue(first["segs"], second["segs"])}

    out, i = [], 0
    pieces = list(pieces)
    for k in range(len(pieces) - 2, -1, -1):                    # 제목 줄은 뒤 내용에 먼저 붙인다
        if pieces[k]["title"] and C.size(pieces[k]["segs"]) < small and (joined := join(pieces[k], pieces[k + 1], pieces[k + 1])):
            pieces[k:k + 2] = [joined]
    while i < len(pieces):
        x = pieces[i]
        if (x["type"] != "requirement" and not x["part"] and C.size(x["segs"]) < small and x["path"] != ["목차"]
                and i + 1 < len(pieces) and pieces[i + 1]["path"] == ["목차"]):
            j = next((k for k in range(i + 1, len(pieces)) if pieces[k]["path"] != ["목차"]), None)
            if j is not None and (joined := join(x, pieces[j], pieces[j])):
                out.append(joined)
                del pieces[j]
                i += 1
                continue
        if x["type"] != "requirement" and not x["part"] and C.size(x["segs"]) < small:
            if out and out[-1]["type"] == "requirement" and is_tail(x) and (joined := join(out[-1], x, out[-1])):
                out[-1] = joined
                i += 1
                continue
            # 다음 조각이 다른 장이고 앞 조각이 같은 장이면 앞에 먼저 붙인다(장 끝의 짧은 절이 다음 장 제목을 달지 않게)
            back_first = (out and i + 1 < len(pieces) and x["path"][:1] == out[-1]["path"][:1]
                          and x["path"][:1] != pieces[i + 1]["path"][:1] and out[-1]["type"] != "requirement")
            if back_first and (joined := join(out[-1], x, out[-1])):
                out[-1] = joined
                i += 1
                continue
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
    rows, host = u["rows"], u["of"]
    if host is not None:                                        # 요구사항에 딸린 표: 칸 안의 표였으면 그 머리 행
        return [0] if NESTED in "".join(pages[p]["text"][s:e] for p, s, e, _ in host["rows"]) and len(rows) > 1 else []
    if u["type"] == "requirement":                              # 번호 행과 명칭 행
        texts = [pages[p]["text"][s:e] for p, s, e, _ in rows]
        keep = [next(i for i, t in enumerate(texts) if codes_in(t))]
        keep += [i for i, t in enumerate(texts[:6]) if re.search(r"명\s*칭|요구사항\s*명", t) and i not in keep][:1]
        return sorted(keep)
    return [0, 1] if u.get("lead") else [0]                     # 표 위 안내 줄이 있으면 그 줄과 머리 행


def split_unit(info: dict, pages: dict, u: dict, mx: int, mx_req: int) -> tuple[list, int]:
    """덩어리 하나를 상한 이하 조각으로 나눈다. -> ([(span, 표 ID)], 조각 본문의 상한)"""
    req = u["type"] == "requirement" or u["of"] is not None
    head_room = len(header(info, u["path"], u["codes"])) + 1
    limit = (mx_req if req else mx) - head_room
    rows = u["rows"]
    if u["type"] == "section":
        return split_section(pages, rows, limit), limit
    segs = segs_of(rows, "\n")
    if C.size(segs) <= limit:
        return [(segs, ids_of(rows))], limit
    return split_table(pages, rows, limit, repeated_rows(pages, u), long_row_limit(mx, mx_req) - head_room), limit


def parent_of(info: dict, u: dict, n_parts: int, number: Counter) -> str | None:
    """조각들을 묶는 부모 ID. 요구사항은 번호로, 나뉜 표·본문은 순번으로 짓고, 딸린 덩어리는 요구사항의 것을 쓴다."""
    if u["of"] is not None:
        return u["of"]["parent"]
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
        host = u["of"]
        req = u["type"] == "requirement" or host is not None
        parts, limit = split_unit(info, pages, u, mx, mx_req)
        parent = u["parent"] = parent_of(info, u, len(parts), number)
        if host is not None and len(parts) == 1 and pieces and pieces[-1]["parent"] == parent:      # 들어갈 자리가 있으면 그 요구사항 청크에 함께 담는다
            back, (segs, tids) = pieces[-1], parts[0]
            if length(info, back["path"], back["codes"], back["segs"], segs) <= mx_req:
                back["segs"] = glue(back["segs"], segs)
                back["tids"] = sorted({*back["tids"], *tids})
                continue
        many = len(parts) if len(parts) > 1 else None
        for k, (segs, tids) in enumerate(parts):
            pieces.append({"type": "requirement" if req else u["type"], "title": u["title"], "segs": segs, "tids": tids, "path": u["path"], "codes": u["codes"], "form": u["form"],
                           "long": u["type"] == "table" and C.size(segs) > limit,
                           "parent": parent, "part": k + 1 if many else None, "n_parts": many})
    return pieces


def renumber_requirement_parts(pieces: list) -> None:
    """딸린 덩어리까지 넣어 요구사항의 조각 번호를 다시 매긴다."""
    groups = {}
    for x in pieces:
        if x["type"] == "requirement":
            groups.setdefault(x["parent"], []).append(x)
    for group in groups.values():
        for k, x in enumerate(group):
            x["part"], x["n_parts"] = (k + 1, len(group)) if len(group) > 1 else (None, None)


def merge_neighbors(info: dict, pieces: list, mx: int) -> list:
    """같은 큰 제목 아래 붙어 있는 작은 본문·표는 상한 안에서 합친다 (요구사항과 나뉜 표 조각은 그대로)."""
    merged = []
    for i, x in enumerate(pieces):
        m = merged[-1] if merged else None
        if x["title"] and m and i + 1 < len(pieces):            # 제목 줄을 앞에 붙이는 것은 뒤 내용까지 함께 들어갈 때만
            y = pieces[i + 1]
            if (y["type"] == "requirement" or y["part"] or y.get("long") or m["path"][:2] != y["path"][:2] or m["form"] != y["form"]
                    or length(info, m["path"], [], m["segs"], x["segs"], y["segs"]) > mx):
                merged.append(dict(x))
                continue
        if (m and "requirement" not in (m["type"], x["type"]) and not x["part"] and not m["part"]
                and m["path"][:2] == x["path"][:2] and m["form"] == x["form"]
                and not m.get("long") and not x.get("long")
                and length(info, m["path"], [], m["segs"], x["segs"]) <= mx):
            m["segs"] = glue(m["segs"], x["segs"])
            m["tids"] = sorted({*m["tids"], *x["tids"]})
            if C.size(x["segs"]) >= 40:                         # 다른 소제목의 내용이 들어오면 제목을 함께 적는다
                path = merge_path(m["path"], x["path"])
                m["path"] = path if length(info, path, [], m["segs"]) <= mx else m["path"][:-1] or m["path"]
            m["title"] = False
            if x["type"] != m["type"]:
                m["type"] = "mixed"
            continue
        merged.append(dict(x))
    return merged


def to_chunks(info: dict, pages: dict, pieces: list, mx: int) -> list:
    """조각마다 머리를 붙여 청크 기록으로 만들고, 똑같은 청크는 합친 뒤 번호를 매긴다."""
    out = []
    for x in pieces:
        body = C.render(pages, x["segs"])
        text = header(info, x["path"], x["codes"]) + "\n" + body
        extra = {"long_row": True} if x["type"] != "requirement" and len(text) > mx else {}
        out.append((body, C.record(info, pages, x["segs"], {**extra,
            "chunk_type": x["type"], "heading_path": x["path"], "req_codes": x["codes"], "parent_id": x["parent"],
            "part": x["part"], "n_parts": x["n_parts"], "table_ids": x["tids"],
            "text": text, "n_chars": len(text), "method": METHOD})))
    chunks = C.dedup(out)
    for i, c in enumerate(chunks):
        c["chunk_id"] = f"{info['doc_id']}#{i:04d}"
    return chunks


def chunk_doc(info: dict, pages: dict, mx: int = MAX, mx_req: int = MAX_REQ, rules: Rules | None = None) -> list:
    """문서 하나를 청크로: 덩어리 만들기 -> 상한에 맞춰 나누기 -> 작은 조각 합치기 -> 청크 기록."""
    pieces = cut_units(info, pages, collect(pages, info["doc_id"], rules), mx, mx_req)
    renumber_requirement_parts(pieces)
    pieces = move_class_rows(info, pages, pieces, mx_req)
    pieces = merge_neighbors(info, pieces, mx)
    pieces = attach_small(info, pages, pieces, mx, mx_req)
    return to_chunks(info, pages, pieces, mx)


def main(root: Path, mx: int = MAX, mx_req: int = MAX_REQ, require_overrides: bool = True, override_file: Path | None = None) -> Path:
    """기본은 판정 파일이 필수: 못 찾으면 FileNotFoundError(판정 없이 다른 청크가 조용히 만들어지는 것을 막는다). 판정 없는 실험 실행은 require_overrides=False 를 명시할 때만."""
    path = root / C.OUT / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    rules = load_rules(override_file, require_overrides)
    print("검수 판정 파일:", rules.override_file.name if rules.override_file else "없음", "| 판정", len(rules.overrides), "건")
    docs = C.load(root)
    C.REMOVED.clear()
    chunks = [c for info, pages in docs for c in chunk_doc(info, pages, mx, mx_req, rules)]
    print(C.write(path, chunks), "| 유형", dict(Counter(c["chunk_type"] for c in chunks)))
    log = root / C.OUT / "chunk_table_boundary_log.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["doc_id", "next_page", "auto", "decision", "source", "reason", "auto_reason", "input_sha256"])
    w.writeheader()
    w.writerows(rules.log)
    C.replace_file(log, buf.getvalue(), encoding="utf-8-sig", newline="")
    record = {
        "입력_sha256": {n: hashlib.sha256((root / n).read_bytes()).hexdigest()[:16] for n in (C.INPUT, C.META)},
        "문서": len(docs), "쪽": sum(len(pages) for _, pages in docs),
        "건너뛴_중복_문서": sorted(d for info, _ in docs for d in info["duplicate_doc_ids"]),
        "청크": len(chunks), "중복_합침": C.REMOVED["중복 합침"],
        "긴_표_청크": sum(bool(c.get("long_row")) for c in chunks),
        "목차_청크": sum(c["heading_path"] == ["목차"] for c in chunks),
        "출력_sha256": hashlib.sha256(path.read_bytes()).hexdigest()[:16],
    }                                                  # 시각을 넣지 않아 다시 돌려도 같은 파일이 된다
    C.replace_file(path.with_name("run_log.json"), json.dumps(record, ensure_ascii=False, indent=1))
    print("표 경계 판정", len(rules.log), dict(Counter((r["decision"], r["source"]) for r in rules.log)))
    return path


if __name__ == "__main__":
    a = sys.argv
    main(Path(a[1]), *map(int, a[2:4]), override_file=configured_override_file())
