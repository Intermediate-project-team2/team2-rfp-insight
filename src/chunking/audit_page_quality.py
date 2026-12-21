"""쪽 단위 전수 자동 대조: 파싱 최종본의 쪽 글과 PDF 기본 추출(page.get_text) 글을 쪽마다 맞춰 본다.

쪽마다 검사 상태를 하나로 정한다.
  - 검사 불가(PDF 없음 / PDF에 그 쪽 없음 / PDF 글자 거의 없음(그림 위주)): 이유를 적는다
  - 차이 없음 / 숫자 차이 / 글자 차이 큼
비교 기준
  - 숫자: 세 자리 이상 숫자 토큰(쉼표 제거)의 개수를 비교한다. PDF에 있는데 파싱 글에 없는 토큰('숫자 빠짐'), 파싱 글에만 있는 토큰('숫자 추가')을 따로 센다.
  - 글자: 한글·영문·숫자만 남긴 글자 수 비교. 파싱 글이 PDF 글보다 15% 넘게 적으면 '글자 적음'(빠짐 후보), 넘게 많으면 '글자 많음'(그림 속 글 읽기·HWP 보정 등으로 늘어난 것일 수 있어 참고만).
  - 빠짐 후보 = 숫자 빠짐 또는 글자 적음. 추가만 = 늘어난 것만 있음.
이 검사는 자동 대조이며 사람이 쪽 그림을 읽은 것이 아니다. 차이 쪽은 검수 후보 목록으로만 남긴다(정답 판정 아님).
사용: python -I -X utf8 src/chunking/audit_page_quality.py <프로젝트 루트>
출력: data/processed/chunk_page_audit.csv (쪽별), data/processed/chunk_page_audit.json (집계). 원문 인용 없음.
"""
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chunk_common as C  # noqa: E402

NUM = re.compile(r"\d[\d,.]*\d|\d")
MIN_DIGITS = 3                      # 이보다 짧은 숫자(쪽 번호·항목 번호)는 비교하지 않는다
LOW_TEXT = 30                       # PDF 글자 수가 이보다 적은 쪽은 그림 위주로 보고 검사하지 않는다
GAP = 0.15                          # 글자 수 차이 비율


def numbers(text: str) -> Counter:
    toks = (t.replace(",", "") for t in NUM.findall(text))
    return Counter(t for t in toks if len(re.sub(r"\D", "", t)) >= MIN_DIGITS)


PAGE_NO = re.compile(r"^\s*[-–]?\s*\d{1,4}\s*[-–]?\s*(/\s*\d+)?\s*$")


def strip_running(raw: str, common: set) -> str:
    """쪽 번호만 있는 줄과, 문서 안 여러 쪽에 되풀이되는 머리글·바닥글 줄을 뺀다(파싱이 일부러 지우는 글이라 비교에서 제외)."""
    return "\n".join(ln for ln in raw.split("\n") if not PAGE_NO.match(ln) and "".join(ln.split()) not in common)


def letters(text: str) -> int:
    return sum(c.isalnum() for c in text)


def main(root: Path) -> dict:
    import pymupdf
    rows, summary = [], Counter()
    nfc = lambda t: unicodedata.normalize("NFC", t)             # 폴더의 파일 이름과 메타데이터의 글자 조합 방식이 다를 수 있다
    pdfs = {nfc(p.name): p for p in (root / "PDF").iterdir()} if (root / "PDF").is_dir() else {}       # 제출 폴더 재실행처럼 PDF가 없으면 모든 쪽이 검사 불가로 남는다
    for info, pages in C.load(root):
        pdf_path = pdfs.get(nfc(Path(info["file_name"]).stem + ".pdf"))
        pdf = pymupdf.open(pdf_path) if pdf_path else None
        try:
            common = set()
            if pdf is not None:
                freq = Counter()
                for q in range(len(pdf)):
                    freq.update({"".join(ln.split()) for ln in pdf[q].get_text().split("\n") if ln.strip()})
                common = {k for k, v in freq.items() if v >= 3 and v >= 0.3 * len(pdf)}
            for p, page in pages.items():
                row = {"문서": info["doc_id"], "쪽": p, "상태": "", "이유": "", "PDF 글자": "", "파싱 글자": letters(page["text"]),
                       "PDF에만 있는 숫자": "", "파싱에만 있는 숫자": ""}
                if pdf is None:
                    row["상태"], row["이유"] = "검사 불가", "PDF 없음"
                elif p < 1 or p > len(pdf):
                    row["상태"], row["이유"] = "검사 불가", "PDF에 그 쪽 없음"
                else:
                    raw = pdf[p - 1].get_text()
                    row["PDF 글자"] = letters(strip_running(raw, common))
                    if row["PDF 글자"] < LOW_TEXT:
                        row["상태"], row["이유"] = "검사 불가", "PDF 글자 거의 없음(그림 위주)"
                    else:
                        a, b = numbers(strip_running(raw, common)), numbers(page["text"])
                        only_pdf, only_parsed = sum((a - b).values()), sum((b - a).values())
                        row["PDF에만 있는 숫자"], row["파싱에만 있는 숫자"] = only_pdf, only_parsed
                        ratio = row["파싱 글자"] / row["PDF 글자"]
                        flags = []
                        if only_pdf:
                            flags.append("숫자 빠짐")
                        if ratio < 1 - GAP:
                            flags.append("글자 적음")
                        extra = [x for x, on in (("숫자 추가", only_parsed), ("글자 많음", ratio > 1 + GAP)) if on]
                        row["상태"] = "빠짐 후보" if flags else ("추가만" if extra else "차이 없음")
                        row["이유"] = "+".join(flags + extra)
                rows.append(row)
                summary[row["상태"]] += 1
                if row["이유"]:
                    summary[f"{row['상태']}: {row['이유']}"] += 1
        finally:
            if pdf is not None:
                pdf.close()
    out = root / "data" / "processed"
    with open(out / "chunk_page_audit.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    res = {"전체 쪽": len(rows), **dict(summary)}
    (out / "chunk_page_audit.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(res)
    return res


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
