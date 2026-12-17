"""결과표를 CSV로 저장(원문 발췌 열 없음). 사용: python -I -X utf8 export_csv.py <프로젝트 루트>"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_table as B  # noqa: E402
import eye_join as E  # noqa: E402

COLS = ["doc_id", "사업명", "전체쪽수", "눈확인_문서"]
for i in B.INFOS:
    COLS += [f"{i}_대표쪽", f"{i}_대표쪽구분", f"{i}_장", f"{i}_본문쪽", f"{i}_표지목차쪽", f"{i}_후보수", f"{i}_자동대조", f"{i}_눈확인", f"{i}_본쪽"]


def make(root: Path) -> list[dict]:
    rows = B.build(root / "파싱_최종본/rfp_parsed_final.jsonl", root / "PDF")
    return E.attach(rows, E.load_log(Path(__file__).resolve().parent / "eye_log.csv"))


def main(root: Path) -> None:
    rows = make(root)
    out = root / "공유자료/최종/핵심정보_쪽번호.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(out, len(rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
