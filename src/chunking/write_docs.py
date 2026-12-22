"""청킹 문서 만들기: 스키마 검증, 점검 목록, 검수용 표본, README, 해시.

파싱 최종본 폴더의 문서(README·검증보고서·스키마검증·검수용·점검 목록)에 대응하는 청킹 문서를 만든다.
청크 파일과 검사 결과(chunk_check.json, chunk_sample_check.json)를 읽기만 한다. 청크 본문은 chunk_review_sample.md 에만 들어간다.
사용: python -I -X utf8 src/chunking/write_docs.py <프로젝트 루트>
출력: data/processed/chunk_schema_validation.md, chunk_review_list.csv, chunk_review_sample.md, README.md, (chunk_validation.md 에 해시 절)
"""
import csv
import hashlib
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

FILES = {"기준(1000/200)": "baseline_1000_200.jsonl", "구조 기반": "structure_chunks.jsonl"}
ID = re.compile(r"R\d{3}#\d{4}$")
DOC = re.compile(r"R\d{3}$")
TABLE = re.compile(r"R\d{3}_p\d{3}_t\d{2}$")


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    chunk_id: str
    doc_id: str
    doc: str
    file_name: str
    org: str
    biz: str
    duplicate_doc_ids: list[str]
    duplicate_file_names: list[str]
    page_start: int
    page_end: int
    pages: list[int]
    table_ids: list[str]
    text: str
    n_chars: int
    method: str
    spans: list[tuple[str, int, int, int]]
    also_pages: Optional[list[int]] = None
    also_spans: Optional[list[tuple[str, int, int, int]]] = None

    @field_validator("chunk_id")
    @classmethod
    def _id(cls, v):
        assert ID.match(v), "chunk_id 형식"
        return v

    @field_validator("doc_id")
    @classmethod
    def _doc(cls, v):
        assert DOC.match(v), "doc_id 형식"
        return v

    @field_validator("table_ids")
    @classmethod
    def _tables(cls, v):
        assert all(TABLE.match(t) for t in v), "table_id 형식"
        assert len(set(v)) == len(v), "table_id 중복"
        return v

    @model_validator(mode="after")
    def _cross(self):
        assert self.chunk_id.split("#")[0] == self.doc_id, "chunk_id 와 doc_id 불일치"
        assert 1 <= self.page_start <= self.page_end, "쪽 범위"
        assert self.pages == sorted(set(self.pages)) and self.pages[0] == self.page_start and self.pages[-1] == self.page_end, "pages 와 쪽 범위"
        assert self.n_chars == len(self.text), "n_chars 가 글자 수와 다름"
        assert self.spans and all(0 <= s < e and p in self.pages for _, p, s, e in self.spans), "spans 범위"
        assert (self.also_pages is None) == (self.also_spans is None), "also_pages·also_spans 짝"
        return self


class BaseChunk(Base):
    pass


class StructChunk(Base):
    chunk_type: Literal["requirement", "table", "section", "mixed"]
    heading_path: list[str]
    req_codes: list[str]
    parent_id: Optional[str]
    part: Optional[int]
    n_parts: Optional[int]

    @model_validator(mode="after")
    def _struct(self):
        assert (self.part is None) == (self.n_parts is None), "part·n_parts 짝"
        assert self.part is None or 1 <= self.part <= self.n_parts, "part 범위"
        assert self.chunk_type != "requirement" or self.req_codes, "요구사항 청크에 번호 없음"
        assert self.text.startswith(f"[{self.doc_id} | "), "머리말 형식"
        return self


def load_chunks(path: Path):
    with open(path, encoding="utf-8") as f:
        return [line for line in f]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def schema(root: Path):
    table_ids = set()
    with open(root / "파싱_최종본" / "tables.jsonl", encoding="utf-8") as f:
        for line in f:
            table_ids.add(json.loads(line)["table_id"])
    docs = {i["doc_id"]: len(p) for i, p in C.load(root)}
    rows, fails, cross = [], [], {}
    for name, file in FILES.items():
        model = StructChunk if name == "구조 기반" else BaseChunk
        lines = load_chunks(root / "data" / "processed" / file)
        ok, chunks = 0, []
        for n, line in enumerate(lines, 1):
            try:
                c = model.model_validate_json(line, strict=True)
                chunks.append(c)
                ok += 1
            except ValidationError as e:
                raw = json.loads(line)
                fails.append((name, raw.get("chunk_id", f"{n}번째 줄"), "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())[:200]))
        # 교차 검사
        x = Counter()
        ids = Counter(c.chunk_id for c in chunks)
        x["chunk_id 중복"] = sum(v - 1 for v in ids.values())
        per_doc = defaultdict(list)
        for c in chunks:
            per_doc[c.doc_id].append(int(c.chunk_id.split("#")[1]))
        x["문서 수가 98이 아님"] = int(len(per_doc) != len(docs))
        x["문서 안 청크 번호가 0부터 이어지지 않는 문서"] = sum(sorted(v) != list(range(len(v))) for v in per_doc.values())
        x["표 ID 가 파싱 표 목록에 없음"] = sum(t not in table_ids for c in chunks for t in c.table_ids)
        x["쪽이 문서 쪽 수를 넘음"] = sum(c.page_end > docs[c.doc_id] for c in chunks)
        if name == "구조 기반":
            g = defaultdict(list)
            for c in chunks:
                if c.parent_id:
                    g[c.parent_id].append(c)
            bad = [k for k, v in g.items() if any(c.part for c in v) and
                   sorted(c.part for c in v if c.part) != list(range(1, next(c.n_parts for c in v if c.part) + 1))]
            x["조각 번호가 1..n 으로 이어지지 않는 묶음"] = len(bad)
            cross["조각 번호 불연속 묶음"] = bad
        rows.append((name, len(lines), ok, x))
        cross[name] = x
    return rows, fails, cross


def write_schema(root: Path) -> dict:
    rows, fails, cross = schema(root)
    out = ["# 청크 스키마 검증", "",
           "도구: Pydantic v2 (extra=forbid, strict). 형식 검사이며 내용 정확성은 보장하지 않음. 내용 대조는 `chunk_validation.md`(전수)와 `chunk_sample_check.md`(표본).", "",
           "| 파일 | 레코드 | 형식 통과 |", "|---|---|---|"]
    out += [f"| {FILES[n]} | {t:,} | {ok:,} |" for n, t, ok, _ in rows]
    out += ["", f"형식 실패 항목: **{len(fails)}건**" + (" (`chunk_schema_failures.csv`)" if fails else ""), "",
            "교차 검사:", "", "| 항목 | " + " | ".join(n for n, *_ in rows) + " |", "|---|" + "---|" * len(rows)]
    keys = list(dict.fromkeys(k for *_, x in rows for k in x))
    out += [f"| {k} | " + " | ".join(f"{x.get(k, '-') if k in x else '-'}" for *_, x in rows) + " |" for k in keys]
    bad = cross.get("조각 번호 불연속 묶음", [])
    if bad:
        out += ["", f"조각 번호가 이어지지 않는 묶음 {len(bad)}개(`chunk_review_list.csv`): 똑같은 글의 조각을 하나로 합친 때문으로 보이나 하나씩 원인을 확인하지는 않았다. 글자 누락은 아니다(누락 글자 0은 `chunk_validation.md`)."]
    out += ["", "검사 항목: 필수 필드·자료형·예상 밖 필드, chunk_id·doc_id·table_id 형식, chunk_id 의 문서 번호와 doc_id 일치, page_start≤page_end와 pages 정렬·범위,",
            "n_chars=글자 수, spans 범위, also_pages·also_spans 짝, (구조) chunk_type 값, part≤n_parts, 요구사항 청크에 번호, 머리말 형식,",
            "chunk_id 유일·문서별 0부터 연속, 표 ID 가 `파싱_최종본/tables.jsonl` 에 있음, 쪽이 문서 쪽 수 이내, 조각 번호 연속.", "",
            "검사하지 않은 것: 글 내용의 정확성(별도 검사), 제목 경로가 맞는지, 검색 성능."]
    (root / "data" / "processed" / "chunk_schema_validation.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    if fails:
        with open(root / "data" / "processed" / "chunk_schema_failures.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["방식", "chunk_id", "사유"])
            w.writerows(fails)
    return {"fails": len(fails), "bad_groups": bad, "rows": [(n, t, ok) for n, t, ok, _ in rows]}


def write_list(root: Path, bad_groups: list) -> dict:
    """사람이 볼 곳 목록. 청크 번호·쪽·길이만 적는다(원문 없음)."""
    chunks = C.read_jsonl(root / "data" / "processed" / FILES["구조 기반"])
    rows = []
    for c in chunks:
        body = c["text"].split("\n", 1)[1] if "\n" in c["text"] else ""
        if len(body) < 50:
            rows.append(("본문 50자 미만", c))
        if c["page_end"] - c["page_start"] >= 2:
            rows.append(("3쪽 이상에 걸침", c))
        if not c["heading_path"]:
            rows.append(("제목 경로 없음", c))
    g = {c["parent_id"] for c in chunks if c["parent_id"] in bad_groups}
    rows += [("조각 번호 불연속", c) for c in chunks if c["parent_id"] in g]
    path = root / "data" / "processed" / "chunk_review_list.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["사유", "chunk_id", "문서", "쪽", "청크 유형", "글자 수"])
        for why, c in sorted(rows, key=lambda r: (r[0], r[1]["chunk_id"])):
            w.writerow([why, c["chunk_id"], c["doc_id"], f"{c['page_start']}-{c['page_end']}", c["chunk_type"], c["n_chars"]])
    return dict(Counter(w for w, _ in rows))


def write_review(root: Path) -> int:
    """눈으로 검사하는 자료: 표본 쪽마다 구조 기반 청크를 쪽 순서로 적는다. 원문이 들어 있어 GitHub 에 올리지 않는다."""
    S = json.loads((root / "data" / "processed" / "chunk_sample_check.json").read_text(encoding="utf-8"))
    by = defaultdict(list)
    for c in C.read_jsonl(root / "data" / "processed" / FILES["구조 기반"]):
        by[c["doc_id"]].append(c)
    out = ["# 검수용 청크 표본 (구조 기반)", "",
           f"**원문이 들어 있습니다. GitHub·노션에 올리지 않습니다.** 시드 {S['시드']}로 뽑은 문서 {len(S['문서'])}개, 쪽 {S['표본 쪽 수']}개. "
           "쪽마다 그 쪽에 걸친 청크를 `chunk_id`·유형·쪽·글자 수와 함께 적었습니다. 원본 쪽은 `파싱_최종본/검수용_md_pdf/` 의 PDF와 견주세요.", ""]
    n = 0
    for d in S["문서"]:
        out.append(f"## {d}")
        for p in S["쪽"][d]:
            near = [c for c in by[d] if p in c["pages"] or p in c.get("also_pages", [])]
            out.append(f"### {d} {p}쪽 — 청크 {len(near)}개")
            for c in near:
                n += 1
                out += [f"**{c['chunk_id']}** · {c['chunk_type']} · {c['page_start']}-{c['page_end']}쪽 · {c['n_chars']}자 · 표 {len(c['table_ids'])}개", "", "```text", c["text"], "```", ""]
    T = json.loads((root / "data" / "processed" / "chunk_type_samples.json").read_text(encoding="utf-8"))
    byid = {c["chunk_id"]: c for d in by.values() for c in d}
    out += ["", "# 유형별 표본 (시드 고정, 유형마다 10개)", ""]
    for kind, ids in T["유형별 표본"].items():
        out.append(f"## {kind}")
        for i in ids:
            c = byid[i]
            out += [f"**{c['chunk_id']}** · {c['chunk_type']} · {c['page_start']}-{c['page_end']}쪽 · {c['n_chars']}자 · 조각 {c['part']}/{c['n_parts']}", "", "```text", c["text"], "```", ""]
    (root / "data" / "processed" / "chunk_review_sample.md").write_text("\n".join(out), encoding="utf-8")
    return n


def write_hash(root: Path) -> None:
    p = root / "data" / "processed" / "chunk_validation.md"
    s = p.read_text(encoding="utf-8")
    s = re.split(r"\n## 입력·산출물 해시", s)[0].rstrip() + "\n"
    inp = root / C.INPUT
    lines = ["", "## 입력·산출물 해시 (sha256 앞 16자)", "",
             f"- {C.INPUT}: {sha(inp)} ({time.strftime('%m-%d %H:%M', time.localtime(inp.stat().st_mtime))})",
             f"- {C.META}: {sha(root / C.META)}"]
    for f in (*FILES.values(), "chunk_check.json", "chunk_sample_check.json"):
        q = root / "data" / "processed" / f
        lines.append(f"- data/processed/{f}: {sha(q)} ({time.strftime('%m-%d %H:%M', time.localtime(q.stat().st_mtime))})")
    lines.append("- 같은 입력으로 다시 돌리면 같은 청크가 나온다(무작위 요소 없음). 다시 돌릴 때 해시가 바뀌면 입력이 바뀐 것이다.")
    p.write_text(s + "\n".join(lines) + "\n", encoding="utf-8")


def write_readme(root: Path, info: dict) -> None:
    chk = json.loads((root / "data" / "processed" / "chunk_check.json").read_text(encoding="utf-8"))
    a, b = chk["기준(1000/200)"], chk["구조 기반"]
    s = f"""# 청크 결과

입력은 `파싱_최종본/rfp_parsed_final.jsonl` (중복 문서 R075·R098 제외, 98개 문서). **원문이 들어 있어 GitHub에 올리지 않는다.** 팀원 확인 전.

| 파일 | 내용 |
|---|---|
| `baseline_1000_200.jsonl` | **기준.** 1000자, 겹침 200자. 청크 {a['청크']:,}개 |
| `structure_chunks.jsonl` | **구조 기반.** 요구사항·제목·표 경계로 자름, 겹침 없음. 청크 {b['청크']:,}개 |
| `chunk_input_check.md` | 파싱 최종본이 청킹에 넣을 수 있는 모양인지(JSON·필드·쪽 번호·표 ID·빈 쪽·깨진 글자) |
| `chunk_rule_check.json` | 쪽을 넘는 표, 표 나눔, 중복 문서, 파일과 방식의 대응을 센 값 |
| `chunk_type_samples.json` | 문단·요구사항·여러 쪽 표·긴 표·긴 행 유형별 표본 10개씩과 코드 검사 결과 |
| `chunk_run_log.md` | 실행 시간·경고·방식과 파일의 대응 |
| `chunk_validation.md` | 전수 검사 결과(누락·길이·중복·쪽 번호·표 잘림)와 해시, 한계 |
| `chunk_schema_validation.md` | 청크 필드 형식 검사 (Pydantic) |
| `chunk_sample_check.md`, `chunk_sample_check.json` | 시드 고정 표본 100쪽 대조와 눈으로 본 결과 |
| `chunk_manual_review_notes.md` | 눈으로 읽은 청크와 이상한 점 (코드 검사와 구분) |
| `chunk_review_list.csv` | 사람이 볼 청크 목록 (번호·쪽·길이만, 원문 없음) |
| `chunk_review_sample.md` | **눈으로 검사용.** 표본 쪽의 청크 전문. 원문이 있다 |
| `chunk_check.json` | 검사 수치 (다른 문서가 이 값을 읽는다) |
| `_수정전/` | 예전 청크. 쓰지 않는다 |

- 청크 1개 = 1줄. 공통 필드: chunk_id(`R001#0000`), doc_id, doc, file_name, org, biz, duplicate_doc_ids, duplicate_file_names, page_start, page_end, pages, table_ids, text, n_chars, method, spans(원문 쪽 위치).
- 구조 기반만 있는 필드: chunk_type(requirement·table·section·mixed), heading_path, req_codes, parent_id, part, n_parts. 구조 기반의 text 첫 줄은 `[문서 | 기관 | 사업명 | 제목 경로 | 요구사항 번호]` 머리말이다.
- 글이 똑같은 문서는 R006=R075, R017=R098. 청크는 R006·R017 것만 만들고 `duplicate_doc_ids`·`duplicate_file_names`에 R075·R098을 적었다.
- 같은 문서 안에서 글이 똑같은 청크는 하나로 합치고 합친 쪽을 `also_pages`·`also_spans`에 남겼다.
- 쪽 번호는 원본 PDF 쪽 번호(1부터)다.
- 코드: `src/chunking/` (check_input → chunk_baseline → chunk_structure → check_chunks → check_rules → sample_check → write_docs, 공통 함수 chunk_common). 한 번에 실행: `python -I -X utf8 src/chunking/run_chunking.py`
- 한계: 검색 성능 미측정. 제목 경로·요구사항 인식은 글 모양으로 추정한 값이라 정확도를 재지 않았다. 일반 표는 칸 수가 같고 머리 행이 다시 나오지 않을 때만 쪽을 넘어 잇고, 잘못 잇는 곳이 있을 수 있다. 자세한 것은 `chunk_validation.md`.
"""
    (root / "data" / "processed" / "README.md").write_text(s, encoding="utf-8")


def main(root: Path) -> None:
    r = write_schema(root)
    kinds = write_list(root, r["bad_groups"])
    n = write_review(root)
    write_readme(root, r)
    write_hash(root)
    print("스키마 형식 실패", r["fails"], "| 점검 목록", kinds, "| 검수용 청크", n)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
