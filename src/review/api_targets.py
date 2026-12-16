"""비전 모델(API)로 다시 대조할 쪽의 목록을 만든다. API 를 부르지는 않는다.

사용: python -I -X utf8 src/review/api_targets.py <프로젝트 루트>
결과: 공유자료/최종/API_대조_목록.csv (문서ID, 파일명, PDF쪽, 순위, 이유)
순위 1  HWP 원본이나 PDF 글자와 다른 곳이 남아 있는 쪽, 표로 옮기기 어려운 조직도
순위 2  글자 인식(OCR)으로 읽은 쪽. 정답이 없어 정확도를 재지 못했다
순위 3  HWP 원본이 없는 문서의 표 있는 쪽 가운데 쪽 그림과 대조하지 않은 쪽
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_tables  # noqa: E402
import compare_text  # noqa: E402
import pdf_coverage  # noqa: E402
from compare_text import nfc  # noqa: E402


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(root):
    parsed, shared = root / "parsed", root / "공유자료"
    hwp = compare_text.load_hwp(root)
    number = {nfc(r["doc"]): int(r["doc_id"]) for r in read(shared / "doc_id_대조표.csv")}
    name = {v: k for k, v in number.items()}
    seen = read(shared / "최종/그림대조_기록.csv")
    why = defaultdict(list)                  # (문서 번호, 쪽) -> [(순위, 이유)]

    for doc, r in compare_tables.compare(hwp, compare_tables.load_tables(parsed / "tables.jsonl")).items():
        for page, n in Counter(o["page"] for o in r["odd"]).items():
            why[(number[doc], page)].append((1, f"표에서 HWP 원본과 다른 곳 {n}"))
    for doc, r in compare_text.compare(hwp, compare_text.load_pages(parsed / "pages_clean.jsonl")).items():
        for page, n in Counter(o["page"] for o in r["odd"] if o["page"]).items():
            why[(number[doc], page)].append((1, f"끊기거나 일부가 없는 HWP 문단 {n}"))
    for doc, pages in pdf_coverage.coverage(root, parsed).items():
        for page, (_, lack, gone) in pages.items():
            if lack or gone:
                why[(number[doc], page)].append((1, f"PDF 글자 {len(lack)}개, 줄 {len(gone)}개가 그대로는 안 찾아짐"))
    for page, n in Counter((number[nfc(r["문서"])], int(r["쪽"])) for r in read(parsed / "표검증.csv")).items():
        why[page].append((1, f"표 검증의 검토 대상 {n}"))
    for r in seen:
        if r["재검증"].startswith(("API 대조", "미확인", "미수정")):
            why[(int(r["문서ID"]), int(r["PDF쪽"]))].append((1, r["내용"]))

    for r in read(parsed / "OCR_적용쪽.csv"):
        if r["적용"] == "예":
            why[(number[nfc(r["문서"])], int(r["쪽"]))].append((2, "쪽 전체를 글자 인식으로 읽음"))
    for r in read(parsed / "OCR_그림쪽.csv"):
        if int(r["덧붙인 줄"]):
            why[(number[nfc(r["문서"])], int(r["쪽"]))].append((2, f"그림 속 글자 {r['덧붙인 줄']}줄을 글자 인식으로 덧붙임"))

    looked = {(int(r["문서ID"]), int(r["PDF쪽"])) for r in seen if r["방법"] == "쪽 그림"}
    with open(parsed / "tables.jsonl", encoding="utf-8") as f:
        for doc, page in {(nfc(t["doc"]), t["page"]) for t in map(json.loads, f)}:
            if doc not in hwp and (number[doc], page) not in looked:
                why[(number[doc], page)].append((3, "HWP 원본이 없는 문서의 표"))

    rows = [[no, name[no], page, min(p for p, _ in v), " / ".join(s for _, s in sorted(v))] for (no, page), v in sorted(why.items())]
    out = shared / "최종/API_대조_목록.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["문서ID", "파일명", "PDF쪽", "순위", "이유"])
        w.writerows(rows)
    n = Counter(r[3] for r in rows)
    print(f"{len(rows)}쪽 (순위 1 {n[1]}, 순위 2 {n[2]}, 순위 3 {n[3]}) -> {out}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(Path(sys.argv[1]).resolve())
