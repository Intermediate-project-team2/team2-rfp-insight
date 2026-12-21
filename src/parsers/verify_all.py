"""정제 후·OCR 후·청킹 후 결과를 한 번에 검증하고 parsed/검증보고서.md 에 기록한다 (입력 파일 해시와 생성 시각 포함).

사용: python -I src/parsers/verify_all.py <프로젝트 폴더>
검증하지 못한 항목은 보고서 끝의 '미검증'에 따로 적는다.
"""
import collections
import datetime
import hashlib
import html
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
    for rel in ["parsed/pages.jsonl", "parsed/pages_clean.jsonl", "parsed/tables.jsonl", "data/processed/baseline_1000_200.jsonl",
                "data/processed/structure_chunks.jsonl"]:
        p = project / rel
        L.append(f"- {rel}: " + (f"{sha(p)} ({datetime.datetime.fromtimestamp(p.stat().st_mtime):%H:%M})" if p.exists() else "없음"))

    # 합친 칸의 글이 옆 칸에 되풀이됐는지 볼 때, 표(HTML)의 한 행에 같은 글의 칸이 정말 여러 개 있는 것은 뺀다 (041번 70쪽 신용등급 표)
    letters = lambda s: re.sub(r"[^가-힣A-Za-z0-9]", "", html.unescape(re.sub(r"<[^>]+>", "", s)))
    tp = project / "parsed" / "tables.jsonl"
    tb = jl(tp) if tp.exists() else []
    twins = collections.defaultdict(collections.Counter)
    for t in tb:
        for tr in re.findall(r"<tr>(.*?)</tr>", t["html"], re.S):
            for k, v in collections.Counter(letters(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)).items():
                twins[(t["doc"], t["page"])][k] = max(twins[(t["doc"], t["page"])][k], v)

    # 1) 정제 후
    dup_cell = ctrl = lost_byeolji = long_row = 0
    for r in pc:
        for ln in r["text"].splitlines():
            if ln.startswith("|"):
                cells = [c.strip() for c in ln.strip("|").split("|")]
                if any(v > max(1, twins[(r["doc"], r["page"])][letters(c)]) for c, v in collections.Counter(c for c in cells if len(letters(c)) > 30).items()):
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
    L.append(f"- 합친 칸의 긴 글(30자 초과)이 옆 칸에 되풀이된 표 줄: {dup_cell} (목표 0. 30자 이하는 행마다 뜻이 통하도록 일부러 되풀이한다)")
    L.append(f"- 제어문자: {ctrl} (목표 0)")
    L.append(f"- '별지 제N호' 표기: 원본 {byeolji_raw} → 정제본 {byeolji_clean} (정제본이 원본보다 적으면 삭제 의심)")
    L.append(f"- 완전히 빈 쪽 {empty} / 30자 미만 {short} / 쪽 전체 OCR {ocr} / 그림 속 글자 OCR 덧붙임 {figocr}")
    L.append(f"- 1,000자를 넘는 표 줄 {long_row}")

    # 2) 표
    if tb:
        span = sum(1 for t in tb if "rowspan" in t["html"] or "colspan" in t["html"])
        L.append("\n## 2. HTML 표 (tables.jsonl)\n")
        L.append(f"- 표 {len(tb)}개 / 병합(rowspan·colspan) 포함 {span}개 / 표가 있는 쪽 {len({(t['doc'], t['page']) for t in tb})}")

    # 3) 청크
    for name in (("baseline_1000_200", "structure_chunks") if "--chunks" in sys.argv else ()):
        p = project / "data" / "processed" / f"{name}.jsonl"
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
          "- 일정표는 시간 축이 있는 표에서만 색칠한 칸과 막대를 ■ 로 옮긴다. 시간 축이 없는 일정표와 그림으로 붙인 일정표는 옮기지 못한다.",
          "- 선이 없는 표·3칸 상자 배치의 읽기 순서는 일부 어긋날 수 있다.",
          "- 조직도·추진체계도는 상자 속 글만 옮기고, 상자를 이은 선(위아래 관계)은 옮기지 못한다.",
          "- HWP 원본이 없는 4개 문서(013·026·040·042)는 띄어쓰기를 원본과 대조하지 못했다. 글자 사이가 벌어진 곳에는 빈칸을 넣었지만, "
          "줄 끝에서 나뉜 낱말은 같은 낱말이나 앞뒤 글자가 HWP 문서들에 띄어·붙여 적힌 횟수로 정했고, 근거가 없는 곳은 띄어쓰기가 틀릴 수 있다.",
          "- 쪽이 바뀌며 나뉜 표 칸은 앞뒤 쪽에 나뉜 그대로 적는다(32번 39쪽 '시스템운용요구사' / 40쪽 '항'). "
          "지도 안에서 잘린 글자(71번 7쪽 'Kathman')는 되살리지 못했다.",
          "- 청킹은 이번 범위가 아니라 검증하지 않았다(--chunks 로 켤 수 있음). 정답 질문이 없어 검색 성능도 측정하지 않았다."]
    out = project / "parsed" / "검증보고서.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
