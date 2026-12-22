"""파싱·청킹 결과의 품질 평가. 이미 만든 산출물을 읽기만 하고 다시 만들지 않는다.

파이프라인(run_pipeline.py)은 결과를 만들고 필수 검사를 하고, 이 파일은 만든 결과를 원본과 대조한다.
사용: python -X utf8 src/pipelines/evaluate_data.py --root <데이터 폴더> [--chunks <청크 폴더>]
출력은 건수·비율·문서 번호뿐이다(RFP 본문 없음).
"""
import argparse
import csv
import html
import json
import re
import sys
import unicodedata
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "parsers"))
import glyphs  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
REVIEW = REPO / "docs" / "parsing" / "table_sample_review.csv"
CHUNKS = ("baseline_1000_200", "structure_chunks")
PAGE_NO = re.compile(r"[\s\-–—]*[0-9ivxIVX]+[\s\-–—]*(/\s*\d+)?")
NUMBER = re.compile(r"\d[\d,./\-]*\d|\d")


def nfc(s):
    return unicodedata.normalize("NFC", s).strip()


def only_letters(s):
    return re.sub(r"[^가-힣A-Za-z0-9]", "", s)


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def row(name, ref, scope, result, status="자동 검사"):
    return {"검사": name, "대조 기준": ref, "범위": scope, "결과": result, "상태": status}


# ---------- 1. PDF 글자 대조 ----------
def pdf_letters(root, pages):
    """PDF 글자 중 쪽 본문(청크를 만드는 글)에 없는 것을 줄 단위로 원인별로 센다. 순서·위치는 보지 않는다."""
    pymupdf.TOOLS.mupdf_display_errors(False)
    pdfs = {nfc(f.stem): f for f in (root / "PDF").glob("*.pdf")}
    by_doc = {}
    for r in pages:
        by_doc.setdefault(r["doc"], []).append(r)
    total, why, other = 0, Counter(), set()
    for name, rows in by_doc.items():
        with pymupdf.open(stream=pdfs[nfc(name)].read_bytes(), filetype="pdf") as pdf:
            lines = {r["page"]: ["".join(c[4] for c in ln["chars"]) for b in glyphs.page_blocks(pdf[r["page"] - 1]) for ln in b]
                     for r in rows}
        shape = lambda t: re.sub(r"\d+", "0", only_letters(t))
        repeated = Counter(x for ls in lines.values() for x in {shape(line) for line in ls})
        for r in rows:
            src = Counter(only_letters("".join(lines[r["page"]])))
            total += sum(src.values())
            flat = only_letters(r["text"])
            rest = sum((src - Counter(flat)).values())
            for line in lines[r["page"]]:
                k = only_letters(line)
                if rest <= 0 or not k or k in flat:
                    continue
                n = min(len(k), rest)
                rest -= n
                if PAGE_NO.fullmatch(line.strip()):
                    kind = "쪽 번호"
                elif repeated[shape(line)] >= max(3, 0.3 * len(rows)):
                    kind = "머리말·꼬리말"
                else:
                    kind = "그 밖의 줄"
                    other.add((r["doc_id"], r["page"]))
                why[kind] += n
            why["원인 미분류"] += rest
    lost = sum(why.values())
    detail = " · ".join(f"{k} {why[k]:,}" for k in ("머리말·꼬리말", "쪽 번호", "그 밖의 줄", "원인 미분류"))
    print(f"문서 {len(by_doc)}건 {len(pages):,}쪽 · PDF 글자 {total:,}자 · 본문에 없는 글자 {lost:,}자 ({lost / total:.3%})")
    print("  내역:", detail)
    print("  그 밖의 줄이 있는 쪽:", ", ".join(f"{d} {p}쪽" for d, p in sorted(other)))
    return [row("PDF 글자가 본문에 있는가", "PDF 글자층", f"{len(by_doc)}건 {len(pages):,}쪽, {total:,}자",
                f"없는 글자 {lost:,}자 ({detail})")]


# ---------- 2. 표 칸 위치 ----------
def cell_key(s):
    return only_letters(html.unescape(s.replace("<br>", "").replace("[표 안의 표]", "")))


class Grid(HTMLParser):
    """HTML 표 → {(행, 열): 칸 글}, {(행, 열): (rowspan, colspan)}. 병합 칸은 왼쪽 위 자리에 둔다."""

    def __init__(self):
        super().__init__()
        self.cells, self.spans, self.busy, self.r, self.c, self.cur = {}, {}, set(), -1, 0, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self.r, self.c = self.r + 1, 0
        elif tag in ("td", "th"):
            while (self.r, self.c) in self.busy:
                self.c += 1
            rs, cs = int(a.get("rowspan", 1)), int(a.get("colspan", 1))
            self.busy |= {(self.r + i, self.c + j) for i in range(rs) for j in range(cs)}
            self.cur = (self.r, self.c)
            self.cells[self.cur], self.spans[self.cur] = "", (rs, cs)
            self.c += cs

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.cur = None

    def handle_data(self, data):
        if self.cur:
            self.cells[self.cur] += data


def grid(table_html):
    g = Grid()
    g.feed(table_html)
    return {k: cell_key(v) for k, v in g.cells.items()}, g.spans


def shape_of(cells):
    return (max(r for r, _ in cells) + 1, max(c for _, c in cells) + 1) if cells else (0, 0)


def compare_tables(hwp, table_file):
    """HWP의 2×2 이상 표마다 칸 글이 60% 이상 겹치는 PDF 표 하나를 짝짓고 칸의 (행, 열)을 견준다."""
    pdf_tables = {}
    for t in read_jsonl(table_file):
        cells, spans = grid(t["html"])
        pdf_tables.setdefault(nfc(t["doc"]), []).append((cells, Counter(v for v in cells.values() if v), spans))
    r = Counter()
    for doc, tables in hwp.items():
        cand, used, index = pdf_tables.get(doc, []), set(), {}
        for i, (_, words, _) in enumerate(cand):
            for w in words:
                index.setdefault(w, set()).add(i)
        for t in tables:
            cells = {(a, b): cell_key(txt) for a, b, _, _, txt in t["cells"]}
            words = Counter(v for v in cells.values() if v)
            if min(shape_of(cells)) < 2 or not words:
                continue
            r["대상"] += 1
            near = set().union(*(index.get(w, set()) for w in words)) - used
            score = {i: sum((words & cand[i][1]).values()) / max(sum(words.values()), sum(cand[i][1].values())) for i in near}
            best = max(sorted(score), key=score.get, default=None)
            if best is None or score[best] < 0.6:
                continue
            used.add(best)
            found, spans = cand[best][0], cand[best][2]
            filled = {k: v for k, v in cells.items() if v}
            hit = sum(found.get(k) == v for k, v in filled.items())
            merged = {(a, b): (rs, cs) for a, b, rs, cs, _ in t["cells"] if (rs, cs) != (1, 1) and (a, b) in filled}
            r["짝"] += 1
            r["행·열 수 같음"] += shape_of(found) == shape_of(cells)
            r["칸"] += len(filled)
            r["위치 일치"] += hit
            r["병합 칸"] += len(merged)
            r["병합 일치"] += sum(found.get(k) == filled[k] and spans.get(k) == v for k, v in merged.items())
            r["표 안에 있음"] += sum((words & cand[best][1]).values())
            if shape_of(found) == shape_of(cells):
                r["같은 모양 칸"] += len(filled)
                r["같은 모양 일치"] += hit
    return r


def table_cells(root):
    hwp = {nfc(d["doc"]): d["tables"] for d in read_jsonl(root / "parsed" / "hwp_reference.jsonl")}
    out = []
    for label, path, status in [
            ("보정 전 (PDF 추출)", root / "parsed" / "tables_pdf_only.jsonl", "자동 검사 (짝지은 표만)"),
            ("최종본 (HWP 보정 후)", root / "파싱_최종본" / "tables.jsonl", "독립 정확도 아님")]:
        r = compare_tables(hwp, path)
        n, m = r["대상"], r["짝"]
        print(f"[{label}] 대상 HWP 표 {n:,} → 짝지음 {m:,} → 미매칭 {n - m:,}")
        print(f"  행·열 수 같음 {r['행·열 수 같음'] / m:.1%} · 칸 위치 일치 {r['위치 일치'] / r['칸']:.1%} ({r['위치 일치']:,}/{r['칸']:,})")
        print(f"  병합 칸의 위치와 범위 일치 {r['병합 일치'] / r['병합 칸']:.1%} ({r['병합 일치']:,}/{r['병합 칸']:,})")
        print(f"  칸 글이 그 표 안에 있음 {r['표 안에 있음'] / r['칸']:.1%} · 행·열 수가 같은 표만 볼 때 {r['같은 모양 일치'] / r['같은 모양 칸']:.1%}")
        out.append(row(f"표 칸 위치 — {label}", "HWP 원본 표", f"대상 {n:,} → 짝 {m:,} → 미매칭 {n - m:,}",
                       f"칸 {r['위치 일치'] / r['칸']:.1%} · 병합 범위 {r['병합 일치'] / r['병합 칸']:.1%}", status))
    return out


# ---------- 3. 청크: 검사 기록, 잘린 숫자, 근거 ----------
def chunk_checks(chunk_dir, pages, metadata):
    out = []
    for name, v in json.loads((chunk_dir / "chunk_check.json").read_text(encoding="utf-8")).items():
        out.append(row(f"누락 글자·원문과 다른 청크·길이 초과 ({name})", "파싱 최종본", f"청크 {v['청크']:,}개",
                       f"{v['누락 글자']} · {v['원문과 다른 청크']} · {v['길이 상한 초과']}"))
        out.append(row(f"중간에서 잘린 표 행 ({name})", "파싱 최종본", "전체 표", f"{v['중간에서 잘린 표 행']:,}개"))
    chunks = {n: read_jsonl(chunk_dir / f"{n}.jsonl") for n in CHUNKS}
    flat = lambda s: re.sub(r"\s+|\||<br\s*/?>", "", s or "")
    with open(metadata, encoding="utf-8-sig", newline="") as f:
        meta = list(csv.DictReader(f))
    for name, v in chunks.items():
        spans, bodies = {}, {}
        for c in v:
            bodies.setdefault(c["doc_id"], []).append(flat(c["text"]))
            for _, p, s, e in c["spans"] + c.get("also_spans", []):
                spans.setdefault((c["doc_id"], p), []).append((s, e))
        found = cut = 0
        for r in pages:
            if r["doc_id"] not in bodies:          # 중복 문서는 청크를 만들지 않음
                continue
            for m in NUMBER.finditer(r["text"]):
                found += 1
                cut += not any(s <= m.start() and m.end() <= e for s, e in spans.get((r["doc_id"], r["page"]), []))
        print(f"{name}: 숫자 {found:,}개 중 한 청크에 통째로 들지 않은 것 {cut:,}개")
        out.append(row(f"잘린 숫자 ({name})", "파싱 최종본", f"숫자 {found:,}개", f"{cut:,}개"))
        for label, col in [("사업예산", "budget_quote"), ("사업기간", "duration_text")]:
            target = [r for r in meta if r[col].strip() and "나라장터" not in r[col]]   # 문서 밖 출처는 뺀다
            ok = sum(any(flat(r[col]) in b for b in bodies.get(r["doc_id"], [])) for r in target)
            print(f"{name} · {label} 인용문: {ok}/{len(target)} 이 한 청크 안에 있음")
            out.append(row(f"{label} 근거가 한 청크에 있는가 ({name})", "메타데이터 인용문", f"{len(target)}건", f"{ok}/{len(target)}"))
    return out


# ---------- 4. 사람·눈 대조 기록과 재지 않은 항목 ----------
def review_records(root):
    with open(REVIEW, encoding="utf-8", newline="") as f:
        review = list(csv.DictReader(f))
    now_ids = {t["table_id"] for t in read_jsonl(root / "파싱_최종본" / "tables.jsonl")}
    print(f"표본 {len(review)}개 중 지금 최종본에도 같은 표 ID가 있는 것 {sum(r['table_id'] in now_ids for r in review)}개"
          " (내용까지 같은지는 다시 보지 않음)")
    out = []
    for how in sorted({r["판정 방식"] for r in review}):
        part = [r for r in review if r["판정 방식"] == how]
        text = " · ".join(f"{k} {v}" for k, v in Counter(r["판정"] for r in part).most_common())
        print(f"  {how}: {len(part)}개 — {text}")
        out.append(row(f"표본 표 대조 ({how})", "원본 쪽" if "눈" in how else "PDF 글자",
                       f"{len(part)}개 (표 {len(now_ids):,}개 중)", text, "12/17 기록"))
    out.append(row("쪽 그림 대조", "원본 쪽 그림", "9,455쪽 중 484쪽", "무작위 48쪽 중 46쪽 같음", "12/17~19 기록, 재계산 안 됨"))
    out.append(row("OCR 글자 오류율", "사람이 옮겨 적은 글", "-", "-", "안 함"))
    out.append(row("제목 인식 정확도", "사람이 표시한 제목", "-", "-", "안 함"))
    out.append(row("팀원 확인", "-", "-", "0건", "안 함"))
    out.append(row("검색·답변 품질", "평가 질문", "-", "-", "검색·생성 담당"))
    return out


def markdown_table(rows):
    keys = list(rows[0])
    lines = ["| " + " | ".join(keys) + " |", "|" + "---|" * len(keys)]
    return "\n".join(lines + ["| " + " | ".join(str(r[k]) for k in keys) + " |" for r in rows])


def evaluate(root, chunk_dir=None, metadata=None):
    """모든 평가를 실행하고 결과 행 목록을 돌려준다."""
    root = Path(root)
    if chunk_dir is None:
        chunk_dir = next((d for d in (root / "data" / "processed", root / "chunks") if (d / "chunk_check.json").exists()), None)
        if chunk_dir is None:
            raise FileNotFoundError("청크 결과가 없다. run_pipeline.py 를 먼저 실행한다.")
    metadata = metadata or root / "공유자료" / "최종" / "메타데이터_98건.csv"
    pages = read_jsonl(root / "파싱_최종본" / "rfp_parsed_final.jsonl")
    return (chunk_checks(Path(chunk_dir), pages, metadata) + pdf_letters(root, pages)
            + table_cells(root) + review_records(root))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="파싱·청킹 결과 품질 평가")
    ap.add_argument("--root", required=True, help="데이터 폴더")
    ap.add_argument("--chunks", help="청크 폴더 (기본: <root>/data/processed, 없으면 <root>/chunks)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    result = evaluate(args.root, args.chunks)
    print()
    print(markdown_table(result))
