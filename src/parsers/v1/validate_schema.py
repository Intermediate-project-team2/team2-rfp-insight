"""파싱 결과 JSONL 스키마 검증 (Pydantic).

사용: python -I -X utf8 src/parsers/v1/validate_schema.py <데이터 폴더>
대상: data/parsed/pages.jsonl, data/parsed/pages_clean.jsonl, data/parsed/tables.jsonl
출력: data/parsed/schema_validation.md (요약), data/parsed/schema_failures.csv (실패 레코드)
주의: 스키마 통과는 '형식이 맞다'는 뜻이지 '원본과 내용이 같다'는 뜻이 아니다.
      내용 정확성은 원본 PDF 대조로 따로 확인한다.
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import List

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402

CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
TABLE_ID = re.compile(r"^\d{3}_p\d{3,4}_t\d{2,3}$")


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    doc: str = Field(min_length=1)
    page: int = Field(ge=1)
    text: str

    @field_validator("text")
    @classmethod
    def no_ctrl(cls, v):
        if CTRL.search(v):
            raise ValueError("제어문자 포함")
        return v


class RawPage(BaseModel):
    """원본 추출본: 제어문자는 정제 단계에서 없애므로 여기서는 허용."""
    model_config = ConfigDict(extra="forbid", strict=True)
    doc: str = Field(min_length=1)
    page: int = Field(ge=1)
    text: str


class Table(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    table_id: str
    doc: str = Field(min_length=1)
    page: int = Field(ge=1)
    bbox: List[float] = Field(min_length=4, max_length=4)
    n_rows: int = Field(ge=1)
    n_cols: int = Field(ge=1)
    html: str
    text: str
    method: str

    @field_validator("table_id")
    @classmethod
    def id_form(cls, v):
        if not TABLE_ID.match(v):
            raise ValueError("table_id 형식 오류")
        return v

    @field_validator("bbox")
    @classmethod
    def bbox_ok(cls, v):
        if not (v[0] < v[2] and v[1] < v[3]):
            raise ValueError("bbox 좌표 순서 오류")
        return v


class TagCounter(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tr = 0
        self.span = False
        self.stack = []
        self.bad = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.tr += 1
        if tag in ("td", "th") and any(k == "rowspan" and v and int(v) > 1 for k, v in attrs):
            self.span = True
        if tag in ("table", "tr", "td", "th"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in ("table", "tr", "td", "th"):
            if not self.stack or self.stack.pop() != tag:
                self.bad = True


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            try:
                yield no, json.loads(line), None
            except json.JSONDecodeError as e:
                yield no, None, f"JSON 문법 오류: {e}"


def read_records(root: Path, name: str, model, fails: list) -> tuple:
    """파일 하나를 모델로 검사한다. (통과한 [(줄 번호, 레코드)], 레코드 수, 통과 수). 실패는 fails 에 더한다."""
    n = ok = 0
    recs = []
    for no, d, err in read_jsonl(root / P.PARSED / name):
        n += 1
        if err:
            fails.append((name, no, "", err))
            continue
        try:
            recs.append((no, model(**d)))
            ok += 1
        except ValidationError as e:
            for er in e.errors():
                fails.append((name, no, f"{d.get('doc','')}|{d.get('page','')}",
                              f"{'.'.join(map(str, er['loc']))}: {er['msg']}"))
    return recs, n, ok


def check_pages(name: str, recs: list, fails: list) -> set:
    """(doc,page) 중복, 문서별 쪽 번호 1..N 연속, 문서 수를 본다. (doc,page) 집합을 돌려준다."""
    seen = Counter((r.doc, r.page) for _, r in recs)
    for (doc, pg), c in seen.items():
        if c > 1:
            fails.append((name, 0, f"{doc}|{pg}", "(doc,page) 중복"))
    by = defaultdict(list)
    for _, r in recs:
        by[r.doc].append(r.page)
    for doc, ps in by.items():
        if sorted(set(ps)) != list(range(1, max(ps) + 1)):
            fails.append((name, 0, doc, "쪽 번호가 1..N 연속이 아님"))
    if len(by) != 100:
        fails.append((name, 0, "", f"문서 수 {len(by)} (기대 100)"))
    return set(seen)


def check_tables(tables: list, page_keys: set, fails: list) -> None:
    """table_id 유일, 표가 가리키는 쪽, table_id 의 쪽 번호, HTML 태그 짝, <tr> 수를 본다."""
    ids = Counter(t.table_id for _, t in tables)
    for tid, c in ids.items():
        if c > 1:
            fails.append(("tables.jsonl", 0, tid, "table_id 중복"))
    for no, t in tables:
        if (t.doc, t.page) not in page_keys:
            fails.append(("tables.jsonl", no, t.table_id, "표가 가리키는 (doc,page)가 pages에 없음"))
        if t.table_id.split("_")[1] != f"p{t.page:03d}" and t.table_id.split("_")[1] != f"p{t.page:04d}":
            fails.append(("tables.jsonl", no, t.table_id, "table_id의 쪽 번호와 page가 다름"))
        tc = TagCounter()
        tc.feed(t.html)
        if tc.bad or tc.stack:
            fails.append(("tables.jsonl", no, t.table_id, "HTML 태그 짝이 안 맞음"))
        # 병합 셀(rowspan)이 행을 덮으면 <tr>가 n_rows보다 적을 수 있음. 많거나, 적은데 병합이 없으면 오류.
        if tc.tr > t.n_rows or (tc.tr < t.n_rows and not tc.span):
            fails.append(("tables.jsonl", no, t.table_id, f"<tr> {tc.tr}개와 n_rows {t.n_rows}가 맞지 않음"))


def write_failures(root: Path, fails: list) -> None:
    with open(root / P.SCHEMA_FAILURES, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["파일", "줄", "문서|쪽 또는 id", "사유"])
        w.writerows(fails)


def report_lines(summary: list, fails: list) -> list:
    """보고서(schema_validation.md)의 줄들. summary: [(파일, 레코드 수, 통과 수)]"""
    kinds = Counter((a, re.sub(r"\d+", "N", d)) for a, _, _, d in fails)
    lines = ["# 파싱 결과 스키마 검증", "",
             "도구: Pydantic v2 (extra=forbid, strict). 형식 검사이며 내용 정확성은 보장하지 않음.", "",
             "| 파일 | 레코드 | 형식 통과 |", "|---|---|---|"]
    for name, n, ok in summary:
        lines.append(f"| {name} | {n:,} | {ok:,} |")
    lines += ["", f"교차 검사 포함 실패 항목: **{len(fails):,}건** (`{P.SCHEMA_FAILURES}`)", ""]
    if kinds:
        lines += ["| 파일 | 사유(숫자는 N으로 묶음) | 건수 |", "|---|---|---|"]
        for (a, d), c in kinds.most_common():
            lines.append(f"| {a} | {d} | {c:,} |")
    lines += ["", "검사 항목: 필수 필드·자료형·예상 밖 필드, page≥1, 문서별 쪽 번호 1..N 연속, 문서 100개,",
              "(doc,page) 유일, pages와 pages_clean 쪽 집합 동일, 정제본 제어문자 없음(원본은 허용), table_id 형식·유일,",
              "bbox 좌표 순서, 표가 가리키는 쪽 존재, HTML 태그 짝, `<tr>` 수 ≤ n_rows(적으면 rowspan 필요).",
              "", "검사하지 않은 것: 청크 파일(현재 범위 밖), OCR 글자의 정확성, 원본 대조."]
    return lines


def main(root: Path) -> None:
    fails = []  # (파일, 줄, 키, 사유)
    summary, records = [], {}
    for name, model in (("pages.jsonl", RawPage), ("pages_clean.jsonl", Page), ("tables.jsonl", Table)):
        records[name], n, ok = read_records(root, name, model, fails)
        summary.append((name, n, ok))
    keys = {name: check_pages(name, records[name], fails) for name in ("pages.jsonl", "pages_clean.jsonl")}
    if keys["pages.jsonl"] != keys["pages_clean.jsonl"]:
        fails.append(("pages_clean.jsonl", 0, "", "pages와 pages_clean의 (doc,page) 집합이 다름"))
    check_tables(records["tables.jsonl"], keys["pages_clean.jsonl"], fails)
    write_failures(root, fails)
    lines = report_lines(summary, fails)
    (root / P.SCHEMA_VALIDATION).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
