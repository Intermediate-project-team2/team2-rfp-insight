"""파싱 최종본을 한 폴더(기본 data/parsed/final/)에 모은다.

사용: python -I -X utf8 src/parsers/build_final.py <데이터 폴더> [최종본 폴더]
- 최종본 폴더를 주면 거기에 쓴다(데이터 폴더 기준 상대경로나 절대경로). 기준 최종본을 덮어쓰지 않고 실험할 때 쓴다
- rfp_parsed_final.jsonl : 쪽 1개 = 1줄. 정제 글(text) + 그 쪽의 HTML 표(tables)
- 문서 번호는 팀 결정대로 R001 형식으로 쓴다 (대조표의 001 과 같은 번호). 표 번호도 R001_p001_t01 로 쓴다.
  data/parsed/ 의 중간 결과는 001 그대로 둔다
- 글이 똑같은 문서는 지우지 않고, 뒤 번호 문서의 duplicate_of 에 앞 번호를 적는다
- 나머지는 근거·검증 파일 사본
"""
import csv
import hashlib
import json
import shutil
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_paths as P  # noqa: E402

EVIDENCE = [P.PAGES_CLEAN, P.SCHEMA_VALIDATION, P.OCR_PAGES, P.OCR_FIGURE_PAGES, P.REMOVED_LINES]


def read_tables(root: Path) -> tuple[dict, int]:
    """표 파일을 {(문서, 쪽): [표]} 로 읽는다. 표 번호 앞에 R 을 붙인다. (표 묶음, 표 수) 를 돌려준다."""
    tables = defaultdict(list)
    n_tab = 0
    with open(root / P.TABLES, encoding="utf-8") as f:
        for line in f:
            t = json.loads(line)
            tables[(t["doc"], t["page"])].append(
                {"table_id": "R" + t["table_id"], **{k: t[k] for k in ("bbox", "n_rows", "n_cols", "html")}})
            n_tab += 1
    return tables, n_tab


def read_doc_ids(root: Path) -> dict:
    """고정 문서 번호 (make_doc_ids.py 가 만든 대조표) 를 {문서 이름: R001} 로 읽는다. 없으면 여기서 멈춘다."""
    with open(root / P.DOC_IDS, encoding="utf-8-sig", newline="") as f:
        return {r["doc"]: f"R{int(r['doc_id']):03d}" for r in csv.DictReader(f)}


DUPLICATES = {"075": "006", "098": "017"}   # 팀이 같은 문서로 정한 쌍: 없앨 번호 -> 남길 번호 (공백 뺀 본문이 같음). 메타데이터(apply_team_decisions)도 이 목록으로 합친다


def find_duplicates(root: Path, doc_ids: dict) -> dict:
    """글이 똑같은 문서 찾기: 빈칸을 뺀 문서 전체의 글을 견준다. {뒤 번호: 앞 번호} 를 돌려준다.
    팀이 같은 문서로 정한 쌍(DUPLICATES)은 글이 달라져도 중복으로 적는다. 메타데이터가 그 문서를 빼므로, 여기서 빼지 않으면 청킹이 메타데이터에 없는 문서를 만난다."""
    digest = defaultdict(hashlib.sha256)
    with open(root / P.PAGES_CLEAN, encoding="utf-8") as f:
        for p in map(json.loads, f):
            digest[doc_ids[unicodedata.normalize("NFC", p["doc"])]].update("".join(p["text"].split()).encode())
    first, duplicate_of = {}, {}
    for doc_id in sorted(digest):
        original = first.setdefault(digest[doc_id].hexdigest(), doc_id)
        if original != doc_id:
            duplicate_of[doc_id] = original
    for gone, keep in ((f"R{a}", f"R{b}") for a, b in sorted(DUPLICATES.items())):
        if gone in digest and keep in digest and duplicate_of.get(gone) != keep:
            print(f"경고: {gone} 과 {keep} 은 팀이 같은 문서로 정했는데 이 파싱본에서는 글이 다르다. {gone} 을 {keep} 의 중복으로 적는다.")
            duplicate_of[gone] = keep
    return duplicate_of


def write_pages(root: Path, out: Path, doc_ids: dict, duplicate_of: dict, tables: dict) -> tuple[int, int]:
    """쪽 1개 = 1줄인 메인 파일을 쓴다. (쪽 수, 문서 수) 를 돌려준다."""
    n_page = 0
    docs = set()
    with open(root / P.PAGES_CLEAN, encoding="utf-8") as f, \
            open(out / P.FINAL_PAGES, "w", encoding="utf-8", newline="\n") as w:
        for line in f:
            p = json.loads(line)
            doc_id = doc_ids[unicodedata.normalize("NFC", p["doc"])]
            rec = {"doc_id": doc_id, "duplicate_of": duplicate_of.get(doc_id), "doc": p["doc"], "page": p["page"], "text": p["text"],
                   "tables": tables.get((p["doc"], p["page"]), [])}
            w.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n_page += 1
            docs.add(p["doc"])
    return n_page, len(docs)


def check_attached(out: Path, n_tab: int) -> int:
    """결합 후 표 수가 그대로이고, 표 번호가 붙은 쪽의 문서·쪽 번호와 같은지 확인한다. 붙은 표 수를 돌려준다."""
    n_tab_out = 0
    with open(out / P.FINAL_PAGES, encoding="utf-8") as f:
        for r in map(json.loads, f):
            n_tab_out += len(r["tables"])
            assert all(t["table_id"].startswith(f"{r['doc_id']}_p{r['page']:03d}_") for t in r["tables"]), (r["doc_id"], r["page"])
    assert n_tab_out == n_tab, f"표가 쪽에 붙지 못함: 입력 {n_tab}, 출력 {n_tab_out}"
    return n_tab_out


def write_tables(root: Path, out: Path) -> None:
    """표 파일을 표 번호 앞에 R 을 붙여 옮긴다."""
    with open(root / P.TABLES, encoding="utf-8") as f, \
            open(out / P.FINAL_TABLES, "w", encoding="utf-8", newline="\n") as w:
        for t in map(json.loads, f):
            w.write(json.dumps({**t, "table_id": "R" + t["table_id"]}, ensure_ascii=False) + "\n")


def copy_evidence(root: Path, out: Path) -> None:
    """근거·검증 파일 사본을 둔다."""
    for rel in EVIDENCE:
        src = root / rel
        if src.exists():
            shutil.copy(src, out / src.name)   # 수정 시각은 옮기지 않는다 (최종본을 만든 시각이 남게)


def readme_text(n_page: int, n_docs: int, n_tab: int, duplicate_of: dict, restored: bool) -> str:
    """최종본 폴더의 README 글. restored: HWP 원본으로 띄어쓰기를 보정했는가."""
    hwp_note = ("- HWP 원본이 있는 96개 문서는 그 뒤 원본 글로 띄어쓰기와 줄을 되돌렸다. 나머지 4개(013·026·040·042)는 대조할 원본이 없어 "
                "줄 끝에서 나뉜 낱말의 띄어쓰기를 같은 낱말이나 앞뒤 글자가 HWP 문서들에 띄어·붙여 적힌 횟수로 정했고, 근거가 없는 곳은 틀릴 수 있다." if restored else
                "- HWP 원본으로 보정하지 않은, PDF만 읽은 결과다. 줄 끝에서 나뉜 낱말의 띄어쓰기가 틀릴 수 있다.")
    hwp_steps = " → hwp_reference → restore_spacing → split_rows" if restored else ""
    return f"""# 파싱 최종본

| 파일 | 내용 |
|---|---|
| `rfp_parsed_final.jsonl` | **메인.** 쪽 1개 = 1줄 ({n_page:,}쪽, 문서 {n_docs}개). 필드: doc_id(R001 형식), duplicate_of(글이 똑같은 앞 문서 번호, 없으면 null), doc, page, text(정제+OCR), tables(그 쪽의 HTML 표, 모두 {n_tab:,}개) |
| `pages_clean.jsonl` | 정제·OCR을 마친 쪽별 글 (메인의 text 원본) |
| `tables.jsonl` | 병합 셀(rowspan/colspan)을 복원한 HTML 표 + 표 글자. 표 번호는 `R001_p001_t01`(문서_쪽_그 쪽의 순서)로 메인과 같다 |
| `schema_validation.md` | 형식 검사 결과 |
| `ocr_pages.csv`, `ocr_figure_pages.csv`, `removed_lines.csv` | OCR·정제로 바뀐 곳의 기록 |

- 글이 똑같은 문서: {", ".join(f"{a}={b}" for b, a in sorted(duplicate_of.items())) or "없음"}. 검색·집계에서는 `duplicate_of`가 null인 문서({n_docs - len(duplicate_of)}개)만 쓴다. 메타데이터(98건)와 같은 기준이다.
- 원본 PDF 쪽 번호(1부터)이며, 인쇄된 쪽 번호와 다를 수 있음.
- text 안의 표는 마크다운 글자 표이고, 병합 셀 구조가 필요하면 tables의 html을 쓴다. 같은 표의 칸 글은 줄바꿈(<br>)까지 두 곳이 같다.
- 칸 안에 들어 있는 표는 그 칸에 `[표 안의 표]` 표시만 남기고, 바깥 표 바로 뒤에 따로 적는다(표 번호도 따로 있다). 일정표에서 색칠한 칸은 ■ 로 적는다.
- PDF에 빈칸 글자가 없이 자리만 벌어진 곳은 글자 간격을 재서 빈칸을 넣었다.
{hwp_note}
- 코드: `src/parsers/` (extract_pdf → clean_pages → ocr_empty_pages → build_tables_html → ocr_figures{hwp_steps} → build_final). 한 번에 실행: `src/pipelines/run_pipeline.py --reparse`

"""


def main(root: Path, out: Path | None = None) -> None:
    out = root / (out or P.FINAL)
    if out.resolve() == (root / P.PARSED).resolve():    # 중간 결과(tables.jsonl)를 읽으면서 같은 파일에 덮어쓰게 된다
        sys.exit(f"최종본을 중간 결과 폴더({P.PARSED})에 쓸 수 없다. 그 아래의 다른 폴더를 준다.")
    out.mkdir(parents=True, exist_ok=True)
    tables, n_tab = read_tables(root)
    doc_ids = read_doc_ids(root)
    duplicate_of = find_duplicates(root, doc_ids)
    n_page, n_docs = write_pages(root, out, doc_ids, duplicate_of, tables)
    n_tab_out = check_attached(out, n_tab)
    write_tables(root, out)
    copy_evidence(root, out)
    # restore_spacing.py 가 보정 전 글을 남겼으면 HWP 원본으로 보정한 결과다
    restored = (root / P.PAGES_CLEAN_PDF_ONLY).exists()
    (out / "README.md").write_text(readme_text(n_page, n_docs, n_tab, duplicate_of, restored), encoding="utf-8")
    print(f"쪽 {n_page:,} / 문서 {n_docs} / 표 {n_tab_out:,} -> {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
