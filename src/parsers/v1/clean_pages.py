"""공통 정제: 문서 안에서 여러 쪽에 반복되는 짧은 머리말·꼬리말 줄을 제거한다.

- 한 문서에서 전체 쪽의 REPEAT_RATIO 이상에 나오는 짧은 줄(숫자는 #로 보고 비교)을 반복 줄로 본다.
- 표 줄('|' 시작), 금액·비율·점수가 든 줄(1,000원, 30%, 5점)은 지우지 않는다. (숫자·단위·표 머리글 보존)
- 입력: data/parsed/pages.jsonl -> 출력: data/parsed/pages_clean.jsonl, data/parsed/removed_lines.csv (확인용)

사용: python -I -X utf8 src/parsers/v1/clean_pages.py <데이터 폴더>
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = map(str, Path(__file__).resolve().parents[:2])    # 이 폴더와, data_paths 가 있는 위 폴더
import data_paths as P  # noqa: E402

REPEAT_RATIO = 0.30   # 쪽의 30% 이상에 반복되면 머리말·꼬리말로 본다
MIN_PAGES = 5         # 이보다 짧은 문서는 정제하지 않는다
MAX_LEN = 60          # 이보다 긴 줄은 본문으로 본다
KEEP = re.compile(r"\d[\d,. ]*[천백십만억]{0,4}\s?[원점]|%|단위")      # 금액·비율·점수. 앞에 숫자가 있어야 한다 (027번의 머리말 '…'이 '원' 때문에 61쪽에 남던 것)


PROTECT = re.compile(r"별지|별첨|붙임|서식|제\s*\d+\s*호|\b[A-Z]{2,4}-\d{2,}")


def norm(line: str) -> str:
    # 별지·서식·요구사항 번호는 숫자까지 달라야 다른 줄이다 (숫자를 #로 뭉개면 '별지 제3호'가 반복 줄로 지워짐)
    if PROTECT.search(line):
        return re.sub(r"\s+", " ", line.strip())
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line.strip()))


def removable(line: str) -> bool:
    s = line.strip()
    # 표의 항목 이름은 여러 쪽에 반복돼도 머리말이 아니다 (061번 '…'이 지워지던 것)
    return (bool(s) and len(s) <= MAX_LEN and not s.startswith("|") and not KEEP.search(s)
            and "요구사항 " not in s)


def main(root: Path) -> None:
    docs: dict[str, list[dict]] = {}
    for line in open(root / P.PAGES, encoding="utf-8"):
        r = json.loads(line)
        docs.setdefault(r["doc"], []).append(r)
    removed_log, total_removed, detail = [], 0, []
    with open(root / P.PAGES_CLEAN, "w", encoding="utf-8") as out:
        for doc, pages in docs.items():
            repeated = set()
            if len(pages) >= MIN_PAGES:
                cnt = Counter()
                for p in pages:
                    cnt.update({norm(l) for l in p["text"].splitlines() if removable(l)})
                repeated = {k for k, v in cnt.items() if v >= REPEAT_RATIO * len(pages)}
            # 숫자만 있는 줄은 실제 쪽 번호와의 차이가 일정한 것만 쪽 번호다. 079번 4쪽의 '3', 030번 10쪽의 '2'는 장 번호다
            ahead = Counter(p["page"] - int(l) for p in pages for l in p["text"].splitlines() if l.strip().isdecimal()).most_common(1)
            for k in sorted(repeated):      # 집합은 실행마다 순서가 달라 기록 파일이 매번 바뀐다
                removed_log.append([doc, k])
            for p in pages:
                lines = p["text"].splitlines()
                gone = {}
                for i, l in enumerate(lines):
                    # 숫자·기호만 있는 줄은 쪽 위·아래(쪽번호 자리)에서만 지운다. 본문 중간의 것은 항목 번호나 글머리표다
                    bare = re.search(r"[^\W\d_]", l) is None
                    other = l.strip().isdecimal() and p["page"] - int(l) != ahead[0][0]
                    if removable(l) and norm(l) in repeated and not other and (not bare or i < 3 or i >= len(lines) - 3):
                        # 한 쪽에 같은 줄이 둘이면 쪽 끝에 가까운 하나만 지운다. 나머지는 머리말과 글이 같은 표지 제목이다 (009번 36쪽, 021번 1쪽)
                        edge = min(i, len(lines) - 1 - i)
                        gone[norm(l)] = min(gone.get(norm(l), (edge, i)), (edge, i))
                at = sorted(i for _, i in gone.values())
                detail += [[doc, p["page"], i + 1, len(lines), lines[i].strip(), "여러 쪽에 반복되는 짧은 줄(머리말·꼬리말)"] for i in at]
                kept = [l for i, l in enumerate(lines) if i not in at]
                total_removed += len(p["text"].splitlines()) - len(kept)
                text = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
                text = re.sub(r"[·․⋯.]{5,}", " … ", text)   # 목차의 점선(······) 정리
                text = re.sub(r"[ \t]{2,}", " ", re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text))
                out.write(json.dumps({"doc": doc, "page": p["page"], "text": text}, ensure_ascii=False) + "\n")
    with open(root / P.REMOVED_LINES, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([["문서", "제거한 반복 줄(숫자는 #)"]] + removed_log)
    with open(root / P.REMOVED_LINES_DETAIL, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([["문서", "쪽", "줄 번호", "쪽 전체 줄 수", "삭제한 줄", "이유"]] + detail)
    print(f"반복 줄 종류 {len(removed_log)}개, 제거한 줄 {total_removed}개")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
