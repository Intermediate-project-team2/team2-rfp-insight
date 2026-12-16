"""정제 후·OCR 후·청킹 후 결과를 한 번에 검증하고 parsed/검증보고서.md 에 기록한다 (입력 파일 해시와 생성 시각 포함).

사용: python -I src/parsers/verify_all.py <프로젝트 폴더>
검증하지 못한 항목은 보고서 끝의 '미검증'에 따로 적는다.
"""
import collections
import datetime
import hashlib
import json
import re
import statistics
import sys
from pathlib import Path

CODE_ROW = re.compile(r"요구\s*사항\s*(고유)?\s*번호|고유\s*번호|요구사항\s*ID")
CODE = re.compile(r"\b[A-Z]{2,4}-\d{2,3}\b")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:16]


def jl(p: Path):
    return [json.loads(l) for l in p.open(encoding="utf-8")]


def main(project: Path) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    pc, pr = jl(project / "parsed" / "pages_clean.jsonl"), jl(project / "parsed" / "pages.jsonl")
    raw = {(r["doc"], r["page"]): r["text"] for r in pr}
    L = []
    L.append(f"# 파싱·청킹 검증 보고서\n\n생성 시각: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
    L.append("## 입력·산출물 해시 (sha256 앞 16자)\n")
    pdfs = sorted((project / "PDF").glob("*.pdf"))
    L.append(f"- PDF {len(pdfs)}개 묶음 해시: " + hashlib.sha256("".join(sha(p) for p in pdfs).encode()).hexdigest()[:16])
    for rel in ["parsed/pages.jsonl", "parsed/pages_clean.jsonl", "parsed/tables.jsonl", "chunks/baseline_1000_200.jsonl",
                "chunks/structure_chunks.jsonl"]:
        p = project / rel
        L.append(f"- {rel}: " + (f"{sha(p)} ({datetime.datetime.fromtimestamp(p.stat().st_mtime):%H:%M})" if p.exists() else "없음"))

    # 1) 정제 후
    dup_cell = ctrl = lost_byeolji = long_row = 0
    for r in pc:
        for ln in r["text"].splitlines():
            if ln.startswith("|"):
                cells = [c.strip() for c in ln.strip("|").split("|")]
                if any(v >= 2 for v in collections.Counter(c for c in cells if len(c) >= 50).values()):
                    dup_cell += 1
                if len(ln) > 1000:
                    long_row += 1
        ctrl += sum(1 for ch in r["text"] if ord(ch) < 32 and ch not in "\n\t")
    byeolji_raw = sum(len(re.findall(r"별지\s*제\s*\d+\s*호", t)) for t in raw.values())
    byeolji_clean = sum(len(re.findall(r"별지\s*제\s*\d+\s*호", r["text"])) for r in pc)
    empty = sum(1 for r in pc if not r["text"].strip())
    short = sum(1 for r in pc if 0 < len(r["text"].strip()) < 30)
    ocr = sum(1 for r in pc if r["text"].startswith("[OCR]"))
    figocr = sum(1 for r in pc if "[그림 속 글자(OCR)]" in r["text"])
    L.append("\n## 1. 정제·OCR 후 (pages_clean.jsonl)\n")
    L.append(f"- 쪽 {len(pc)}개 / 문서 {len({r['doc'] for r in pc})}개")
    L.append(f"- 같은 표 줄 안 50자 이상 셀 반복 줄: {dup_cell} (목표 0)")
    L.append(f"- 제어문자: {ctrl} (목표 0)")
    L.append(f"- '별지 제N호' 표기: 원본 {byeolji_raw} → 정제본 {byeolji_clean} (정제본이 원본보다 적으면 삭제 의심)")
    L.append(f"- 완전히 빈 쪽 {empty} / 30자 미만 {short} / 쪽 전체 OCR {ocr} / 그림 속 글자 OCR 덧붙임 {figocr}")
    L.append(f"- 1,000자를 넘는 표 줄 {long_row}")

    # 2) 표
    tp = project / "parsed" / "tables.jsonl"
    if tp.exists():
        tb = jl(tp)
        span = sum(1 for t in tb if "rowspan" in t["html"] or "colspan" in t["html"])
        L.append("\n## 2. HTML 표 (tables.jsonl)\n")
        L.append(f"- 표 {len(tb)}개 / 병합(rowspan·colspan) 포함 {span}개 / 표가 있는 쪽 {len({(t['doc'], t['page']) for t in tb})}")

    # 3) 청크
    for name in (("baseline_1000_200", "structure_chunks") if "--chunks" in sys.argv else ()):
        p = project / "chunks" / f"{name}.jsonl"
        if not p.exists():
            continue
        ch = jl(p)
        n = [c.get("n_chars", len(c["text"])) for c in ch]
        L.append(f"\n## 3. 청크 {name}\n")
        L.append(f"- 청크 {len(ch)}개 | 길이 평균 {statistics.mean(n):.0f}, 중앙 {statistics.median(n):.0f}, 최소 {min(n)}, 최대 {max(n)}")
        L.append(f"- 쪽 정보 없는 청크 {sum(1 for c in ch if not c.get('page_start'))}")
        if name == "structure_chunks":
            have = collections.defaultdict(set)
            for c in ch:
                for k in c["req_codes"]:
                    have[c["doc"]].add(k)
            tot = miss = 0
            for r in pc:
                for ln in r["text"].splitlines():
                    if ln.startswith("|") and CODE_ROW.search(ln):
                        for m in CODE.finditer(ln):
                            tot += 1
                            miss += m.group(0) not in have[r["doc"]]
            L.append(f"- 유형 {dict(collections.Counter(c['chunk_type'] for c in ch))}")
            L.append(f"- 표의 요구사항 번호 {tot}개 중 청크에 없는 것 {miss} (목표 0)")
            L.append(f"- 120자 미만 청크 {sum(1 for x in n if x < 120)} / 제목 경로 없는 청크 {sum(1 for c in ch if not c['heading_path'])}")
            L.append(f"- 인쇄 쪽번호가 2개 이상 든 청크(양면 후보) {sum(1 for c in ch if len(c['printed_pages']) >= 2)}")
    L.append("\n## 미검증·한계\n")
    L += ["- OCR 글자의 정확도(오인식)는 표본 확인만 했고 전수 검증하지 않았다.",
          "- 간트차트는 표 안의 색칠 칸을 ■ 로 옮긴다(열 8개 이상 표). 선·도형으로 따로 그린 일정표는 추출하지 못한다.",
          "- 선이 없는 표·3칸 상자 배치의 읽기 순서는 일부 어긋날 수 있다.",
          "- 띄어쓰기 어긋남(긴 줄의 약 3%)은 고치지 않았다.",
          "- 청킹은 이번 범위가 아니라 검증하지 않았다(--chunks 로 켤 수 있음). 정답 질문이 없어 검색 성능도 측정하지 않았다."]
    out = project / "parsed" / "검증보고서.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
